import json
import tempfile
import unittest
from unittest.mock import patch
from agent_teams.agents import profiles
from agent_teams.providers import connections
from agent_teams import catalog_store as catalog
from agent_teams.storage import Store
from agent_teams.common import encoded
from agent_teams.projects import manage
from agent_teams.worker import step


class Profiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = temp.name
        self.store = Store(self.path)

    def test_migration_preserves_ids_and_does_not_merge(self):
        with self.store.tx() as db:
            for pid in ("a", "b"):
                old = dict(
                    id=pid,
                    name=pid,
                    members=[
                        dict(id="participant", name="Same", persona=pid, propose=True)
                    ],
                    run={"members": [{"id": "participant"}]},
                )
                db.execute("INSERT INTO projects VALUES(?,?)", (pid, encoded(old)))
            db.execute("INSERT INTO events(project,data) VALUES('a','{}')")
        Store(self.path)
        Store(self.path)
        with self.store.tx() as db:
            self.assertEqual(len(catalog.records(db, "agents")), 2)
            p = self.store.load(db, "a")
            self.assertEqual(p["memberships"][0]["id"], "participant")
            self.assertEqual(p["run"], {"members": [{"id": "participant"}]})
            self.assertEqual(db.execute("SELECT count(*) FROM events").fetchone()[0], 1)

    def test_live_routing_and_tool_result(self):
        with self.store.tx() as db:
            links = []
            for i in range(2):
                c = connections.save(
                    db,
                    dict(name=str(i), url=f"http://localhost:{11434+i}"),
                )
                c.update(status="online", models=[f"model{i}"])
                catalog.put(db, "connections", c)
                a = profiles.save(
                    db,
                    dict(
                        name=f"A{i}",
                        persona=f"Persona{i}",
                        traits=[f"Trait{i}"],
                        connection_id=c["id"],
                        model=f"model{i}",
                    ),
                )
                links.append(dict(profile_id=a["id"], propose=True))
            p = self.store.create(
                db, dict(name="Routing", goal="Read and pass", memberships=links)
            )
            manage(self.store, db, p, "upload", dict(path="in.txt", content="source"))
            manage(self.store, db, p, "start", dict(mode="model"))
        traces = []

        def gather(connection, model, messages, tools):
            traces.append(
                (model, connection["url"], json.loads(messages[1]["content"]), None)
            )
            return [
                dict(function=dict(name="read_file", arguments={"path": "in.txt"}))
            ], {}

        def chat(connection, model, messages, structured, *, retry=False):
            ctx = json.loads(messages[1]["content"])
            if "ready" in structured.get("anyOf", [{}])[0].get("properties", {}):
                return json.dumps({"ready": True}), {}
            traces.append((model, connection["url"], ctx, ctx["reads"][-1]["result"]))
            return (
                json.dumps(
                    dict(reason="Nothing missing", decision="pass", operation_types=[])
                ),
                {},
            )

        with patch("agent_teams.providers.ollama.gather", side_effect=gather), patch(
            "agent_teams.providers.ollama.chat", side_effect=chat
        ):
            for _ in range(6):
                step(self.store, p["id"])
        for i in range(2):
            m, url, ctx, result = traces[2 * i + 1]
            self.assertEqual((m, url), (f"model{i}", f"http://localhost:{11434+i}"))
            self.assertEqual(ctx["persona"]["traits"], [f"Trait{i}"])
            self.assertEqual(ctx["persona"]["persona"], f"Persona{i}")
            self.assertEqual(result["content"], "source")
            self.assertIsNone(traces[2 * i][3])

    def test_missing_model_and_offline_profile(self):
        with self.store.tx() as db:
            a = profiles.save(db, dict(name="Offline", persona="Review"))
            link = dict(profile_id=a["id"], propose=True)
            p = self.store.create(db, dict(name="p", goal="g", memberships=[link]))
            with self.assertRaises(ValueError):
                manage(self.store, db, p, "start", dict(mode="model"))
            c = connections.save(db, dict(name="Local"))
            c.update(status="online", models=["other"])
            catalog.put(db, "connections", c)
            profiles.save(db, {**a, "connection_id": c["id"]}, a["id"])
            with self.assertRaisesRegex(ValueError, "ollama pull gemma4:e4b"):
                manage(self.store, db, p, "start", dict(mode="model"))
