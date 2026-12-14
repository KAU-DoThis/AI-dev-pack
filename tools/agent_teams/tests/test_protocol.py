import itertools
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch as replace
from agent_teams.executor.operations import candidate, patch
from agent_teams.workspace import path_name
from agent_teams.common import digest
from agent_teams.governance import CHOICES, accept, actor, projection, proposer
from agent_teams.executor.approval import execute
from agent_teams.storage import Store
from agent_teams.memory import context
from agent_teams.projects import manage
from agent_teams.worker import step


class Protocol(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(self.temp.name)
        with self.store.tx() as db:
            self.p = self.store.create(db, dict(name="Test", goal="Edit"))
            for name in "ABC":
                manage(
                    self.store,
                    db,
                    self.p,
                    "member",
                    dict(name=name, persona=name, propose=name != "C"),
                )
            manage(self.store, db, self.p, "start", dict(mode="mock"))
        self.r = self.p["run"]

    def act(self, db, action):
        accept(self.store, db, self.p, self.r["slot"], actor(self.r), action)

    def propose(self, db):
        self.act(
            db,
            dict(
                title="Generic",
                description="Build a note",
                schema_version=1,
                base_state_version=0,
                operations=[dict(type="create_file", path="notes/a.md", content="abc")],
            ),
        )

    def review(self, db):
        self.propose(db)
        for _ in "ABC":
            self.act(db, {"pass": True})

    def test_round_and_visibility(self):
        with self.store.tx() as db:
            self.propose(db)
            with self.assertRaises(ValueError):
                accept(self.store, db, self.p, "late", actor(self.r), {"pass": True})
            with self.assertRaises(ValueError):
                accept(self.store, db, self.p, self.r["slot"], "wrong", {"pass": True})
            self.act(db, {"comment": "review"})
            self.assertEqual(
                context(self.store, db, self.p)["proposal"]["comments"][0]["body"],
                "review",
            )
            for _ in range(2):
                self.act(db, {"pass": True})
            self.act(db, {"vote": "REJECT"})
            for ac, av, live in itertools.product((False, True), repeat=3):
                self.r["policy"].update(
                    anonymous_comments=ac, anonymous_votes=av, live=live
                )
                view = projection(self.r)
                self.assertEqual(
                    view["comments"][0]["author"].startswith("comment-"), ac
                )
                speaker = context(self.store, db, self.p)["proposal"]["comments"][0][
                    "author"
                ]
                if ac:
                    self.assertEqual(speaker, "comment-1")
                else:
                    original = view["comments"][0]["author"]
                    self.assertEqual(
                        speaker,
                        next(
                            m["name"] for m in self.r["members"] if m["id"] == original
                        ),
                    )
                self.assertEqual("tally" in view, live)
                self.assertEqual("ballots" in view, live and not av)
            self.assertFalse(self.store.history(db, self.p, "REJECT"))

    def test_no_majority(self):
        with self.store.tx() as db:
            self.review(db)
            for v in CHOICES:
                self.act(db, {"vote": v})
            self.assertEqual(
                self.store.history(db, self.p)[0]["proposal"]["decision"], "NO_MAJORITY"
            )
            self.assertEqual(proposer(self.r)["name"], "B")

    def test_exchange_revision_and_private_change_reasons(self):
        initial = dict(
            schema_version=1,
            base_state_version=0,
            title="안내",
            description="조작 문구",
            rationale="버튼을 놓는 순서부터 설명했습니다.",
            operations=[
                dict(type="create_file", path="ui.txt", content="누른 뒤 끌기")
            ],
        )
        with self.store.tx() as db:
            self.r["policy"].update(
                anonymous_comments=True, anonymous_votes=True, live=False
            )
            self.act(db, initial)
            owner = proposer(self.r)["id"]
            questioner = next(
                member["id"] for member in self.r["members"] if member["id"] != owner
            )
            for _ in self.r["members"]:
                if actor(self.r) == questioner:
                    self.act(
                        db,
                        {
                            "kind": "change",
                            "comment": "누른 채 끌기로 바꿔주세요.",
                            "reason": "중간에 손을 떼면 선택이 끊겨요.",
                            "reply_to": 0,
                        },
                    )
                else:
                    self.act(db, {"pass": True})
            number = self.r["round"]["issues"][0]
            self.assertEqual((self.r["phase"], actor(self.r)), ("respond", owner))
            with self.assertRaises(ValueError):
                self.act(db, {"answers": [{"number": number, "body": "패스"}]})
            self.act(
                db,
                {
                    "answers": [
                        {
                            "number": number,
                            "body": "손을 떼지 않는 동작이군요. 제안하신 표현을 쓰겠습니다.",
                        }
                    ]
                },
            )
            self.store.save(db, self.p)
        self.store = Store(self.store.root)
        with self.store.tx() as db:
            self.p = self.store.load(db, self.p["id"])
            self.r = self.p["run"]
            self.assertEqual((self.r["phase"], actor(self.r)), ("followup", questioner))
            self.act(
                db,
                {
                    "stance": "settled",
                    "body": "네. 그 표현이면 손을 계속 누르는 동작이 분명해요.",
                },
            )
            for index in range(3):
                self.act(
                    db,
                    {
                        "vote": "REQUEST_CHANGES",
                        "reason": "합의한 '누른 채'를 파일에 적용해야 합니다.",
                    },
                )
                if index < 2:
                    self.assertNotIn("change_reasons", projection(self.r))
            prior = projection(self.r)
            self.assertEqual(
                prior["comments"][number - 1]["author"], f"comment-{number}"
            )
            self.assertNotIn("ballots", prior)
            self.assertEqual(len(prior["change_reasons"]), 3)
            self.assertEqual(self.r["phase"], "revision")
            with self.assertRaisesRegex(ValueError, "repeats"):
                self.act(db, {**initial, "rationale": "표현을 바꿨습니다."})
            self.act(
                db,
                {
                    **initial,
                    "rationale": "손을 유지한다는 지적에 따라 뒤를 채로 고쳤습니다.",
                    "operations": [
                        dict(type="create_file", path="ui.txt", content="누른 채 끌기")
                    ],
                },
            )
            for _ in range(3):
                self.act(db, {"pass": True})
            for _ in range(3):
                self.act(db, {"vote": "APPROVE"})
            execute(self.store, db, self.p)
            self.assertEqual(
                self.store.state(db, self.p)["files"]["ui.txt"], "누른 채 끌기"
            )

    def test_restart_mock(self):
        pid = self.p["id"]
        for _ in range(30):
            store = Store(self.temp.name)
            if not step(store, pid):
                break
        with store.tx() as db:
            p = store.load(db, pid)
            self.assertEqual(p["run"]["reason"], "All proposers passed")
            s = store.state(db, p)
            self.assertEqual(s["version"], 1)
            self.assertTrue(s["rules"])
            folder = db.execute("SELECT folder FROM states WHERE version=1").fetchone()[
                0
            ]
            for name, body in s["files"].items():
                self.assertEqual((Path(folder) / name).read_bytes(), body.encode())
            self.assertEqual(len(store.history(db, p, "applied")), 1)

    def test_tamper(self):
        with self.store.tx() as db:
            self.review(db)
            with self.assertRaises(ValueError):
                execute(self.store, db, self.p)
            for v in ("APPROVE", "REQUEST_CHANGES", "APPROVE"):
                self.act(db, {"vote": v})
            self.r["round"]["payload"]["operations"][0]["content"] = "tampered"
            execute(self.store, db, self.p)
            self.assertEqual(self.p["version"], 0)
            self.assertEqual(
                self.store.history(db, self.p)[0]["kind"], "execution_failed"
            )

    def test_errors(self):
        with replace("agent_teams.worker.mock", side_effect=TimeoutError):
            for _ in range(3):
                step(self.store, self.p["id"])
        with self.store.tx() as db:
            r = self.store.load(db, self.p["id"])["run"]
            self.assertEqual(
                (r["status"], r["tries"], r["phase"]), ("paused", 3, "proposal")
            )

    def test_patch_and_paths(self):
        d = "--- a/a\n+++ b/a\n@@ -1 +1 @@\n-old\n+new\n"
        self.assertEqual(patch("old\n", "a", d), "new\n")
        with self.assertRaises(ValueError):
            patch("other\n", "a", d)
        for path in ("../x", "C:/data", "/x", "a\\b", ".git/config", "NUL.txt"):
            with self.assertRaises(ValueError):
                path_name(path)


if __name__ == "__main__":
    unittest.main()
