from ..common import digest, encoded, require, uid
from ..governance import advance
from .operations import candidate
from .. import file_work


def execute(store, db, p):
    r = p["run"]
    require(r["status"] == "running" and r["phase"] == "execute", "No pending approval")
    q = r["round"]
    records = store.history(db, p, q["ref"], limit=1)
    try:
        require(
            q["ref"] == f'{r["id"]}-{r["turn"]}-{r["rev"]}', "Wrong approved revision"
        )
        require(records and records[0]["kind"] == "decision", "Missing decision")
        approved = records[0]["proposal"]
        require(
            approved["ref"] == q["ref"]
            and approved["decision"] == "APPROVE"
            and q["digest"] == approved["digest"] == digest(encoded(q["payload"])),
            "Approval mismatch",
        )
        current = store.state(db, p)
        new = candidate(current, q["payload"], q["ref"])
        work = p.get("file_work")
        if work:
            end = file_work.verify(work, current, new, q["payload"]["operations"])
        progress = {}
        if work:
            repair = work.get("repair_line")
            progress = dict(
                first=repair or work["done"] + 1,
                last=end,
                total=work["total"],
                repair=bool(repair),
            )
            updated = {
                **work,
                "done": work["done"] if repair else end,
                "target_hash": digest(new["files"][work["target"]]),
            }
            updated.pop("active_lines", None)
            if repair or updated["done"] == updated["total"]:
                file_work.schedule_repairs(updated, new["files"])
        store.publish(db, p, new)
        if work:
            p["file_work"] = updated
        store.event(db, p, "applied", execution_key=q["ref"], **progress)
        if (
            work
            and updated["done"] == updated["total"]
            and not updated.get("repair_line")
        ):
            r.update(status="ended", reason="File complete", slot=uid())
            return
    except (ValueError, KeyError, OSError) as error:
        store.event(
            db, p, "execution_failed", execution_key=q["ref"], reason=str(error)
        )
    advance(r)
    r["slot"] = uid()
