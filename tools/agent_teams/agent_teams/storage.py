import json
import sqlite3
from itertools import groupby
from datetime import datetime, timezone
from contextlib import contextmanager
from pathlib import Path
from .agents import profiles
from .common import encoded, require, string, uid
from .config import DEFAULTS
from .governance import redact_history_event
from .workspace import write_snapshot


def migrate_profiles(db):
    db.execute(
        "CREATE TABLE IF NOT EXISTS catalog(kind TEXT,id TEXT,data TEXT,PRIMARY KEY(kind,id))"
    )
    for pid, raw in db.execute("SELECT id,data FROM projects").fetchall():
        project = json.loads(raw)
        if "memberships" in project:
            continue
        links = []
        for old in project.get("members", []):
            profile = profiles.save(db, old)
            links.append(
                dict(id=old["id"], profile_id=profile["id"], propose=old["propose"])
            )
        project["memberships"] = links
        project.pop("members", None)
        db.execute("UPDATE projects SET data=? WHERE id=?", (encoded(project), pid))


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "service.sqlite"
        with self.tx() as db:
            db.executescript("""
            CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,data TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY, project TEXT,data TEXT);
            CREATE TABLE IF NOT EXISTS audit(project TEXT,slot TEXT PRIMARY KEY,run TEXT,turn INTEGER,revision INTEGER,phase TEXT,member TEXT,action TEXT);
            CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, project TEXT, data TEXT);
            CREATE INDEX IF NOT EXISTS history ON events(project,seq);
            CREATE TABLE IF NOT EXISTS states(project TEXT,version INTEGER,data TEXT,folder TEXT,PRIMARY KEY(project,version));
            """)
        with self.tx() as db:
            migrate_profiles(db)

    @contextmanager
    def tx(self):
        db = sqlite3.connect(self.db, timeout=30)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    def publish(self, db, p, state):
        # Unreferenced staging directories after a crash are invisible to readers.
        folder = write_snapshot(self.root, p["id"], state["files"])
        db.execute(
            "INSERT INTO states VALUES(?,?,?,?)",
            (p["id"], state["version"], encoded(state), str(folder)),
        )
        p["version"] = state["version"]

    def create(self, db, data):
        policy = {**DEFAULTS, **data.get("policy", {})}
        for k in DEFAULTS:
            require(type(policy[k]) is type(DEFAULTS[k]), "Invalid policy")
        require(
            0 <= policy["revisions"] <= 20
            and min(policy["turns"], policy["calls"]) > 0,
            "Invalid limits",
        )
        p = dict(
            id=uid(),
            name=string(data["name"], 200),
            goal=string(data["goal"]),
            policy=policy,
            memberships=profiles.memberships(db, data.get("memberships", [])),
            run=None,
        )
        self.publish(db, p, dict(version=0, files={}, rules={}))
        self.save(db, p)
        return p

    def save(self, db, p):
        if p.get("run"):
            db.execute(
                "INSERT OR REPLACE INTO runs VALUES(?,?,?)",
                (p["run"]["id"], p["id"], encoded(p["run"])),
            )
        db.execute("INSERT OR REPLACE INTO projects VALUES(?,?)", (p["id"], encoded(p)))

    def load(self, db, pid):
        row = db.execute("SELECT data FROM projects WHERE id=?", (pid,)).fetchone()
        require(row, "Unknown project")
        return json.loads(row[0])

    def state(self, db, p):
        return json.loads(
            db.execute(
                "SELECT data FROM states WHERE project=? AND version=?",
                (p["id"], p["version"]),
            ).fetchone()[0]
        )

    def projects(self, db):
        result = []
        rows = db.execute("""
            SELECT p.id, p.data, (
                SELECT e.data FROM events e WHERE e.project = p.id
                ORDER BY e.seq DESC LIMIT 1
            )
            FROM projects p ORDER BY p.rowid DESC
        """)
        for key, raw, latest in rows:
            p = json.loads(raw)
            run = p.get("run") or {}
            item = dict(
                id=key, name=p["name"], goal_preview=" ".join(p["goal"].split())[:160],
                status=run.get("status"), turn=run.get("turn"),
                last_activity=json.loads(latest).get("created_at") if latest else None,
            )
            if p.get("file_work"):
                item["progress"] = {k: p["file_work"][k] for k in ("done", "total")}
            result.append(item)
        return result

    def project_ids(self, db):
        return [row[0] for row in db.execute("SELECT id FROM projects")]

    def audit(self, db, project, slot, run, turn, revision, phase, member, action):
        db.execute(
            "INSERT INTO audit VALUES(?,?,?,?,?,?,?,?)",
            (project, slot, run, turn, revision, phase, member, encoded(action)),
        )

    def event(self, db, p, kind, **details):
        r = p["run"] or {}
        data = dict(
            kind=kind,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            run=r.get("id"),
            turn=r.get("turn"),
            revision=r.get("rev"),
            state=p["version"],
            **details,
        )
        db.execute(
            "INSERT INTO events(project,data) VALUES(?,?)", (p["id"], encoded(data))
        )

    def history(self, db, p, query="", before=2**63 - 1, limit=20, *, kind=None):
        policy = (p.get("run") or {}).get("policy", p["policy"])
        result = []
        rows = db.execute(
            "SELECT seq,data FROM events WHERE project=? AND seq<? ORDER BY seq DESC",
            (p["id"], before),
        )
        for number, raw in rows:
            event = json.loads(raw)
            if kind and event["kind"] != kind:
                continue
            redact_history_event(event, policy)
            if query.casefold() in encoded(event).casefold():
                result.append(dict(seq=number, **event))
                if len(result) >= min(50, max(1, limit)):
                    break
        return result

    def discussions(self, db, p, query="", before=2**63 - 1, limit=6, category="all"):
        """Page complete turns; a search match includes the surrounding discussion."""
        policy = (p.get("run") or {}).get("policy", p["policy"])
        require(
            category in ("all", "errors", "revisions", "applied"),
            "Invalid discussion filter",
        )
        rows = db.execute(
            "SELECT seq,data FROM events WHERE project=? AND seq<? ORDER BY seq DESC",
            (p["id"], before),
        )
        events = (dict(seq=seq, **json.loads(raw)) for seq, raw in rows)
        threads = []
        for (run, turn), group in groupby(
            events, key=lambda e: (e.get("run"), e.get("turn"))
        ):
            visible = list(group)
            for event in visible:
                redact_history_event(event, policy)
            if category == "errors" and not any(
                e.get("kind") in ("action_error", "execution_failed") for e in visible
            ):
                continue
            if category == "revisions" and not any(
                e.get("kind") == "decision"
                and e["proposal"]["decision"] in ("REQUEST_CHANGES", "REVISION_LIMIT", "AUTHOR_REVISION")
                for e in visible
            ):
                continue
            if category == "applied" and not any(
                e.get("kind") == "applied" for e in visible
            ):
                continue
            if query and not any(
                query.casefold() in encoded(e).casefold() for e in visible
            ):
                continue
            if len(threads) == limit:
                return dict(threads=threads, before=threads[-1]["events"][0]["seq"])
            threads.append(dict(run=run, turn=turn, events=visible[::-1]))
        return dict(threads=threads, before=None)
