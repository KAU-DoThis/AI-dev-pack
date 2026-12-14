import json
import threading
import unittest
from http.server import ThreadingHTTPServer
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from unittest.mock import patch as fault
from tests import test_protocol
from agent_teams.executor.operations import candidate
from agent_teams.common import digest
from agent_teams.storage import Store
from agent_teams.executor.approval import execute
from agent_teams.governance import projection
from agent_teams.api import Handler
from agent_teams.projects import manage
from agent_teams.worker import step
from agent_teams.memory import context, read


class Acceptance(unittest.TestCase):
    setUp = test_protocol.Protocol.setUp
    act = test_protocol.Protocol.act
    propose = test_protocol.Protocol.propose
    review = test_protocol.Protocol.review

    def ballot(self, db, choice):
        for _ in "ABC":
            self.act(db, {"vote": choice})

    def test_zero_one_two_revision_limits(self):
        for limit in range(3):
            for last in ("APPROVE", "REQUEST_CHANGES"):
                with self.subTest(limit=limit, last=last), self.store.tx() as db:
                    self.p = self.store.load(db, self.p["id"])
                    manage(self.store, db, self.p, "end", {})
                    manage(self.store, db, self.p, "start", {"mode": "mock"})
                    self.r = self.p["run"]
                    self.r["policy"]["revisions"] = limit
                    for i in range(limit + 1):
                        self.assertEqual(self.r["rev"], i)
                        self.review(db)
                        self.assertEqual(self.r["round"]["vote"], [])
                        self.ballot(db, "REQUEST_CHANGES" if i < limit else last)
                    self.assertEqual(
                        self.r["phase"], "execute" if last == "APPROVE" else "proposal"
                    )

    def test_revision_reference_and_rejection(self):
        with self.store.tx() as db:
            self.review(db)
            self.ballot(db, "REJECT")
            self.assertEqual(self.p["version"], 0)
            with self.assertRaises(ValueError):
                execute(self.store, db, self.p)
            self.review(db)
            self.ballot(db, "APPROVE")
            self.r["rev"] += 1
            execute(self.store, db, self.p)
            self.assertEqual(self.p["version"], 0)

    def test_stale_and_duplicate(self):
        with self.store.tx() as db:
            self.review(db)
            self.ballot(db, "APPROVE")
            state = self.store.state(db, self.p)
            state["version"] += 1
            self.store.publish(db, self.p, state)
            execute(self.store, db, self.p)
            self.assertEqual(self.store.state(db, self.p)["files"], {})
            with self.assertRaises(ValueError):
                execute(self.store, db, self.p)

    def test_atomic_reopen(self):
        pid = self.p["id"]
        while True:
            with self.store.tx() as db:
                p = self.store.load(db, pid)
                if p["run"]["phase"] == "execute":
                    break
            step(self.store, pid)
        # Interrupt after snapshot staging and SQL writes, before transaction commit.
        with self.assertRaises(InterruptedError):
            with self.store.tx() as db:
                execute(self.store, db, p)
                self.store.save(db, p)
                raise InterruptedError()
        with Store(self.temp.name).tx() as db:
            p = self.store.load(db, pid)
            self.assertEqual((p["version"], p["run"]["phase"]), (0, "execute"))
            self.assertEqual(self.store.state(db, p)["rules"], {})
        step(self.store, pid)
        with Store(self.temp.name).tx() as db:
            p = self.store.load(db, pid)
            self.assertEqual(
                (p["version"], len(self.store.history(db, p, "applied"))), (1, 1)
            )
            self.assertTrue(context(self.store, db, p)["rules"])
            with self.assertRaises(ValueError):
                execute(self.store, db, p)

    def test_rule_file_lifecycle(self):
        state = dict(version=1, files={"a": "old\n"}, rules={})

        def apply(ops):
            return candidate(
                state,
                dict(
                    schema_version=1,
                    title="Style",
                    description="Review",
                    base_state_version=state["version"],
                    operations=ops,
                ),
                "r",
            )

        rule = dict(
            title="Dates",
            content="ISO dates",
            scope=["**"],
            category="style",
            rationale="Clarity",
        )
        update = dict(
            type="update_file",
            path="a",
            base_hash=digest("old\n"),
            diff="--- a/a\n+++ b/a\n@@ -1 +1 @@\n-old\n+new\n",
        )
        state = apply([update, dict(type="create_rule", rule=rule)])
        with self.assertRaises(ValueError):
            apply([update])
        state = apply(
            [
                dict(type="delete_file", path="a", base_hash=digest("new\n")),
                dict(
                    type="update_rule",
                    rule_id="r-1",
                    expected_version=1,
                    rule={**rule, "content": "Numeric dates"},
                ),
            ]
        )
        self.assertEqual(state["files"], {})
        state = apply(
            [
                dict(
                    type="delete_rule",
                    rule_id="r-1",
                    expected_version=2,
                    reason="obsolete",
                )
            ]
        )
        self.assertFalse(state["rules"]["r-1"]["active"])
        self.assertEqual(state["rules"]["r-1"]["version"], 3)

    def test_limits_cancel(self):
        with self.store.tx() as db:
            self.review(db)
            self.ballot(db, "APPROVE")
            manage(self.store, db, self.p, "end", {})
            with self.assertRaises(ValueError):
                execute(self.store, db, self.p)
            self.assertTrue(self.store.history(db, self.p, "execution_cancelled"))
            manage(self.store, db, self.p, "start", {"mode": "mock"})
            self.p["run"]["policy"]["calls"] = 1
            self.store.save(db, self.p)
        step(self.store, self.p["id"])
        step(self.store, self.p["id"])
        with self.store.tx() as db:
            self.assertEqual(
                self.store.load(db, self.p["id"])["run"]["reason"], "Call limit"
            )

    def test_http_upload_download(self):
        http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        http.store = self.store
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:

            def api(path, body=None):
                req = Request(
                    f"http://127.0.0.1:{http.server_port}" + path,
                    data=None if body is None else json.dumps(body).encode(),
                    headers={"Content-Type": "application/json"},
                )
                with urlopen(req) as response:
                    return json.load(response)

            pid = api("/projects", {"name": "Desk", "goal": "Publish"})["id"]
            base = "/projects/" + pid
            api(base + "/upload", {"path": "source/input.txt", "content": "Input"})
            self.assertEqual(api(base + "/file?path=source/input.txt"), "Input")
            api(
                base + "/member",
                dict(name="Editor", persona="Check wording", propose=True),
            )
            api(base + "/start", {"mode": "mock"})
            with self.assertRaises(HTTPError):
                api(base + "/vote", {"vote": "APPROVE"})
            for _ in range(12):
                if not step(self.store, pid):
                    break
            self.assertIn("translation/intro.ko.md", api(base)["files"])
            self.assertTrue(api(base + "/history?q=applied"))
        finally:
            http.shutdown()
            http.server_close()

    def test_context_history_budget_and_reads(self):
        with self.store.tx() as db:
            for i in range(25):
                self.store.event(db, self.p, "note", number=i)
            self.propose(db)
            self.act(db, {"comment": "current round"})
            ctx = context(self.store, db, self.p)
            self.assertLessEqual(len(ctx["summary"]["events"]), 6)
            self.assertEqual(ctx["summary"]["state"], 0)
            self.assertEqual(ctx["proposal"]["comments"][0]["body"], "current round")
            self.assertEqual(
                len(read(self.store, db, self.p, {"tool": "history", "query": "note"})),
                4,
            )
            self.r["reads"] = ["x" * 120001]
            with self.assertRaises(ValueError):
                context(self.store, db, self.p)

    def test_late_model_and_invalid_json(self):
        pid = self.p["id"]

        def delayed(ctx):
            with self.store.tx() as db:
                p = self.store.load(db, pid)
                manage(self.store, db, p, "pause", {})
                manage(self.store, db, p, "resume", {})
            return {"pass": True}

        with fault("agent_teams.worker.mock", side_effect=delayed):
            step(self.store, pid)
        with fault("agent_teams.worker.mock", side_effect=json.JSONDecodeError("Invalid", "", 0)):
            for _ in range(3):
                step(self.store, pid)
        with self.store.tx() as db:
            p = self.store.load(db, pid)
            self.assertEqual((p["run"]["status"], p["run"]["turn"]), ("paused", 1))
            self.assertFalse(self.store.history(db, p, "proposal_pass"))

    def test_turn_limit_and_pass(self):
        with self.store.tx() as db:
            self.r["policy"]["turns"] = 1
            self.review(db)
            self.ballot(db, "REJECT")
            self.assertEqual(self.r["reason"], "Turn limit")
            manage(self.store, db, self.p, "resume", {})
            self.assertEqual(self.r["status"], "running")

    def test_private_history_search(self):
        with self.store.tx() as db:
            self.r["policy"].update(anonymous_comments=False, anonymous_votes=False)
            self.review(db)
            self.ballot(db, "REJECT")
            observer = self.r["members"][2]["id"]
            self.assertTrue(self.store.history(db, self.p, observer))
            manage(self.store, db, self.p, "end", {})
            manage(
                self.store,
                db,
                self.p,
                "configure",
                {"policy": {"anonymous_comments": True, "anonymous_votes": True}},
            )
            manage(self.store, db, self.p, "start", {"mode": "mock"})
            self.assertFalse(self.store.history(db, self.p, observer))
            ctx = context(self.store, db, self.p)
            self.assertNotIn(observer, json.dumps(ctx))

    def test_persisted_orders_and_ballots(self):
        pid = self.p["id"]
        last = None
        for _ in range(20):
            with self.store.tx() as db:
                p = self.store.load(db, pid)
                checkpoint = json.dumps(p["run"], sort_keys=True)
            with Store(self.temp.name).tx() as db:
                recovered = self.store.load(db, pid)["run"]
                self.assertEqual(json.dumps(recovered, sort_keys=True), checkpoint)
                if recovered["round"]:
                    for phase in ("comment", "vote"):
                        ids = [a for a, _ in recovered["round"][phase]]
                        self.assertEqual(
                            ids, recovered["round"][phase + "_order"][: len(ids)]
                        )
            if recovered["turn"] == 2:
                break
            step(self.store, pid)
        self.assertEqual(recovered["turn"], 2)

    def test_project_link_and_isolated_read(self):
        import os
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as outside, self.store.tx() as db:
            p = self.store.create(db, dict(name="Other", goal="Isolated"))
            manage(
                self.store, db, p, "upload", dict(path="secret.txt", content="private")
            )
            with self.assertRaises(KeyError):
                read(
                    self.store, db, self.p, {"tool": "read_file", "path": "secret.txt"}
                )
            link = self.store.root / "linked"
            if os.name == "nt":
                import _winapi

                _winapi.CreateJunction(outside, str(link))
            else:
                link.symlink_to(outside, target_is_directory=True)
            with self.assertRaises(ValueError):
                self.store.publish(
                    db,
                    dict(id="linked"),
                    dict(version=0, files={"x": "outside"}, rules={}),
                )
            self.assertEqual(list(Path(outside).iterdir()), [])

    def test_model_adapter_transport(self):
        import io
        import os
        from agent_teams.agents.runtime import model

        with self.store.tx() as db:
            ctx = context(self.store, db, self.p)
        ctx["model"] = "fixture-model"
        reply = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps({"tool": "read_file", "path": "story.md"})
                    }
                }
            ],
            "usage": {"total_tokens": 10},
        }
        with fault.dict(
            os.environ, {"TEAM_ENDPOINT": "http://localhost:5000/v1"}
        ), fault(
            "agent_teams.providers.legacy.urlopen", return_value=io.BytesIO(json.dumps(reply).encode())
        ) as send:
            result, usage = model(ctx)
            self.assertEqual(
                send.call_args.args[0].full_url,
                "http://localhost:5000/v1/chat/completions",
            )
            self.assertEqual(usage["total_tokens"], 10)
            self.assertEqual(result["tool"], "read_file")
