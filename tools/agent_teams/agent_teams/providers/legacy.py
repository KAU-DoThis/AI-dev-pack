import json
import os
from urllib.request import Request, urlopen
from ..common import encoded, require


def legacy_model(ctx, instructions):
    # Compatibility for active runs saved before per-member provider routing.
    endpoint = os.environ["TEAM_ENDPOINT"].rstrip("/") + "/chat/completions"
    require(ctx["model"], "Set TEAM_MODEL")
    body = dict(
        model=ctx["model"],
        max_tokens=8192,
        messages=[
            dict(role="system", content=instructions),
            dict(role="user", content=encoded(ctx)),
        ],
        response_format={"type": "json_object"},
    )
    headers = {"Content-Type": "application/json"}
    if os.getenv("TEAM_API_KEY"):
        headers["Authorization"] = "Bearer " + os.environ["TEAM_API_KEY"]
    with urlopen(
        Request(endpoint, data=encoded(body).encode(), headers=headers), timeout=60
    ) as response:
        result = json.loads(response.read(1024 * 1024))
    return json.loads(result["choices"][0]["message"]["content"]), result.get("usage")
