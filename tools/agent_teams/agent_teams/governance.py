import os
import random
from .common import digest, encoded, require, string, uid
from .executor.operations import candidate

from .config import CHOICES
from .agents.contracts import FILE_PASS, action_schema, validate
from . import file_work


def stated_reason(text):
    reason = string(text, 2400).strip()
    require(
        reason.casefold().strip(" .!?。")
        not in {
            "pass",
            "keep",
            "amend",
            "settled",
            "open",
            "approve",
            "패스",
            "유지",
            "수정",
            "없음",
            "n/a",
            "-",
        },
        "Explain the specific choice or answer in your own words, not just the action label",
    )
    return reason


def start(p, mode, members):
    require(
        mode in ("mock", "model") and any(m["propose"] for m in members),
        "Need a proposer and runtime",
    )
    require(not p["run"] or p["run"]["status"] == "ended", "Run already active")
    p["run"] = dict(
        id=uid(),
        status="running",
        mode=mode,
        policy=p["policy"].copy(),
        members=members,
        turn=1,
        rev=0,
        phase="proposal",
        slot=uid(),
        tries=0,
        calls=0,
        passes=0,
        round=None,
        reason="",
        goal=p["goal"],
        model=os.getenv("TEAM_MODEL", ""),
        seed=random.SystemRandom().randrange(2**53),
    )


def proposer(r):
    eligible = [m for m in r["members"] if m["propose"]]
    return eligible[(r["turn"] - 1) % len(eligible)]


def actor(r):
    q = r["round"]
    if r["phase"] == "followup":
        number = q["issues"][len(q["followups"])]
        return q["comment"][number - 1][0]
    if r["phase"] in ("comment", "vote"):
        phase = r["phase"]
        return q[phase + "_order"][len(q[phase])]
    return proposer(r)["id"]


def projection(r):
    q = r["round"]
    if not q:
        return None
    policy = r["policy"]
    result = {k: q[k] for k in ("ref", "payload", "digest", "decision")}
    result["comments"] = [
        dict(
            author=f"comment-{i+1}" if policy["anonymous_comments"] else a,
            body=b,
            **q.get("feedback", {}).get(str(i + 1), {}),
        )
        for i, (a, b) in enumerate(q["comment"])
    ]
    for field in ("issues", "answers", "followups", "reply_summary", "withdrawn"):
        if q.get(field):
            result[field] = q[field]
    if q["decision"] and q.get("change_reasons"):
        result["change_reasons"] = sorted(q["change_reasons"])
    if (q["decision"] or policy["live"]) and not q.get("withdrawn"):
        result["tally"] = {v: sum(b == v for a, b in q["vote"]) for v in CHOICES}
        if not policy["anonymous_votes"]:
            result["ballots"] = dict(q["vote"])
    return result


def advance(r):
    r.update(turn=r["turn"] + 1, rev=0, phase="proposal", round=None)
    if r["turn"] > r["policy"]["turns"]:
        r.update(status="paused", reason="Turn limit")


def accept(store, db, p, slot, member, action):
    r = p["run"]
    require(
        r["status"] == "running" and slot == r["slot"] and member == actor(r),
        "Expired action",
    )
    turn, revision = r["turn"], r["rev"]
    phase, q = r["phase"], r["round"]
    schema = action_schema(phase, p["version"])
    if p.get("file_work") and phase == "proposal":
        schema["anyOf"].append(FILE_PASS)
    validate(action, schema)
    if phase in ("revision", "comment", "respond", "followup", "vote"):
        reviewed = revision - 1 if phase == "revision" else revision
        require(
            q
            and q["ref"] == f'{r["id"]}-{turn}-{reviewed}'
            and q["digest"] == digest(encoded(q["payload"])),
            "Review revision mismatch",
        )
    if phase in ("proposal", "revision"):
        if phase == "proposal" and action.get("pass") is True:
            store.event(
                db,
                p,
                "proposal_pass",
                author=member,
                **({"reason": action["reason"]} if "reason" in action else {}),
            )
            r["passes"] += 1
            advance(r)
            if r["passes"] >= sum(m["propose"] for m in r["members"]):
                r.update(status="paused", reason="All proposers passed", passes=0)
        else:
            ref = f'{r["id"]}-{r["turn"]}-{r["rev"]}'
            current = store.state(db, p)
            proposed = candidate(current, action, ref)
            if "rationale" in action:
                stated_reason(action["rationale"])
            if phase == "revision" and action.get("rationale"):
                require(
                    candidate(current, action, q["ref"])
                    != candidate(current, q["payload"], q["ref"]),
                    "This revision repeats the previous operations. Change the actual proposal to address the requested edit.",
                )
            if p.get("file_work"):
                file_work.verify(
                    p["file_work"], current, proposed, action["operations"]
                )
            rng = random.Random(f'{r["seed"]}/{ref}')
            members = [m["id"] for m in r["members"]]
            r["round"] = dict(
                ref=ref,
                payload=action,
                digest=digest(encoded(action)),
                decision=None,
                comment=[],
                vote=[],
                comment_order=rng.sample(members, len(members)),
                vote_order=rng.sample(members, len(members)),
            )
            r.update(phase="comment", passes=0)
            store.event(db, p, "proposed", author=member, proposal=projection(r))
    elif phase == "comment":
        body = None if action == {"pass": True} else string(action["comment"], 2048)
        number = len(q["comment"]) + 1
        if action.get("kind"):
            require(
                0 <= action.get("reply_to", 0) < number, "Reply to an existing comment"
            )
            reason = stated_reason(action.get("reason"))
            if action["kind"] in ("change", "question"):
                wording = " ".join(body.split()).casefold()
                require(
                    all(
                        not old or " ".join(old.split()).casefold() != wording
                        for _, old in q["comment"]
                    ),
                    "That question or change was already raised. Reply with a new point, agree with the earlier comment, or pass.",
                )
            q.setdefault("feedback", {})[str(number)] = dict(
                kind=action["kind"], reason=reason, reply_to=action.get("reply_to", 0)
            )
            if action["kind"] in ("change", "question") and member != proposer(r)["id"]:
                q.setdefault("issues", []).append(number)
        q["comment"].append([member, body])
        store.event(
            db, p, "comment", number=number, comment=projection(r)["comments"][-1]
        )
        if len(q["comment"]) == len(r["members"]):
            r["phase"] = "respond" if q.get("issues") else "vote"
    elif phase == "respond":
        answers = action["answers"]
        require(
            [a["number"] for a in answers] == q["issues"],
            "Answer each open comment in order",
        )
        for answer in answers:
            stated_reason(answer["body"])
        if any(a.get("disposition") == "amend" for a in answers):
            summary = stated_reason(action.get("summary"))
            if p.get("file_work"):
                current = store.state(db, p)
                draft = file_work.amend(p["file_work"], current, q, answers, summary)
                new = candidate(current, draft, q["ref"])
                file_work.verify(p["file_work"], current, new, draft["operations"])
                q["next_draft"] = draft
        if action.get("summary"):
            q["reply_summary"] = action["summary"]
        q["answers"] = answers
        q["followups"] = []
        store.event(
            db,
            p,
            "respond",
            author=member,
            answers=answers,
            summary=q.get("reply_summary", ""),
        )
        r["phase"] = "followup"
    elif phase == "followup":
        stated_reason(action["body"])
        number = q["issues"][len(q["followups"])]
        reply = dict(number=number, **action)
        q["followups"].append(reply)
        store.event(db, p, "followup", **reply)
        if len(q["followups"]) == len(q["issues"]):
            if any(a.get("disposition") == "amend" for a in q["answers"]):
                q["withdrawn"] = True
                q["decision"] = (
                    "AUTHOR_REVISION"
                    if r["rev"] < r["policy"]["revisions"]
                    else "REVISION_LIMIT"
                )
                store.event(db, p, "decision", proposal=projection(r))
                if q["decision"] == "AUTHOR_REVISION":
                    r.update(phase="revision", rev=r["rev"] + 1)
                else:
                    advance(r)
            else:
                r["phase"] = "vote"
    elif phase == "vote":
        choice = action["vote"]
        require(choice in CHOICES, "Invalid ballot")
        if choice == "REQUEST_CHANGES" and q["payload"].get("rationale"):
            q.setdefault("change_reasons", []).append(
                stated_reason(action.get("reason"))
            )
        q["vote"].append([member, choice])
        if len(q["vote"]) == len(r["members"]):
            votes = [v for _, v in q["vote"]]
            decision = next(
                (v for v in CHOICES if votes.count(v) > len(votes) // 2), "NO_MAJORITY"
            )
            if decision == "REQUEST_CHANGES" and r["rev"] >= r["policy"]["revisions"]:
                decision = "REVISION_LIMIT"
            q["decision"] = decision
            store.event(db, p, "decision", proposal=projection(r))
            if decision == "APPROVE":
                r["phase"] = "execute"
            elif decision == "REQUEST_CHANGES":
                r.update(phase="revision", rev=r["rev"] + 1)
            else:
                advance(r)
    else:
        raise ValueError("No agent action")
    store.audit(db, p["id"], slot, r["id"], turn, revision, phase, member, action)
    r.update(slot=uid(), tries=0)


def redact_history_event(event, policy):
    """Apply the current run policy to a decoded public event before searching it."""
    proposal = event.get("proposal", {})
    if policy["anonymous_comments"]:
        if "comment" in event:
            event["comment"]["author"] = "anonymous"
        for i, comment in enumerate(proposal.get("comments", [])):
            comment["author"] = f"comment-{i+1}"
    if policy["anonymous_votes"]:
        proposal.pop("ballots", None)
