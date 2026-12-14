import json
from urllib.error import HTTPError, URLError
from .agents.runtime import mock, model
from .agents.contracts import (
    MAX_CALLS,
    MAX_READS,
    MAX_RETRIES,
    DraftPlan,
    Research,
    ToolError,
    EmptyOutput,
    OutputError,
    TruncatedOutput,
    tool_request,
)
from .common import uid
from .executor.approval import execute
from .governance import actor, accept
from .memory import context, read
from .file_work import InvalidFields


def diagnostic(error):
    if isinstance(error, EmptyOutput):
        return "empty_output", str(error)
    if isinstance(error, TruncatedOutput):
        return "truncated", str(error)
    if isinstance(error, json.JSONDecodeError):
        return (
            "invalid_json",
            f"Invalid JSON at line {error.lineno}, column {error.colno}; return one complete JSON object",
        )
    if isinstance(error, ToolError):
        return "read_tool", str(error)
    if isinstance(error, OutputError):
        return "schema", str(error)
    if isinstance(error, HTTPError):
        return "provider_http", f"Model server returned HTTP {error.code}"
    if isinstance(error, (TimeoutError, URLError, ConnectionError, OSError)):
        return "transport", "Model server timed out or could not be reached"
    if type(error) is ValueError or isinstance(error, InvalidFields):
        return "validation", str(error)[:300]
    return "runtime", "Unexpected " + type(error).__name__


def collect(store, db, p, requests, member):
    r = p["run"]
    reads = r.setdefault("reads", [])
    if len(requests) + len(reads) > MAX_READS:
        raise ToolError("Read limit reached; finish with the available evidence")
    for req in requests:
        name = req["tool"]
        try:
            answer = read(store, db, p, req)
        except (TypeError, KeyError, ValueError) as exc:
            raise ToolError(
                f"{name} failed; verify the listed path, offset or history cursor"
            ) from exc
        reads.append(dict(request=req, result=answer))
        store.audit(
            db,
            p["id"],
            uid(),
            r["id"],
            r["turn"],
            r["rev"],
            "read",
            member,
            dict(request=req, state=p["version"]),
        )
    # Reject an oversized batch before committing it to the next request.
    try:
        context(store, db, p)
    except ValueError as exc:
        raise ToolError(
            "Read results exceed context budget; select fewer files or narrower history"
        ) from exc
    if not requests or len(reads) >= MAX_READS:
        r["research_done"] = True


def step(store, pid):
    with store.tx() as db:
        p = store.load(db, pid)
        r = p["run"]
        if not r or r["status"] != "running":
            return False
        if r["phase"] == "revision" and (r["round"] or {}).get("next_draft"):
            # The proposer already authored these exact edits and reasons during discussion.
            # Submit them as a fresh revision with a new comment round and empty ballot.
            payload = r["round"]["next_draft"]
            try:
                accept(store, db, p, r["slot"], actor(r), payload)
                r.update(last_success="revision", calling=None)
            except (ValueError, KeyError) as error:
                r["round"].pop("next_draft", None)
                r.update(last_error=str(error), error_type="validation", calling=None)
                store.event(
                    db,
                    p,
                    "action_error",
                    phase="revision",
                    attempt=1,
                    detail=str(error),
                    status="running",
                    error="validation",
                )
            store.save(db, p)
            return True
        if r["phase"] == "execute":
            execute(store, db, p)
            if store.history(db, p, limit=1)[0]["kind"] == "applied":
                r["last_success"] = "execution"
            store.save(db, p)
            return True
        if r["calls"] >= r["policy"]["calls"] or r.get("slot_calls", 0) >= MAX_CALLS:
            reason = (
                "Call limit"
                if r["calls"] >= r["policy"]["calls"]
                else "Action call limit"
            )
            r.update(status="paused", reason=reason, calling=None)
            store.save(db, p)
            return False
        slot, member, attempt = r["slot"], actor(r), uid()
        r.update(
            calling=attempt, slot_calls=r.get("slot_calls", 0) + 1, calls=r["calls"] + 1
        )
        store.save(db, p)
        try:
            ctx = context(store, db, p)
            problem = None
        except ValueError as exc:
            problem = exc
        connection = next(m for m in r["members"] if m["id"] == member).get(
            "connection"
        )
    try:
        if problem:
            raise problem
        action, usage = (
            (mock(ctx), None) if r["mode"] == "mock" else model(ctx, connection)
        )
        with store.tx() as db:
            p = store.load(db, pid)
            r = p["run"]
            if (r["status"], r["slot"], r.get("calling")) != ("running", slot, attempt):
                return False
            if usage:
                r.setdefault("usage", []).append(usage)
            if isinstance(action, DraftPlan):
                r["draft_plan"] = dict(
                    reason=action.reason, operation_types=action.operation_types
                )
            elif isinstance(action, Research):
                collect(store, db, p, action.requests, member)
            elif not connection and isinstance(action, dict) and "tool" in action:
                # Existing legacy runs still express reads as JSON.
                req = tool_request(
                    action["tool"], {k: v for k, v in action.items() if k != "tool"}
                )
                collect(store, db, p, [req], member)
            else:
                phase = r["phase"]
                accept(store, db, p, slot, member, action)
                r["last_success"] = phase + "_pass" if action.get("pass") else phase
                for field in (
                    "reads",
                    "research_done",
                    "structured_research",
                    "draft_plan",
                    "rejected_plan",
                    "slot_calls",
                    "last_error",
                    "error_type",
                    "segment_values",
                ):
                    r.pop(field, None)
            r["calling"] = None
            store.save(db, p)
    except Exception as exc:
        category, message = diagnostic(exc)
        with store.tx() as db:
            p = store.load(db, pid)
            r = p["run"]
            if (r["status"], r["slot"], r.get("calling")) == ("running", slot, attempt):
                if not r.get("research_done") and (
                    category
                    in (
                        "read_tool",
                        "truncated",
                        "schema",
                        "invalid_json",
                        "empty_output",
                    )
                    or isinstance(exc, HTTPError)
                    and exc.code == 400
                ):
                    r["structured_research"] = True
                if r.get("draft_plan") and category == "validation":
                    r["rejected_plan"] = r.pop("draft_plan")
                tries = r["tries"] + 1
                reduced = None
                if isinstance(exc, InvalidFields):
                    r["segment_values"] = exc.good
                elif (
                    p.get("file_work")
                    and r["phase"] == "proposal"
                    and tries <= MAX_RETRIES
                    and category
                    in (
                        "truncated",
                        "invalid_json",
                        "schema",
                        "validation",
                        "empty_output",
                    )
                ):
                    work = p["file_work"]
                    size = min(
                        work.get("active_lines", work["lines"]),
                        work["total"] - work["done"],
                    )
                    if size > 1:
                        reduced = work["active_lines"] = max(1, size // 2)
                        r.pop("segment_values", None)
                r.update(
                    tries=tries, calling=None, last_error=message, error_type=category
                )
                if tries > MAX_RETRIES:
                    r.update(
                        status="paused", reason=f"Action failed ({category}): {message}"
                    )
                store.event(
                    db,
                    p,
                    "action_error",
                    attempt=tries,
                    error=category,
                    phase=r["phase"],
                    detail=message,
                    status=r["status"],
                )
                if reduced:
                    store.event(db, p, "range_split", lines=reduced)
                store.save(db, p)
    return True
