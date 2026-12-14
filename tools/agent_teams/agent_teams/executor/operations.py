import copy
import re
from ..common import digest, encoded, require, string
from ..workspace import path_name
from ..config import MAX_FILE_BYTES


def patch(source, path, diff):
    lines = diff.splitlines(True)
    require(lines[:2] == [f"--- a/{path}\n", f"+++ b/{path}\n"], "Patch path mismatch")
    source = source.splitlines(True)
    result, cursor, i = [], 0, 2
    require(i < len(lines), "Empty patch")
    while i < len(lines):
        header = re.fullmatch(
            r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@[^\n]*\n?", lines[i]
        )
        require(header, "Invalid hunk header")
        old, old_count, new, new_count = (int(x or 1) for x in header.groups())
        start = old - int(old_count > 0)
        require(cursor <= start <= len(source), "Invalid hunk position")
        result.extend(source[cursor:start])
        require(len(result) == new - int(new_count > 0), "Invalid output position")
        cursor, consumed, added = start, 0, 0
        i += 1
        while i < len(lines) and not lines[i].startswith("@@ "):
            tag, body = lines[i][0], lines[i][1:]
            i += 1
            if (
                i < len(lines)
                and lines[i].rstrip("\n") == "\\ No newline at end of file"
            ):
                body = body.removesuffix("\n")
                i += 1
            require(tag in " +-", "Invalid patch line")
            if tag in " -":
                require(
                    cursor < len(source) and source[cursor] == body,
                    "Patch context mismatch",
                )
                cursor += 1
                consumed += 1
            if tag in " +":
                result.append(body)
                added += 1
        require((consumed, added) == (old_count, new_count), "Hunk length mismatch")
    return "".join(result + source[cursor:])


def candidate(state, payload, ref):
    require(
        payload["schema_version"] == 1
        and payload["base_state_version"] == state["version"],
        "Stale state or schema",
    )
    string(payload["title"], 256)
    string(payload["description"])
    require(len(encoded(payload).encode()) <= 32768, "Proposal too large")
    ops = payload["operations"]
    require(isinstance(ops, list) and 0 < len(ops) <= 32, "Invalid operations")
    result = copy.deepcopy(state)
    files, rules = result["files"], result["rules"]
    touched = set()
    for index, op in enumerate(ops):
        kind = op["type"]
        if kind in ("create_file", "update_file", "delete_file"):
            path = path_name(op["path"])
            key = ("file", path.casefold())
            if kind == "create_file":
                require(path not in files, "File exists: create_file requires a new path. Inspect existing work, then choose a useful update, rule change, or proposal pass.")
                files[path] = op["content"]
            else:
                require(
                    path in files and digest(files[path]) == op["base_hash"],
                    "File hash mismatch",
                )
                if kind == "delete_file":
                    del files[path]
                else:
                    files[path] = patch(files[path], path, op["diff"])
            if path in files:
                require(
                    isinstance(files[path], str)
                    and "\x00" not in files[path]
                    and len(files[path].encode()) <= MAX_FILE_BYTES,
                    "Invalid file",
                )
        else:
            require(
                kind in ("create_rule", "update_rule", "delete_rule"),
                "Unknown operation",
            )
            rid = f"{ref}-{index}" if kind == "create_rule" else op["rule_id"]
            key = ("rule", rid)
            previous = rules.get(rid)
            if kind != "create_rule":
                require(
                    previous
                    and previous["active"]
                    and op["expected_version"] == previous["version"],
                    "Rule version mismatch",
                )
            if kind == "delete_rule":
                string(op["reason"])
            spec = previous["rule"] if kind == "delete_rule" else op["rule"]
            for field in ("title", "content", "category", "rationale"):
                string(spec[field])
            require(
                isinstance(spec["scope"], list)
                and spec["scope"]
                and all(isinstance(p, str) and p for p in spec["scope"]),
                "Invalid scope",
            )
            for pattern in spec["scope"]:
                require(
                    len(pattern) <= 240
                    and all(
                        re.fullmatch(r"[\w *.?-]+", part) and part not in (".", "..")
                        for part in pattern.split("/")
                    ),
                    "Invalid scope pattern",
                )
            rules[rid] = dict(
                rule=spec,
                active=kind != "delete_rule",
                source=ref,
                version=1 if not previous else previous["version"] + 1,
            )
        require(key not in touched, "Repeated operation target")
        touched.add(key)
    paths = {p.casefold() for p in files}
    require(
        len(paths) == len(files)
        and all(
            "/".join(p.split("/")[:i]) not in paths
            for p in paths
            for i in range(1, len(p.split("/")))
        ),
        "Path collision",
    )
    result["version"] += 1
    return result
