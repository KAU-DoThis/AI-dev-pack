from . import catalog_store
from .agents import profiles
from .common import require, string, uid
from .governance import actor, advance, projection, start
from .workspace import upload
from . import file_work
from .config import DEFAULTS


def setup_file_work(store, db, p, options, policy):
    require(
        not p.get("file_work") and (not p.get("run") or p["run"]["status"] == "ended"),
        "Configure file work before starting a new run",
    )
    state = store.state(db, p)
    work = file_work.configure(state, options)
    p["file_work"] = work
    # A full traversal should fit the default run budget. Explicit limits still apply.
    estimate = (
        1
        + work["total"] // work["lines"]
        + len(state["files"][work["source"]].encode()) // file_work.CHUNK_BYTES
    )
    if "turns" not in policy and p["policy"]["turns"] == DEFAULTS["turns"]:
        p["policy"]["turns"] = max(p["policy"]["turns"], 2 * estimate)
    if "calls" not in policy and p["policy"]["calls"] == DEFAULTS["calls"]:
        p["policy"]["calls"] = max(
            p["policy"]["calls"], 2 * estimate * (2 * len(p["memberships"]) + 3)
        )


def manage(store, db, p, op, data):
    r = p["run"]
    boundary = (
        not r
        or r["status"] == "ended"
        or (r["status"] == "paused" and r["phase"] == "proposal")
    )
    if op == "upload":
        require(boundary, "Upload requires turn boundary")
        work = p.get("file_work")
        require(
            not work
            or data["path"].casefold()
            not in (work["source"].casefold(), work["target"].casefold()),
            "Source and output belong to the configured file work",
        )
        upload(store, db, p, data)
        if r and r["status"] == "paused":
            for field in (
                "reads",
                "research_done",
                "structured_research",
                "draft_plan",
                "rejected_plan",
                "last_error",
                "error_type",
                "segment_values",
            ):
                r.pop(field, None)
    elif op == "configure":
        require(boundary, "Configuration frozen")
        for key in ("name", "goal"):
            if key in data:
                p[key] = string(data[key], 200 if key == "name" else 8192)
        for key, value in data.get("policy", {}).items():
            require(
                key in p["policy"] and type(value) is type(p["policy"][key]),
                "Invalid policy",
            )
            if key == "revisions":
                require(0 <= value <= 20, "Invalid revisions")
            if key in ("turns", "calls"):
                require(value > 0, "Invalid limit")
            p["policy"][key] = value
        if "memberships" in data:
            p["memberships"] = profiles.memberships(
                db, data["memberships"], p["memberships"]
            )
        if data.get("file_work"):
            setup_file_work(store, db, p, data["file_work"], data.get("policy", {}))
    elif op == "member":
        require(boundary, "Membership frozen")
        links = p["memberships"]
        if "id" in data:
            link = next((l for l in links if l["id"] == data["id"]), None)
            require(link, "Unknown member")
            profiles.save(
                db,
                {**catalog_store.get(db, "agents", link["profile_id"]), **data},
                link["profile_id"],
            )
            require(type(data["propose"]) is bool, "Invalid proposal permission")
            link["propose"] = data["propose"]
        else:
            profile = profiles.save(db, data)
            p["memberships"] = profiles.memberships(
                db,
                [*links, dict(profile_id=profile["id"], propose=data["propose"])],
                links,
            )
    elif op == "start":
        if p.get("file_work"):
            require(data["mode"] == "model", "Segmented work requires model execution")
            require(
                p["file_work"]["done"] < p["file_work"]["total"]
                or p["file_work"].get("repair_line"),
                "All source lines are already applied",
            )
        members = profiles.resolve(db, p)
        if data["mode"] == "model":
            problems = [m["name"] + " · " + m["reason"] for m in members if m["reason"]]
            require(not problems, ", ".join(problems))
        start(p, data["mode"], members)
        store.event(db, p, "started")
    elif op == "pause":
        require(r and r["status"] == "running", "Run not active")
        r.update(status="paused", slot=uid(), reason="User pause")
    elif op == "resume":
        require(r and r["status"] == "paused", "Run not paused")
        work = p.get("file_work")
        if work and work.get("repair_line") and r["phase"] != "execute":
            files = store.state(db, p)["files"]
            part = file_work.window(work, files)
            if file_work.signature(part) == file_work.signature(
                {**part, "source_lines": part["old_lines"]}
            ):
                store.event(db, p, "repair_resolved", line=work["repair_line"])
                advance(r)
                for field in (
                    "segment_values",
                    "draft_plan",
                    "rejected_plan",
                    "last_error",
                    "error_type",
                ):
                    r.pop(field, None)
        if (
            work
            and r["phase"] == "proposal"
            and not r.get("draft_plan")
            and r.get("segment_values") is None
        ):
            file_work.schedule_repairs(work, store.state(db, p)["files"])
        if r["turn"] > r["policy"]["turns"]:
            r["policy"]["turns"] += p["policy"]["turns"]
        if r["calls"] >= r["policy"]["calls"]:
            r["policy"]["calls"] += p["policy"]["calls"]
        if r["tries"] and r.get("draft_plan"):
            r["rejected_plan"] = r.pop("draft_plan")
        r.update(
            status="running", slot=uid(), tries=0, slot_calls=0, calling=None, reason=""
        )
        if work and work["done"] == work["total"] and not work.get("repair_line"):
            r.update(status="ended", reason="File complete")
    elif op == "end":
        require(r and r["status"] != "ended", "Run not active")
        if r["phase"] == "execute":
            store.event(db, p, "execution_cancelled", execution_key=r["round"]["ref"])
        r.update(status="ended", reason="User ended", slot=uid())
        store.event(db, p, "ended")
    else:
        raise ValueError("Unknown command")
    store.save(db, p)


def project_detail(store, db, p):
    r = p["run"]
    s = store.state(db, p)
    result = {k: v for k, v in p.items() if k != "run"}
    if p.get("file_work"):
        work = p["file_work"]
        result["file_work"] = {
            **work,
            "next_end": file_work.window(work, s["files"])["end"],
        }
    result.update(
        members=profiles.resolve(db, p),
        files=list(s["files"]),
        rules={k: v for k, v in s["rules"].items() if v["active"]},
        run=(
            None
            if not r
            else {
                k: r[k]
                for k in (
                    "id",
                    "status",
                    "turn",
                    "phase",
                    "rev",
                    "reason",
                    "calls",
                    "mode",
                )
            }
        ),
        run_members=r["members"] if r else [],
        proposal=projection(r) if r else None,
    )
    if r:
        phase = r["phase"]
        # Named ballots remain private while a hidden live count could be reconstructed.
        show_actor = (
            phase in ("proposal", "revision", "respond")
            or phase in ("comment", "followup")
            and not r["policy"]["anonymous_comments"]
            or phase == "vote"
            and not r["policy"]["anonymous_votes"]
            and r["policy"]["live"]
        )
        name = (
            next((m["name"] for m in r["members"] if m["id"] == actor(r)), None)
            if show_actor and r["status"] != "ended"
            else None
        )
        result["run"].update(
            actor_name=name,
            calling=bool(r.get("calling")) and r["status"] == "running",
            tries=r["tries"],
            error_type=r.get("error_type"),
            last_error=r.get("last_error"),
            last_success=r.get("last_success"),
        )
    return result
