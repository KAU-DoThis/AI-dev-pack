"""Controlled Ollama transport exercises the production worker, never a live server."""

import json
import tempfile
import unittest
from unittest.mock import patch

from agent_teams import catalog_store
from agent_teams.agents import profiles
from agent_teams.agents.contracts import OutputError, action_schema, validate
from agent_teams.projects import manage, project_detail
from agent_teams.providers import connections, ollama
from agent_teams.storage import Store
from agent_teams.worker import step

PASS_INTENT = dict(reason="Already done", decision="pass", operation_types=[])


def plan(*operations):
    return dict(
        reason="Apply the necessary changes",
        decision="propose",
        operation_types=list(operations),
    )


class StructuredRun(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Store(directory.name)
        with self.store.tx() as db:
            c = connections.save(db, {"name": "Controlled"})
            c.update(models=["gemma4:e4b"], status="online")
            catalog_store.put(db, "connections", c)
            links = []
            for name in ("Author", "Peer"):
                a = profiles.save(
                    db,
                    dict(name=name, persona=name + " persona", connection_id=c["id"]),
                )
                links.append(dict(profile_id=a["id"], propose=True))
            p = self.store.create(
                db, dict(name="Case", goal="Document the results", memberships=links)
            )
            manage(
                self.store, db, p, "upload", dict(path="input.txt", content="evidence")
            )
            manage(self.store, db, p, "start", dict(mode="model"))
            self.pid = p["id"]
        self.calls = []
        self.respond = lambda ctx: PASS_INTENT
        self.native = lambda ctx: []

        def request(conn, path, body):
            ctx = json.loads(body["messages"][1]["content"])
            self.calls.append((ctx, body))
            if "tools" in body:
                return {
                    "message": {"content": "Ready", "tool_calls": self.native(ctx)},
                    "done": True,
                }
            if "ready" in body["format"].get("anyOf", [{}])[0].get("properties", {}):
                return {
                    "message": {"content": json.dumps({"ready": True})},
                    "done": True,
                }
            answer = self.respond(ctx)
            if isinstance(answer, Exception):
                raise answer
            if isinstance(answer, str):
                content = answer
            else:
                content = json.dumps(answer)
            return {"message": {"content": content}, "done": True}

        self.transport = patch.object(ollama, "request", side_effect=request)
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def run_steps(self, n):
        for _ in range(n):
            step(self.store, self.pid)

    def project(self):
        with self.store.tx() as db:
            return self.store.load(db, self.pid)

    def test_json_error_then_success_same_slot(self):
        responses = iter(["{", PASS_INTENT])
        self.respond = lambda ctx: next(responses)
        self.run_steps(2)
        failed = self.project()["run"]
        self.assertEqual(
            (failed["tries"], failed["rev"], failed["phase"]), (1, 0, "proposal")
        )
        self.run_steps(1)
        final = self.project()["run"]
        self.assertEqual(final["turn"], 2)
        self.assertEqual(self.calls[-1][0]["action_id"], failed["slot"])
        self.assertIn("Invalid JSON", self.calls[-1][0]["last_error"])
        with self.store.tx() as db:
            self.assertEqual(
                db.execute(
                    "select count(*) from audit where phase='proposal'"
                ).fetchone()[0],
                1,
            )

    def test_missing_fields_then_valid_action(self):
        responses = iter([{"title": "incomplete"}, PASS_INTENT])
        self.respond = lambda ctx: next(responses)
        self.run_steps(3)
        self.assertEqual(self.project()["run"]["turn"], 2)
        self.assertIn("decision is required", self.calls[-1][0]["last_error"])

    def test_bad_native_tools_recover_with_schema(self):
        self.native = lambda ctx: [
            dict(function=dict(name="write_file", arguments={"path": "x"}))
        ]
        self.run_steps(3)
        ctx, body = self.calls[1]
        self.assertNotIn("tools", body)
        self.assertIn("anyOf", body["format"])
        self.assertIn("Unknown read tool", ctx["last_error"])
        self.assertEqual(self.project()["run"]["turn"], 2)
        with self.store.tx() as db:
            self.assertNotIn(
                "x", self.store.state(db, self.store.load(db, self.pid))["files"]
            )

    def test_invalid_tool_arguments_do_not_reach_reader(self):
        self.native = lambda ctx: [
            dict(
                function=dict(
                    name="read_file", arguments={"path": "input.txt", "offset": True}
                )
            )
        ]
        with patch("agent_teams.worker.read") as reader:
            self.run_steps(1)
            reader.assert_not_called()
        r = self.project()["run"]
        self.assertEqual(r["error_type"], "read_tool")
        self.assertIn("offset must be integer", r["last_error"])

    def test_empty_and_invalid_responses_exhaust_budget_then_resume(self):
        answers = iter(["", {"vote": "APPROVE"}, {"pass": 1}, PASS_INTENT])
        self.respond = lambda ctx: next(answers)
        self.run_steps(4)
        p = self.project()
        r = p["run"]
        self.assertEqual(
            (r["tries"], r["status"], r["rev"], r["turn"]), (3, "paused", 0, 1)
        )
        with self.store.tx() as db:
            self.assertEqual(db.execute("select count(*) from audit").fetchone()[0], 0)
            events = self.store.history(db, p, kind="action_error")
            self.assertEqual(events[0]["status"], "paused")
            manage(self.store, db, p, "resume", {})
        self.store = Store(self.store.root)
        self.run_steps(1)
        self.assertEqual(self.project()["run"]["turn"], 2)

    def test_transport_and_truncated_distinct(self):
        self.respond = lambda ctx: TimeoutError("SECRET should never be public")
        self.run_steps(2)
        r = self.project()["run"]
        self.assertEqual(r["error_type"], "transport")
        self.assertNotIn("SECRET", r["last_error"])
        with patch.object(
            ollama,
            "request",
            return_value=dict(
                done_reason="length", message={"content": '{"pass":true}'}
            ),
        ):
            self.run_steps(1)
        r = self.project()["run"]
        self.assertEqual((r["error_type"], r["turn"]), ("truncated", 1))

    def test_closed_operations_and_phase_contracts(self):
        for phase, value in [
            ("vote", {"vote": "PASS"}),
            ("vote", {"vote": "APPROVE", "actor": "other"}),
            ("comment", {"comment": False}),
            ("revision", {"pass": True}),
        ]:
            with self.subTest(phase=phase, value=value), self.assertRaises(OutputError):
                validate(value, action_schema(phase, 1))
        for op in [
            {"type": "shell"},
            {"type": "delete_file", "path": "a"},
            {"type": "create_file", "path": "a", "content": False},
        ]:
            with self.subTest(op=op), self.assertRaises(OutputError):
                validate(
                    dict(
                        title="t",
                        description="d",
                        schema_version=1,
                        base_state_version=1,
                        operations=[op],
                    ),
                    action_schema("proposal", 1),
                )

    def test_multiple_turns_reopen_and_read_applied_rule(self):
        rule = dict(
            title="Voice",
            category="tone",
            scope=["**"],
            content="Use short phrases",
            rationale="Consistency",
        )

        def native(ctx):
            name = "rules" if ctx["turn"] > 1 else "read_file"
            return [
                dict(
                    function=dict(
                        name=name,
                        arguments={} if name == "rules" else {"path": "input.txt"},
                    )
                )
            ]

        self.native = native

        def action(ctx):
            if ctx["phase"] == "comment":
                return {
                    "kind": "agree",
                    "comment": "Reviewed",
                    "reason": "Matches the evidence",
                    "reply_to": 0,
                }
            if ctx["phase"] == "vote":
                return {"vote": "APPROVE", "reason": "Matches the goal"}
            if ctx["turn"] > 1:
                return PASS_INTENT
            if not ctx["draft_plan"]:
                return plan("create_file", "create_rule")
            return dict(
                title="Result",
                description="Publish",
                rationale="The proposed operation serves the project goal.",
                schema_version=1,
                base_state_version=1,
                operations=[
                    dict(type="create_file", path="output.txt", content="result"),
                    dict(type="create_rule", rule=rule),
                ],
            )

        self.respond = action
        for _ in range(30):
            self.store = Store(self.store.root)
            if not step(self.store, self.pid):
                break
        p = self.project()
        self.assertEqual(p["run"]["reason"], "All proposers passed")
        peer = [
            ctx
            for ctx, body in self.calls
            if ctx["turn"] == 2 and ctx["reads"] and ctx["research_done"]
        ][0]
        self.assertEqual(peer["persona"]["name"], "Peer")
        self.assertTrue(peer["rules"])
        self.assertEqual(peer["reads"][0]["result"], peer["rules"])
        self.assertEqual(peer["recent_decisions"][0]["decision"], "APPROVE")
        with self.store.tx() as db:
            self.assertEqual(self.store.state(db, p)["files"]["output.txt"], "result")
            self.assertEqual(len(self.store.history(db, p, kind="applied")), 1)
            self.assertEqual(
                db.execute("select count(*) from audit where phase='vote'").fetchone()[
                    0
                ],
                2,
            )

    def test_semantic_failure_replans_without_inventing_operation(self):
        answers = iter(
            [
                plan("create_file"),
                dict(
                    title="Conflict",
                    description="Conflicting path",
                    rationale="The proposed operation serves the project goal.",
                    schema_version=1,
                    base_state_version=1,
                    operations=[
                        dict(
                            type="create_file",
                            path="input.txt",
                            content="invalid replacement",
                        )
                    ],
                ),
                {"pass": True},
            ]
        )
        self.respond = lambda ctx: next(answers)
        self.run_steps(4)
        self.assertIn("File exists", self.calls[-1][0]["last_error"])
        self.assertIsNone(self.calls[-1][0]["draft_plan"])
        self.assertEqual(
            self.calls[-1][0]["rejected_plan"]["operation_types"], ["create_file"]
        )
        self.assertGreater(self.calls[-1][1]["options"]["temperature"], 0)
        p = self.project()
        self.assertEqual((p["version"], p["run"]["turn"]), (1, 2))
        with self.store.tx() as db:
            self.assertEqual(self.store.state(db, p)["files"]["input.txt"], "evidence")
            self.assertFalse(self.store.history(db, p, kind="applied"))

    def test_unchanged_replacement_requires_a_new_model_decision(self):
        from agent_teams.common import digest

        self.native = lambda ctx: [
            {"function": {"name": "read_file", "arguments": {"path": "input.txt"}}}
        ]
        answers = iter(
            [
                plan("update_file"),
                dict(
                    title="Edit",
                    description="Review input",
                    rationale="The evidence should remain accessible.",
                    schema_version=1,
                    base_state_version=1,
                    operations=[
                        dict(
                            type="update_file",
                            path="input.txt",
                            base_hash=digest("evidence"),
                            new_content="evidence",
                        )
                    ],
                ),
                {"pass": True},
            ]
        )
        self.respond = lambda ctx: next(answers)
        self.run_steps(4)
        r = self.project()["run"]
        self.assertEqual((r["turn"], r["tries"], r["rev"]), (1, 1, 0))
        self.assertEqual(r["rejected_plan"]["operation_types"], ["update_file"])
        self.run_steps(1)
        self.assertEqual(self.project()["run"]["turn"], 2)
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            self.assertFalse(self.store.history(db, p, kind="proposed"))
            self.assertEqual(len(self.store.history(db, p, kind="proposal_pass")), 1)

    def test_new_upload_invalidates_paused_read_checkpoint(self):
        self.native = lambda ctx: [
            {"function": {"name": "read_file", "arguments": {"path": "input.txt"}}}
        ]
        self.run_steps(1)
        self.assertEqual(
            self.project()["run"]["reads"][0]["result"]["content"], "evidence"
        )
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            manage(self.store, db, p, "pause", {})
            manage(
                self.store,
                db,
                p,
                "upload",
                dict(path="input.txt", content="second version"),
            )
            manage(self.store, db, p, "resume", {})
        self.run_steps(1)
        self.assertEqual(self.calls[-1][0]["reads"], [])
        self.assertEqual(
            self.project()["run"]["reads"][0]["result"]["content"], "second version"
        )

    def test_reconsideration_can_submit_a_different_proposal(self):
        conflicting = dict(type="create_file", path="input.txt", content="old plan")
        alternative = dict(type="create_file", path="notes.txt", content="new plan")

        def proposal(operation):
            return dict(
                title="Document",
                description="Record findings",
                rationale="The proposed operation serves the project goal.",
                schema_version=1,
                base_state_version=1,
                operations=[operation],
            )

        answers = iter(
            [
                plan("create_file"),
                proposal(conflicting),
                dict(
                    difference="Create notes.txt as a separate record",
                    operation_types=["create_file"],
                ),
                proposal(alternative),
            ]
        )
        self.respond = lambda ctx: next(answers)
        self.run_steps(5)
        p = self.project()
        self.assertEqual(p["run"]["phase"], "comment")
        self.assertEqual(p["run"]["round"]["payload"]["operations"], [alternative])
        with self.store.tx() as db:
            self.assertNotIn("notes.txt", self.store.state(db, p)["files"])

    def test_call_budget_pauses_before_an_extra_generation(self):
        from agent_teams.agents.contracts import MAX_CALLS

        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            p["run"]["slot_calls"] = MAX_CALLS
            self.store.save(db, p)
        self.run_steps(1)
        self.assertEqual(self.project()["run"]["reason"], "Action call limit")
        self.assertFalse(self.calls)

    def test_replacement_is_exact_and_only_a_reviewable_diff_is_submitted(self):
        from agent_teams.common import digest
        from agent_teams.executor.operations import patch as apply_diff
        from agent_teams.agents.contracts import canonical_proposal

        for old, new in [
            ("hello", "world"),
            ("one\r\ntwo\r\n", "one\r\nthree\r\n"),
            ("", "new"),
            ("old\n", ""),
        ]:
            op = dict(
                type="update_file", path="x", base_hash=digest(old), new_content=new
            )
            envelope = dict(
                title="Change",
                description="Replace",
                schema_version=1,
                base_state_version=0,
                operations=[op],
            )
            validate(
                envelope, action_schema("proposal", 0, ["update_file"], {"x": old})
            )
            canonical_proposal(envelope, {"x": old})
            self.assertNotIn("new_content", op)
            self.assertEqual(apply_diff(old, "x", op["diff"]), new)
        op = dict(type="update_file", path="x", base_hash="incorrect", new_content="x")
        with self.assertRaises(OutputError):
            canonical_proposal({"operations": [op]}, {"x": "previous"})

    def test_bad_revision_ref_does_not_accept_vote(self):
        from agent_teams.governance import accept, actor

        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            r = p["run"]
            accept(
                self.store,
                db,
                p,
                r["slot"],
                actor(r),
                dict(
                    title="t",
                    description="d",
                    schema_version=1,
                    base_state_version=1,
                    operations=[
                        dict(type="create_file", path="result", content="test")
                    ],
                ),
            )
            for _ in range(2):
                accept(self.store, db, p, r["slot"], actor(r), {"pass": True})
            r["round"]["ref"] = "previous"
            with self.assertRaisesRegex(ValueError, "revision mismatch"):
                accept(self.store, db, p, r["slot"], actor(r), {"vote": "APPROVE"})
            self.assertFalse(r["round"]["vote"])
            detail = project_detail(self.store, db, p)
            self.assertIsNone(detail["run"]["actor_name"])
            self.assertNotIn("ballots", detail["proposal"])
