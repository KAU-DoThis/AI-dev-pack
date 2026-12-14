import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent_teams import catalog_store, file_work
from agent_teams.agents import profiles
from agent_teams.common import digest
from agent_teams.executor.operations import candidate
from agent_teams.projects import manage
from agent_teams.providers import connections, ollama
from agent_teams.storage import Store
from agent_teams.worker import step


class FileWork(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(tmp.name)

    def create(self, source, lines=3, **policy):
        with self.store.tx() as db:
            conn = connections.save(db, {"name": "Fixture"})
            conn.update(status="online", models=["gemma4:e4b"])
            catalog_store.put(db, "connections", conn)
            links = []
            for name in ("Writer", "Reader"):
                a = profiles.save(
                    db,
                    dict(
                        name=name, persona=name + " persona", connection_id=conn["id"]
                    ),
                )
                links.append(dict(profile_id=a["id"], propose=name == "Writer"))
            p = self.store.create(
                db, dict(name="Segments", goal="Localize each field", memberships=links)
            )
            self.pid = p["id"]
            manage(
                self.store, db, p, "upload", dict(path="a.properties", content=source)
            )
            manage(
                self.store,
                db,
                p,
                "configure",
                dict(
                    file_work=dict(
                        source="a.properties", target="out.properties", lines=lines
                    ),
                    policy=policy,
                ),
            )
            manage(self.store, db, p, "start", dict(mode="model"))

    def project(self):
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            return p, self.store.state(db, p)

    def response(self, conn, endpoint, body):
        self.assertEqual(body["options"]["num_ctx"], 16384)
        ctx = json.loads(body["messages"][-1]["content"])
        if "decision" in body["format"].get("properties", {}):
            answer = {"decision": "process", "reason": "Work on the assigned range"}
        elif ctx["phase"] in ("proposal", "revision"):
            answer = {
                "values": {k: "한글 " + v for k, v in ctx["editable_text"].items()},
                "rationale": "키를 유지하고 문구를 번역했습니다.",
            }
        elif ctx["phase"] == "comment":
            answer = {
                "kind": "agree",
                "comment": "검토했습니다",
                "reason": "원문의 의미와 같습니다.",
                "reply_to": 0,
            }
        else:
            answer = {"vote": "APPROVE", "reason": "원문의 의미와 같습니다."}
        return {"message": {"content": json.dumps(answer)}}

    def test_reopen_and_finish_only_after_final_approval(self):
        source = "\ufeffA = Open {0}\r\n# note\n\r\nB = [red]Broken[]\\n\\\r\n  retry\r\nB = Duplicate"
        self.create(source, lines=2)
        with patch.object(ollama, "request", side_effect=self.response):
            for _ in range(3):
                step(self.store, self.pid)
            p, s = self.project()
            self.assertEqual(p["file_work"]["done"], 0)
            self.assertNotIn("out.properties", s["files"])
            for _ in range(30):
                self.store = Store(self.store.root)
                if not step(self.store, self.pid):
                    break
        p, s = self.project()
        self.assertEqual(
            (p["run"]["reason"], p["file_work"]["done"]), ("File complete", 6)
        )
        self.assertEqual(s["files"]["a.properties"], source)
        expected = "\ufeffA = 한글 Open {0}\r\n# note\n\r\nB = 한글 [red]Broken[]\\n\\\r\n  한글 retry\r\nB = 한글 Duplicate"
        self.assertEqual(s["files"]["out.properties"], expected)
        with self.store.tx() as db:
            folder = db.execute(
                "select folder from states where project=? and version=?",
                (self.pid, p["version"]),
            ).fetchone()[0]
            self.assertEqual(
                (Path(folder) / "out.properties").read_bytes(), expected.encode()
            )
            applied = self.store.history(db, p, kind="applied")
            self.assertEqual(
                [(e["first"], e["last"]) for e in reversed(applied)],
                [(1, 2), (3, 4), (5, 6)],
            )
            with self.assertRaises(ValueError):
                manage(self.store, db, p, "start", dict(mode="model"))

    def test_rejection_and_turn_limit_keep_same_range(self):
        self.create("x=one\ny=two\nz=three", lines=1, turns=1)

        def reject(conn, endpoint, body):
            if json.loads(body["messages"][-1]["content"])["phase"] == "vote":
                return {
                    "message": {
                        "content": '{"vote":"REJECT","reason":"Missing context"}'
                    }
                }
            return self.response(conn, endpoint, body)

        with patch.object(ollama, "request", side_effect=reject):
            for _ in range(6):
                step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(
            (p["run"]["reason"], p["file_work"]["done"]), ("Turn limit", 0)
        )
        with self.store.tx() as db:
            manage(self.store, db, p, "resume", {})
        with patch.object(ollama, "request", side_effect=self.response):
            for _ in range(7):
                step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(s["files"]["out.properties"], "x=한글 one\n")
        self.assertEqual(p["file_work"]["done"], 1)

    def test_truncation_splits_range_and_does_not_advance_cursor(self):
        self.create("a=one\nb=two\nc=three\nd=four\n", lines=4)
        with patch.object(ollama, "request", side_effect=self.response):
            step(self.store, self.pid)
        with patch.object(ollama, "request", return_value={"done_reason": "length"}):
            step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(
            (p["file_work"]["done"], p["file_work"]["active_lines"]), (0, 2)
        )
        with patch.object(ollama, "request", side_effect=self.response):
            for _ in range(6):
                step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(p["file_work"]["done"], 2)
        self.assertNotIn("active_lines", p["file_work"])

    def test_large_copy_exceeds_old_upload_and_proposal_limits(self):
        source = "".join(
            f"key.{i} = [red]A fairly long message {i}[] {{0}}\n" for i in range(2200)
        )
        self.create(source, lines=48)
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            for path in ("a.properties", "out.properties"):
                manage(self.store, db, p, "pause", {})
                with self.assertRaisesRegex(ValueError, "configured file work"):
                    manage(
                        self.store,
                        db,
                        p,
                        "upload",
                        dict(path=path, content="overwrite"),
                    )
                manage(self.store, db, p, "resume", {})
        work = p["file_work"]
        state = self.project()[1]
        while work["done"] < work["total"]:
            part = file_work.window(work, state["files"])
            _, slots = file_work.layout(part)
            a = file_work.draft(part, slots, state["version"])
            new = candidate(state, a, "fixture")
            done = file_work.verify(work, state, new, a["operations"])
            state = new
            work.update(done=done, target_hash=digest(state["files"]["out.properties"]))
        self.assertEqual(state["files"]["out.properties"], source)
        self.assertGreater(len(source), 65536)

    def test_repair_only_missing_token_row_before_review(self):
        self.create("a = First\nb = Needs {0} units", lines=2)
        contexts = []

        def chat(conn, endpoint, body):
            if "decision" in body["format"].get("properties", {}):
                return self.response(conn, endpoint, body)
            ctx = json.loads(body["messages"][-1]["content"])
            contexts.append(ctx)
            if len(contexts) == 1:
                values = {"1": "첫째", "2": "유닛 필요"}
            else:
                self.assertEqual(ctx["editable_text"], {"2_1": "Needs", "2_2": "units"})
                values = {"2_1": "필요 {0}", "2_2": "유닛"}
            return {
                "message": {
                    "content": json.dumps(
                        {"values": values, "rationale": "서식을 보존했습니다."}
                    )
                }
            }

        with patch.object(ollama, "request", side_effect=chat):
            step(self.store, self.pid)
            step(self.store, self.pid)
            p, s = self.project()
            self.assertEqual(
                (p["run"]["tries"], p["run"]["rev"], p["run"]["segment_values"]),
                (1, 0, {"1": "첫째"}),
            )
            self.assertEqual(list(s["files"]), ["a.properties"])
            self.store = Store(self.store.root)
            step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(p["run"]["phase"], "comment")
        self.assertEqual(
            p["run"]["round"]["payload"]["operations"][0]["content"],
            "a = 첫째\nb = 필요 {0} 유닛",
        )
        self.assertNotIn("out.properties", s["files"])

    def test_refuse_tampering_and_colliding_output(self):
        self.create("a=first\nb={0} second", lines=1)
        p, state = self.project()
        work = p["file_work"]
        for target in ("A.properties", "a.properties/other", "../escape"):
            with self.assertRaises(ValueError):
                file_work.configure(state, dict(source=work["source"], target=target))
        part = file_work.window(work, state["files"])
        _, slots = file_work.layout(part)
        draft = file_work.draft(part, slots, state["version"])
        new = candidate(state, draft, "fixture")
        for changed in (
            "wrong=first\n",
            "a=first {1}\n",
            "a=first\nb=extra",
            "a=first",
        ):
            new["files"][work["target"]] = changed
            with self.assertRaises(ValueError):
                file_work.verify(work, state, new, draft["operations"])

    def test_historical_icon_repair_requires_approval_and_keeps_cursor(self):
        self.create("a=:menu: Menu\nb=Exit\nc=Water", lines=2)
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            state = self.store.state(db, p)
            target = ":menu: :menu: 메뉴"
            old = f"a={target}\nb=나가기\n"
            state["files"]["out.properties"] = old
            state["version"] += 1
            self.store.publish(db, p, state)
            p["file_work"].update(done=2, target_hash=digest(old))
            manage(self.store, db, p, "pause", {})
            manage(self.store, db, p, "resume", {})
            self.assertEqual(p["file_work"]["repair_line"], 1)
            state = self.store.state(db, p)
            part = file_work.window(p["file_work"], state["files"])
            proposal = file_work.draft(part, {"1": ":menu: 메뉴"}, p["version"])
            new = candidate(state, proposal, "check")
            new["files"]["out.properties"] = new["files"]["out.properties"].replace(
                "나가기", "종료"
            )
            with self.assertRaisesRegex(ValueError, "flagged row"):
                file_work.verify(p["file_work"], state, new, proposal["operations"])
        with patch.object(ollama, "request", side_effect=self.response):
            for _ in range(6):
                step(self.store, self.pid)
            self.assertEqual(self.project()[1]["files"]["out.properties"], old)
            step(self.store, self.pid)
            p, state = self.project()
            self.assertEqual(p["file_work"]["done"], 2)
            self.assertNotIn("repair_line", p["file_work"])
            self.assertEqual(
                state["files"]["out.properties"], "a=한글 :menu: Menu\nb=나가기\n"
            )
            with self.store.tx() as db:
                record = self.store.history(db, p, kind="applied")[0]
                self.assertEqual(
                    (record["first"], record["last"], record["repair"]), (1, 1, True)
                )
            for _ in range(7):
                step(self.store, self.pid)
            self.assertEqual(self.project()[0]["run"]["reason"], "File complete")

    def test_explicit_assignment_pass_has_a_public_reason(self):
        self.create("a=Water")
        reply = {
            "message": {
                "content": json.dumps({"decision": "pass", "reason": "Missing context"})
            }
        }
        with patch.object(ollama, "request", return_value=reply):
            step(self.store, self.pid)
        p, s = self.project()
        self.assertEqual(p["file_work"]["done"], 0)
        self.assertNotIn("out.properties", s["files"])
        self.assertEqual(p["run"]["reason"], "All proposers passed")
        with self.store.tx() as db:
            self.assertEqual(
                self.store.history(db, p, kind="proposal_pass")[0]["reason"],
                "Missing context",
            )

    def test_complete_ui_labels_can_move_with_icons(self):
        en = "[accent]Launch[] from the :map: [accent]Map[] in the :menu: [accent]Menu[]."
        ko = ":menu: [accent]메뉴[]의 :map: [accent]지도[]에서 [accent]출격[]하세요."
        self.assertEqual(file_work.format_signature(en), file_work.format_signature(ko))
        for broken in (
            ko.replace(":map:", ":menu:"),
            ko.replace("지도[]", "[]지도"),
            ko.replace(":map: [accent]", ":map: 분리 [accent]"),
            ko.replace("[]", "", 1),
        ):
            self.assertNotEqual(
                file_work.format_signature(en), file_work.format_signature(broken)
            )
        self.assertNotEqual(
            file_work.format_signature("{0}" + en),
            file_work.format_signature(ko + "{0}"),
        )

    def test_private_use_glyph_and_model_byte_spelling(self):
        self.create("command = \ue87b Load {0}")
        p, state = self.project()
        part = file_work.window(p["file_work"], state["files"])
        result = file_work.draft(
            part, {"1": "command = <0xEE><0xA1><0xBB> 로드 {0}"}, p["version"]
        )
        self.assertEqual(
            result["operations"][0]["content"], "command = \ue87b 로드 {0}"
        )
        for invalid in ("로드 {0}", "<0xEE><0xA1><0xB9> 로드 {0}", "<0xFF> 로드 {0}"):
            with self.assertRaises(file_work.InvalidFields):
                file_work.draft(part, {"1": invalid}, p["version"])

    def test_comment_retry_displays_glyph_and_preserves_reviewers_choice(self):
        self.create("command = \ue87b Load", lines=1)
        with patch.object(ollama, "request", side_effect=self.response):
            step(self.store, self.pid)
            step(self.store, self.pid)
        with patch.object(
            ollama, "request", return_value={"message": {"content": '{"comment":""}'}}
        ):
            step(self.store, self.pid)

        def retry(conn, endpoint, body):
            view = json.loads(body["messages"][-1]["content"])
            self.assertIn("⟨glyph U+E87B⟩", view["file_work"]["source_lines"][0])
            self.assertIn(
                "⟨glyph U+E87B⟩",
                view["proposal"]["payload"]["operations"][0]["content"],
            )
            self.assertIn("kind", body["format"]["properties"])
            return {
                "message": {
                    "content": '{"kind":"pass","comment":"","reason":"","reply_to":0}'
                }
            }

        with patch.object(ollama, "request", side_effect=retry):
            step(self.store, self.pid)
        p, state = self.project()
        self.assertIsNone(p["run"]["round"]["comment"][0][1])
        self.assertNotIn("out.properties", state["files"])

    def test_board_pages_complete_turns_after_privacy_projection(self):
        self.create("a=one\nb=two\nc=three", lines=1, anonymous_comments=True)
        with patch.object(ollama, "request", side_effect=self.response):
            for _ in range(24):
                step(self.store, self.pid)
        with self.store.tx() as db:
            p = self.store.load(db, self.pid)
            first = self.store.discussions(db, p, limit=1)
            self.assertFalse(
                self.store.discussions(db, p, category="errors")["threads"]
            )
            self.assertEqual(
                len(self.store.discussions(db, p, category="applied")["threads"]), 3
            )
            second = self.store.discussions(db, p, before=first["before"], limit=1)
            self.assertEqual(
                [first["threads"][0]["turn"], second["threads"][0]["turn"]], [3, 2]
            )
            for thread in self.store.discussions(db, p, query="검토했습니다")[
                "threads"
            ]:
                events = thread["events"]
                self.assertEqual(sum(e["kind"] == "comment" for e in events), 2)
                self.assertNotIn("ballots", json.dumps(events))
                self.assertTrue(
                    all(
                        e["comment"]["author"] == "anonymous"
                        for e in events
                        if e["kind"] == "comment"
                    )
                )
                self.assertIn("applied", [e["kind"] for e in events])

    def test_accepted_edit_is_resubmitted_before_any_vote(self):
        self.create("touch=[accent]Tap[] to select")

        def chat(conn, endpoint, body):
            ctx = json.loads(body["messages"][-1]["content"])
            phase = ctx["phase"]
            if (
                phase == "comment"
                and ctx["revision"] == 0
                and ctx["persona"]["name"] == "Reader"
            ):
                action = {
                    "kind": "change",
                    "comment": "조작을 동사로 써 주세요.",
                    "reason": "조사만 보면 도구처럼 읽힙니다.",
                    "reply_to": 0,
                }
            elif phase == "respond":
                key = str(ctx["proposal"]["issues"][0])
                self.assertEqual(
                    ctx["file_work"]["proposed_values"]["1"],
                    "한글 [accent]Tap[] to select",
                )
                action = {
                    "summary": "선택 동작을 나타내도록 탭 뒤를 '하여 선택'으로 바꿨습니다.",
                    "answers": {
                        key: {
                            "disposition": "amend",
                            "body": "탭 뒤에 행동을 잇겠습니다.",
                            "line": 1,
                            "before": " to select",
                            "after": "하여 선택",
                        }
                    },
                }
            elif phase == "followup":
                self.assertTrue(ctx["proposal"]["answers"])
                action = {
                    "stance": "settled",
                    "body": "이제 조작을 따라갈 수 있습니다.",
                }
            else:
                return self.response(conn, endpoint, body)
            return {"message": {"content": json.dumps(action)}}

        with patch.object(ollama, "request", side_effect=chat):
            for i in range(20):
                self.store = Store(self.store.root)
                if not step(self.store, self.pid):
                    break
        p, state = self.project()
        self.assertEqual((p["run"]["reason"], p["run"]["rev"]), ("File complete", 1))
        self.assertEqual(
            state["files"]["out.properties"], "touch=한글 [accent]Tap[]하여 선택"
        )
        with self.store.tx() as db:
            votes = db.execute(
                "select revision,count(*) from audit where project=? and phase='vote' group by revision",
                (self.pid,),
            ).fetchall()
            self.assertEqual(votes, [(1, 2)])
            records = self.store.history(db, p, kind="decision")
            self.assertEqual(
                [e["proposal"]["decision"] for e in records],
                ["APPROVE", "AUTHOR_REVISION"],
            )
            self.assertNotIn("tally", records[1]["proposal"])
