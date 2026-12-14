import json
from urllib.request import Request, urlopen
from ..agents.contracts import EmptyOutput, OutputError, TruncatedOutput


def request(connection, path, body=None):
    req = Request(
        connection["url"] + path,
        headers={"Content-Type": "application/json"},
        data=(
            None
            if body is None
            else json.dumps(body, ensure_ascii=False, allow_nan=False).encode()
        ),
    )
    with urlopen(req, timeout=120 if body else 8) as response:
        return json.loads(response.read(2 * 1024 * 1024))


def tags(connection):
    return [item["name"] for item in request(connection, "/api/tags")["models"]]


def chat(connection, model, messages, structured=False, *, retry=False, context_size=None):
    body = dict(model=model, messages=messages, stream=False)
    if structured:
        body.update(
            think=False,
            format=structured if isinstance(structured, dict) else "json",
            options={"temperature": 0.35 if retry else 0, "num_predict": 8192},
        )
        if context_size:
            body["options"]["num_ctx"] = context_size
    result = request(connection, "/api/chat", body)
    if result.get("done_reason") == "length":
        raise TruncatedOutput(
            "Output token limit reached; submit a smaller complete action"
        )
    content = result.get("message", {}).get("content")
    if not isinstance(content, str) or not content.strip():
        raise EmptyOutput(
            "Empty model response; return an object matching the current schema"
        )
    return content, {
        k: result[k] for k in ("prompt_eval_count", "eval_count") if k in result
    }


def gather(connection, model, messages, tools):
    result = request(
        connection,
        "/api/chat",
        dict(
            model=model,
            messages=messages,
            tools=tools,
            stream=False,
            think=False,
            options={"temperature": 0, "num_predict": 2048},
        ),
    )
    if result.get("done_reason") == "length":
        raise TruncatedOutput("Incomplete research response; request fewer tools")
    message = result.get("message", {})
    calls = message.get("tool_calls", [])
    if not isinstance(calls, list):
        raise OutputError("Expected an array of native tool calls")
    if not calls and not (
        isinstance(message.get("content"), str) and message["content"].strip()
    ):
        raise EmptyOutput("Empty research response; choose a read or indicate ready")
    return calls, {
        k: result[k] for k in ("prompt_eval_count", "eval_count") if k in result
    }
