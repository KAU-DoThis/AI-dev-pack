"""Line-preserving work on a separate output file. Progress follows approved snapshots."""

import re

from .common import digest, require
from .workspace import path_name

CHUNK_BYTES = 6500
DEFAULT_LINES = 32
LINEBREAK = re.compile(r"[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]")
PRIVATE_GLYPH = r"[\ue000-\uf8ff\U000f0000-\U000ffffd\U00100000-\U0010fffd]"
BYTE_SPELLING = r"(?:<0x[0-9A-Fa-f]{2}>)+"
TOKEN = re.compile(
    rf"{PRIVATE_GLYPH}|{BYTE_SPELLING}|"
    r"\[[^\]\r\n]*\]|\{\d+(?:,[^}]*)?\}|:[A-Za-z][\w-]*:|\\(?:u[0-9a-fA-F]{4}|.)|\\$|https?://[^\s\[\]]+|[\w.+-]+@[\w.-]+\.\w+"
)
PROPERTY = re.compile(r"^(\s*(?:\\.|[^\s:=\\])+[ \t\f]*(?:[=:][ \t\f]*)?)(.*)$")
ASSIGNMENT = re.compile(r"^[ \t\f]*((?:\\.|[^\s:=\\])+)[ \t\f]*[=:][ \t\f]*")
ICON = r":[A-Za-z][\w-]*:"
VISUAL_OR_TOKEN = re.compile(
    rf"(?:(?P<icon>{ICON})[ \t]*)?(?P<tag>\[[\w.-]+\])(?P<label>[^\[\]\r\n]+)\[\]|{TOKEN.pattern}"
)


def format_signature(value):
    if not re.search(ICON, value):
        return TOKEN.findall(value)
    # Korean can put the menu before the map. Keep each icon with its highlighted
    # label. Other tokens (placeholders, escapes, etc.) remain ordered boundaries.
    signature, labels = [], []
    for match in VISUAL_OR_TOKEN.finditer(value):
        label = match["label"]
        if label and label.strip() and not TOKEN.search(label):
            labels.append((match["icon"] or "", match["tag"]))
        else:
            if labels:
                signature.append(sorted(labels))
                labels = []
            signature.extend(TOKEN.findall(match.group()))
    if labels:
        signature.append(sorted(labels))
    return signature


def source_glyphs(text, source):
    """Recover an exact source glyph from a model's literal UTF-8 byte spelling."""

    def recover(match):
        octets = bytes.fromhex(
            "".join(re.findall(r"0x([0-9A-Fa-f]{2})", match.group()))
        )
        try:
            decoded = octets.decode()
        except UnicodeDecodeError:
            return match.group()
        return (
            decoded
            if decoded in source and re.fullmatch(PRIVATE_GLYPH + "+", decoded)
            else match.group()
        )

    return re.sub(BYTE_SPELLING, recover, text)


def property_value(value, original, header):
    if not isinstance(value, str):
        return value
    if "<0x" in value:
        value = source_glyphs(value, original)
    # The server writes the key. A model may have returned the whole assignment.
    assigned = ASSIGNMENT.match(header.lstrip("\ufeff"))
    echoed = ASSIGNMENT.match(value)
    if assigned and echoed and assigned[1] == echoed[1]:
        original_assignment = ASSIGNMENT.match(original)
        if not original_assignment or original_assignment[1] != assigned[1]:
            return value[echoed.end() :]
    return value


def configure(state, options):
    require(isinstance(options, dict), "Invalid file work settings")
    source = path_name(options.get("source"))
    target = path_name(options.get("target"))
    size = options.get("lines", DEFAULT_LINES)
    require(type(size) is int and 1 <= size <= 64, "Choose 1 to 64 lines per turn")
    files = state["files"]
    require(source in files and files[source], "Choose a nonempty source file")
    dest = target.casefold()
    for name in files:
        other = name.casefold()
        require(
            dest != other
            and not dest.startswith(other + "/")
            and not other.startswith(dest + "/"),
            "Output requires a new, separate path",
        )
    body = files[source]
    lines = body.splitlines(keepends=True)
    require(
        all(len(line.encode()) <= CHUNK_BYTES for line in lines),
        "One source line exceeds the 6500 byte segment limit",
    )
    require(
        not re.search(r"\r(?!\n)|[\v\f\x1c-\x1e\x85\u2028\u2029]", body),
        "Use LF or CRLF line endings for segmented work",
    )
    return dict(
        source=source,
        target=target,
        lines=size,
        done=0,
        total=len(lines),
        source_hash=digest(body),
        target_hash=None,
    )


def continues(line):
    body = line.rstrip("\r\n")
    return (len(body) - len(body.rstrip("\\"))) % 2 == 1


def window(work, files):
    lines = files[work["source"]].splitlines(keepends=True)
    repair = work.get("repair_line")
    start = repair - 1 if repair else work["done"]
    count = 1 if repair else work.get("active_lines", work["lines"])
    selected, size = [], 0
    for line in lines[start : start + count]:
        size += len(line.encode())
        if size > CHUNK_BYTES and selected:
            break
        selected.append(line)
    # A trailing slash on a Java-properties comment does not continue that comment.
    first = start
    while first and continues(lines[first - 1]):
        first -= 1
    continued = False
    for previous in lines[first:start]:
        continued = continued or not previous.lstrip("\ufeff \t").startswith(("#", "!"))
    return {
        **work,
        "start": start,
        "end": start + len(selected),
        "source_lines": selected,
        "old_lines": (
            files[work["target"]].splitlines(keepends=True)[start : start + 1]
            if repair
            else []
        ),
        "continued": continued,
    }


def layout(part):
    """Keep the file syntax on the server. A field is a full value, identified by physical line."""
    segments, slots = [], {}
    properties = part["source"].lower().endswith(".properties")
    continued = part["continued"]
    for row, line in enumerate(part["source_lines"], start=part["start"] + 1):
        body = line.rstrip("\r\n")
        ending = line[len(body) :]
        prefix = ""
        if row == 1 and body.startswith("\ufeff"):
            prefix, body = "\ufeff", body[1:]
        if properties:
            if not continued and (
                not body.strip() or body.lstrip().startswith(("#", "!"))
            ):
                segments.append((None, line))
                continued = False
                continue
            if not continued:
                match = PROPERTY.match(body)
                if match:
                    key, body = match.groups()
                    prefix += key
            continued = continues(line)
        value = body.strip()
        if not value or properties and not TOKEN.sub("", value).strip():
            segments.append((None, line))
            continue
        left = len(body) - len(body.lstrip())
        field = str(row)
        segments.extend(
            [
                (None, prefix + body[:left]),
                (field, value),
                (None, body[left + len(value) :] + ending),
            ]
        )
        slots[field] = value
    return segments, slots


class InvalidFields(ValueError):
    """Valid rows can be reused in a later draft of this slot, before submission."""

    def __init__(self, good, invalid):
        super().__init__(
            "Regenerate the text for lines "
            + ", ".join(invalid)
            + ". Preserve formatting tokens, nonempty text and physical line boundaries."
        )
        self.good = good


def repair_layout(slots, properties, *, revise_sentence=False):
    """Build phrase slots around fixed markup. Dense sentences can move prose into any gap."""
    result, editable, sentences, optional = {}, {}, {}, set()
    for row, original in slots.items():
        parts = []
        offset = 0
        matches = list(TOKEN.finditer(original)) if properties else []
        sentence = revise_sentence and len(matches) >= 4
        if sentence:
            sentences[row] = {
                "source": original,
                "tokens_in_order": [m.group() for m in matches],
            }
        for index in range(len(matches) + 1):
            match = matches[index] if index < len(matches) else None
            fragment = original[offset : match.start() if match else len(original)]
            field = f"{row}_{index+1}"
            if sentence:
                editable[field] = fragment
                optional.add(field)
                parts.append((field, fragment))
            elif any(c.isalnum() for c in fragment):
                text = fragment.strip()
                left = len(fragment) - len(fragment.lstrip())
                parts.extend(
                    [
                        (None, fragment[:left]),
                        (field, text),
                        (None, fragment[left + len(text) :]),
                    ]
                )
                editable[field] = text
            else:
                parts.append((None, fragment))
            if match:
                parts.append((None, match.group()))
                offset = match.end()
        result[row] = parts
    return result, editable, sentences, optional


def draft(part, values, version):
    segments, slots = layout(part)
    require(
        values.keys() == slots.keys(),
        "Every assigned field must be supplied exactly once",
    )
    properties = part["source"].lower().endswith(".properties")
    if properties:
        values = {
            key: property_value(values[key], slots[key], segments[index - 1][1])
            for index, (key, _) in enumerate(segments)
            if key
        }
    good = {
        key: value
        for key, value in values.items()
        if isinstance(value, str)
        and value.strip()
        and not LINEBREAK.search(value)
        and "\0" not in value
        and (
            not properties
            or (
                TOKEN.sub("", value).strip()
                and format_signature(value) == format_signature(slots[key])
            )
        )
    }
    if len(good) != len(values):
        raise InvalidFields(good, [key for key in slots if key not in good])
    addition = "".join(values[k].strip() if k else text for k, text in segments)
    path, start, end = part["target"], part["start"], part["end"]
    old_lines = part["old_lines"]
    if part["target_hash"] is None:
        op = dict(type="create_file", path=path, content=addition)
    else:

        def diff_lines(sign, lines):
            return "".join(
                (
                    sign + line
                    if line.endswith("\n")
                    else sign + line + "\n\\ No newline at end of file\n"
                )
                for line in lines
            )

        body = diff_lines("-", old_lines) + diff_lines(
            "+", addition.splitlines(keepends=True)
        )
        diff = (
            f"--- a/{path}\n+++ b/{path}\n@@ -{start+bool(old_lines)},{len(old_lines)} +{start+1},{end-start} @@\n"
            + body
        )
        op = dict(
            type="update_file", path=path, base_hash=part["target_hash"], diff=diff
        )
    return dict(
        schema_version=1,
        base_state_version=version,
        title=f"{path} · {start+1}–{end}줄",
        description=(
            f"{start+1}줄의 서식을 원본과 대조해 수정합니다."
            if old_lines
            else f'{part["source"]} {start+1}–{end}줄을 결과 파일에 추가합니다.'
        ),
        operations=[op],
    )


def proposed_values(work, state, proposal):
    from .executor.operations import candidate

    part = window(work, state["files"])
    proposed = candidate(state, proposal["payload"], proposal["ref"])
    rows = proposed["files"][work["target"]].splitlines(keepends=True)[
        part["start"] : part["end"]
    ]
    return layout({**part, "source_lines": rows})[1]


def amend(work, state, proposal, answers, rationale):
    """Turn the author's exact replacements into a new draft. Publication still needs a vote."""
    values = proposed_values(work, state, proposal)
    edits = {}
    for answer in answers:
        if answer.get("disposition") != "amend":
            continue
        row, before, after = str(answer["line"]), answer["before"], answer["after"]
        require(
            row in values
            and before
            and before != after
            and values[row].count(before) == 1,
            "For amend, copy an exact unique substring from proposed_values on its line, including markup, and supply different replacement text.",
        )
        offset = values[row].index(before)
        bounds = (offset, offset + len(before))
        replacements = edits.setdefault(row, {})
        require(
            bounds not in replacements or replacements[bounds] == after,
            "Choose one compromise for conflicting replacements",
        )
        replacements[bounds] = after
    for row, replacements in edits.items():
        text = values[row]
        end = len(text)
        for (left, right), after in sorted(replacements.items(), reverse=True):
            require(
                right <= end, "Combine overlapping replacements into one exact edit"
            )
            text = text[:left] + after + text[right:]
            end = left
        values[row] = text
    try:
        payload = draft(window(work, state["files"]), values, state["version"])
    except InvalidFields as error:
        raise ValueError(
            "The proposed amendment must retain the original placeholders and markup"
        ) from error
    require(
        payload["operations"] != proposal["payload"]["operations"],
        "The proposed amendment produces the same file",
    )
    return {**payload, "rationale": rationale}


def signature(part):
    properties = part["source"].lower().endswith(".properties")
    pieces, _ = layout(part)
    return [
        (key, (format_signature(text) if properties else None) if key else text)
        for key, text in pieces
    ]


def schedule_repairs(work, files):
    """Find a previously applied row that fails today's structural checks. Re-vote every fix."""
    work.pop("repair_line", None)
    original = files[work["source"]].splitlines(keepends=True)
    output = files.get(work["target"], "").splitlines(keepends=True)
    require(len(output) == work["done"], "Output and approved cursor disagree")
    continued = False
    for i, actual in enumerate(output):
        source = original[i]
        part = dict(source=work["source"], start=i, continued=continued)
        if signature({**part, "source_lines": [source]}) != signature(
            {**part, "source_lines": [actual]}
        ):
            work["repair_line"] = i + 1
            break
        continued = continues(source) and (
            continued or not source.lstrip("\ufeff \t").startswith(("#", "!"))
        )


def verify(work, current, candidate, operations):
    """Recheck the precise append and structural invariants at review and publication."""
    part = window(work, current["files"])
    path = work["target"]
    old = current["files"].get(path)
    require(
        digest(current["files"][work["source"]]) == work["source_hash"]
        and (None if old is None else digest(old)) == work["target_hash"],
        "File checkpoint changed",
    )
    require(
        len(operations) == 1
        and operations[0].get("path") == path
        and operations[0]["type"] == ("create_file" if old is None else "update_file"),
        "Only the active output range may change",
    )
    old = old or ""
    new = candidate["files"][path]
    if part["old_lines"]:
        a, b = old.splitlines(keepends=True), new.splitlines(keepends=True)
        first, last = part["start"], part["end"]
        require(
            a[:first] == b[:first]
            and a[last:] == b[last:]
            and len(a) == len(b)
            and old != new,
            "Only the flagged row may be corrected",
        )
        rows = b[first:last]
    else:
        require(new.startswith(old), "Previously approved output changed")
        rows = new[len(old) :].splitlines(keepends=True)
    require(
        len(rows) == len(part["source_lines"]) and rows,
        "Output must cover exactly the assigned lines",
    )
    require(
        signature(part) == signature({**part, "source_lines": rows}),
        "Output lost file syntax, formatting or line endings",
    )
    return part["end"]
