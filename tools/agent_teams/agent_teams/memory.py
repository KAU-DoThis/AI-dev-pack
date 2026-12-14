from .common import digest, encoded, require
from .workspace import path_name
from .governance import actor, projection
from .file_work import window, proposed_values


def context(store, db, p):
    r = p["run"]
    state = store.state(db, p)
    events = store.history(db, p, limit=6)
    member = next(m for m in r["members"] if m["id"] == actor(r))
    ctx = dict(
        action_id=r["slot"],
        project=p["id"],
        run=r["id"],
        turn=r["turn"],
        revision=r["rev"],
        phase=r["phase"],
        goal=r["goal"],
        model=member.get("model", r["model"]),
        persona={k: v for k, v in member.items() if k not in ("reason", "connection")},
        base_state_version=p["version"],
        files=list(state["files"]),
        rules={k: v for k, v in state["rules"].items() if v["active"]},
        proposal=projection(r),
        summary=dict(
            state=p["version"],
            events=[
                {k: e[k] for k in ("seq", "kind", "turn", "revision")} for e in events
            ],
        ),
        reads=r.get("reads", []),
        last_error=r.get("last_error"),
        draft_plan=r.get("draft_plan"),
        rejected_plan=r.get("rejected_plan"),
        research_done=r.get("research_done", False),
        structured_research=r.get("structured_research", False),
        recent_decisions=[
            dict(
                seq=e["seq"],
                turn=e["turn"],
                decision=e["proposal"]["decision"],
                title=e["proposal"]["payload"]["title"],
            )
            for e in store.history(db, p, limit=4, kind="decision")
        ],
    )
    if p.get("file_work"):
        ctx["file_work"] = window(p["file_work"], state["files"])
        if (
            r["phase"] in ("comment", "respond", "followup", "vote")
            and r["round"]
            and r["round"]["payload"].get("rationale")
        ):
            ctx["file_work"]["proposed_values"] = proposed_values(
                p["file_work"], state, r["round"]
            )
        prior = state["files"].get(p["file_work"]["target"], "")
        ctx["previous_output_tail"] = prior[-900:]
        ctx["segment_values"] = r.get("segment_values")
        if r["phase"] == "proposal":
            previous = store.history(db, p, limit=1, kind="decision")
            if (
                previous
                and previous[0]["state"] == p["version"]
                and previous[0]["proposal"]["decision"] != "APPROVE"
            ):
                proposal = previous[0]["proposal"]
                ctx["previous_review"] = {
                    key: proposal[key]
                    for key in (
                        "decision",
                        "comments",
                        "answers",
                        "followups",
                        "change_reasons",
                    )
                    if key in proposal
                }
    if not r["policy"]["anonymous_comments"]:
        names = {participant["id"]: participant["name"] for participant in r["members"]}
        for discussion in (ctx["proposal"], ctx.get("previous_review")):
            if discussion:
                for comment in discussion["comments"]:
                    comment["author"] = names.get(comment["author"], comment["author"])
    if r["phase"] == "followup":
        ctx["responding_to"] = r["round"]["issues"][len(r["round"]["followups"])]
    require(len(encoded(ctx).encode()) <= 120000, "Context budget exceeded")
    return ctx


def read(store, db, p, request):
    state = store.state(db, p)
    op = request["tool"]
    if op == "read_file":
        name = path_name(request["path"])
        body = state["files"][name]
        offset = request.get("offset", 0)
        require(type(offset) == int and offset >= 0, "Invalid offset")
        return dict(
            path=name,
            base_hash=digest(body),
            offset=offset,
            length=len(body),
            content=body[offset : offset + 8192],
        )
    if op == "history":
        return store.history(
            db, p, request.get("query", ""), request.get("before", 2**63 - 1), limit=4
        )
    if op == "list_files":
        return list(state["files"])
    if op == "rules":
        return {k: v for k, v in state["rules"].items() if v["active"]}
    raise ValueError("Unknown read tool")
