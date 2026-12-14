"""Wire contracts shared by constrained generation and server-side validation."""

from dataclasses import dataclass
import difflib
from ..common import digest
from ..executor.operations import patch
from ..config import CHOICES

MAX_READS = 10
MAX_RETRIES = 2
MAX_CALLS = MAX_READS + 3 + 2 * MAX_RETRIES


class OutputError(ValueError):
    """A safe diagnostic containing only schema fields and expected values."""


class ToolError(OutputError):
    pass


class EmptyOutput(OutputError):
    pass


class TruncatedOutput(OutputError):
    pass


def obj(required=None, optional=None):
    required = required or {}
    return dict(
        type="object",
        properties={**required, **(optional or {})},
        required=list(required),
        additionalProperties=False,
    )


def array(items, low, high):
    return dict(type="array", items=items, minItems=low, maxItems=high)


TEXT = {"type": "string", "minLength": 1}
INTEGER = {"type": "integer", "minimum": 0}
PASS = obj({"pass": {"type": "boolean", "const": True}})
FILE_PASS = obj(
    {
        "pass": {"type": "boolean", "const": True},
        "reason": {"type": "string", "minLength": 1, "maxLength": 240},
    }
)
RULE = obj(
    dict(
        title=TEXT,
        category=TEXT,
        content=TEXT,
        rationale=TEXT,
        scope=array(TEXT, 1, 128),
    )
)
OPERATIONS = {
    "create_file": dict(path=TEXT, content={"type": "string"}),
    "update_file": dict(path=TEXT, base_hash=TEXT, diff=TEXT),
    "delete_file": dict(path=TEXT, base_hash=TEXT),
    "create_rule": dict(rule=RULE),
    "update_rule": dict(rule_id=TEXT, expected_version=INTEGER, rule=RULE),
    "delete_rule": dict(rule_id=TEXT, expected_version=INTEGER, reason=TEXT),
}
TOOL_ARGS = {
    "read_file": obj({"path": TEXT}, {"offset": INTEGER}),
    "list_files": obj(),
    "rules": obj(),
    "history": obj(
        optional={
            "query": {"type": "string", "maxLength": 1024},
            "before": {"type": "integer", "minimum": 0, "maximum": 2**63 - 1},
        }
    ),
}
DESCRIPTIONS = {
    "read_file": "Read up to 8192 characters of a listed project file and its exact hash.",
    "list_files": "List the current project paths.",
    "rules": "Read all active official rules.",
    "history": "Search visible project history, newest first. before is an exclusive event number.",
}


def native_tools():
    return [
        dict(
            type="function",
            function=dict(name=k, description=DESCRIPTIONS[k], parameters=v),
        )
        for k, v in TOOL_ARGS.items()
    ]


def research_schema(reads=()):
    choices = [obj({"ready": {"type": "boolean", "const": True}})]
    completed = {x["request"]["tool"] for x in reads}
    for name, spec in TOOL_ARGS.items():
        if name in ("list_files", "rules") and name in completed:
            continue
        fields = {
            "tool": {"type": "string", "const": name},
            **{k: spec["properties"][k] for k in spec["required"]},
        }
        choices.append(
            obj(
                fields,
                {
                    k: v
                    for k, v in spec["properties"].items()
                    if k not in spec["required"]
                },
            )
        )
    return {"anyOf": choices}


@dataclass(frozen=True)
class Research:
    requests: list


def tool_request(name, args):
    if not isinstance(name, str) or name not in TOOL_ARGS:
        raise ToolError("Unknown read tool. Use one of: " + ", ".join(TOOL_ARGS))
    try:
        validate(args, TOOL_ARGS[name], name)
    except OutputError as exc:
        raise ToolError(str(exc)) from exc
    return {"tool": name, **args}


@dataclass(frozen=True)
class DraftPlan:
    reason: str
    operation_types: list[str]


def intent_schema(phase):
    decisions = ["propose", "pass"] if phase == "proposal" else ["propose"]
    return obj(
        dict(
            decision={"type": "string", "enum": decisions},
            operation_types=array(
                {"type": "string", "enum": list(OPERATIONS)}, 0, len(OPERATIONS)
            ),
            reason={**TEXT, "maxLength": 300},
        )
    )


def reconsider_schema():
    alternative = obj(
        dict(
            difference={**TEXT, "maxLength": 300},
            operation_types=array(
                {"type": "string", "enum": list(OPERATIONS)}, 1, len(OPERATIONS)
            ),
        )
    )
    return {"anyOf": [PASS, alternative]}


NOTE = {"type": "string", "minLength": 1, "maxLength": 600}
POSITION = {"type": "string", "enum": ["note", "agree", "question", "change"]}
DISPOSITION = {"type": "string", "enum": ["keep", "amend"]}
ANSWER_EDIT = {
    "disposition": DISPOSITION,
    "line": INTEGER,
    "before": {"type": "string"},
    "after": {"type": "string"},
}


def action_schema(phase, version, kinds=None, originals=None):
    if phase == "respond":
        return obj(
            {
                "answers": array(
                    obj({"number": INTEGER, "body": NOTE}, ANSWER_EDIT), 1, 32
                )
            },
            {"summary": NOTE},
        )
    if phase == "followup":
        return obj(
            {"stance": {"type": "string", "enum": ["settled", "open"]}, "body": NOTE}
        )
    if phase == "vote":
        return obj({"vote": {"type": "string", "enum": CHOICES}}, {"reason": NOTE})
    if phase == "comment":
        return {
            "anyOf": [
                obj(
                    {"comment": {**TEXT, "maxLength": 2048}},
                    {"kind": POSITION, "reason": NOTE, "reply_to": INTEGER},
                ),
                PASS,
            ]
        }
    if phase not in ("proposal", "revision"):
        raise OutputError("No model action for this phase")
    ops = [
        obj({"type": {"type": "string", "const": kind}, **fields})
        for kind, fields in OPERATIONS.items()
        if kinds is None or kind in kinds
    ]
    if originals and kinds and "update_file" in kinds:
        # Complete reads support a compact model wire representation. The canonical
        # proposal and the executor always use an exact, reviewable unified diff.
        ops = [v for v in ops if v["properties"]["type"]["const"] != "update_file"]
        for path, content in originals.items():
            ops.append(
                obj(
                    {
                        "type": {"type": "string", "const": "update_file"},
                        "path": {"type": "string", "const": path},
                        "base_hash": {"type": "string", "const": digest(content)},
                        "new_content": {"type": "string"},
                    }
                )
            )
        ops.append(
            obj(
                {
                    "type": {"type": "string", "const": "update_file"},
                    **OPERATIONS["update_file"],
                }
            )
        )
    proposal = obj(
        dict(
            schema_version={"type": "integer", "const": 1},
            base_state_version={"type": "integer", "const": version},
            title=TEXT,
            description=TEXT,
            operations=array({"anyOf": ops}, 1, 32),
        ),
        {"rationale": NOTE},
    )
    return (
        {"anyOf": [proposal, PASS]}
        if phase == "proposal" and kinds is None
        else proposal
    )


def validate(value, schema, path="response"):
    """Validate the closed subset of JSON Schema used by the contracts above."""
    if "anyOf" in schema:
        variants = schema["anyOf"]
        if not isinstance(value, dict):
            raise OutputError(f"{path} must be an object")

        def match(variant):
            fields = variant["properties"]
            constants = sum(
                value.get(k) == spec["const"]
                for k, spec in fields.items()
                if "const" in spec
            )
            return constants, len(value.keys() & fields.keys())

        first_error = None
        for variant in sorted(variants, key=match, reverse=True):
            try:
                return validate(value, variant, path)
            except OutputError as exc:
                if first_error is None:
                    first_error = exc
        raise first_error
    kind = schema["type"]
    if (
        type(value)
        is not {
            "integer": int,
            "boolean": bool,
            "string": str,
            "array": list,
            "object": dict,
        }[kind]
    ):
        raise OutputError(f"{path} must be {kind}")
    if "const" in schema and value != schema["const"]:
        raise OutputError(f"{path} must equal {schema['const']}")
    if "enum" in schema and value not in schema["enum"]:
        raise OutputError(f"{path} must be one of " + ", ".join(schema["enum"]))
    if kind == "object":
        for key in schema["required"]:
            if key not in value:
                raise OutputError(f"{path}.{key} is required")
        if value.keys() - schema["properties"].keys():
            raise OutputError(
                f"{path} contains unexpected fields; allowed: "
                + ", ".join(schema["properties"])
            )
        for key, item in value.items():
            validate(item, schema["properties"][key], path + "." + key)
    elif kind == "array":
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise OutputError(f"{path} array length out of range")
        for i, item in enumerate(value):
            validate(item, schema["items"], f"{path}[{i}]")
    elif kind == "integer" and not schema.get("minimum", value) <= value <= schema.get(
        "maximum", value
    ):
        raise OutputError(f"{path} integer out of range")
    elif kind == "string" and not schema.get("minLength", 0) <= len(
        value
    ) <= schema.get("maxLength", len(value)):
        raise OutputError(
            f"{path} requires {schema.get('minLength',0)} to {schema.get('maxLength','unlimited')} characters; choose a concise value"
        )


def complete_reads(reads):
    result = {}
    for record in reads:
        if record["request"]["tool"] == "read_file":
            data = record["result"]
            if (
                data["offset"] == 0
                and len(data["content"]) == data["length"]
                and digest(data["content"]) == data["base_hash"]
            ):
                result[data["path"]] = data["content"]
    return result


def canonical_proposal(action, originals):
    """Serialize an explicitly authored replacement; never repair an invalid patch."""
    for op in action.get("operations", []):
        if op["type"] != "update_file" or "new_content" not in op:
            continue
        path = op["path"]
        source = originals.get(path)
        if source is None or digest(source) != op["base_hash"]:
            raise OutputError("Full replacement requires the exact file read and hash")
        target = op.pop("new_content")
        if target == source:
            raise ValueError(
                f"The submitted replacement for {path} is already present byte for byte. No difference to review."
            )
        lines = difflib.unified_diff(
            source.splitlines(True), target.splitlines(True), "a/" + path, "b/" + path
        )
        op["diff"] = "".join(
            line if line.endswith("\n") else line + "\n\\ No newline at end of file\n"
            for line in lines
        )
        if patch(source, path, op["diff"]) != target:
            raise OutputError(
                "The replacement cannot be represented exactly as a unified diff"
            )
    return action
