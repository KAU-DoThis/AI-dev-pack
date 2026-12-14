"""Shared SQLite records for agent profiles and provider connections."""

import json
from .common import encoded, require


def records(db, kind):
    return [
        json.loads(row[0])
        for row in db.execute(
            "SELECT data FROM catalog WHERE kind=? ORDER BY rowid", (kind,)
        )
    ]


def get(db, kind, key):
    row = db.execute(
        "SELECT data FROM catalog WHERE kind=? AND id=?", (kind, key)
    ).fetchone()
    require(row, "등록 항목을 찾을 수 없습니다")
    return json.loads(row[0])


def put(db, kind, item):
    db.execute(
        "INSERT INTO catalog VALUES(?,?,?) ON CONFLICT(kind,id) DO UPDATE SET data=excluded.data",
        (kind, item["id"], encoded(item)),
    )
    return item
