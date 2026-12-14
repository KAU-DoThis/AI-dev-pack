import os
import re
from pathlib import PureWindowsPath
from .common import require, string, uid
from .config import MAX_FILE_BYTES


def path_name(path):
    string(path, 240)
    for part in path.split("/"):
        require(
            re.fullmatch(r"[\w -][\w .-]*", part)
            and not part.endswith((".", " "))
            and not PureWindowsPath(part).is_reserved(),
            "Unsafe project path",
        )
    return path


def write_snapshot(root, project_id, files):
    folder = root / project_id / uid()
    require(
        folder.parent.resolve() == folder.parent
        and folder.resolve().is_relative_to(root),
        "Unsafe snapshot root",
    )
    folder.mkdir(parents=True)
    for name, content in files.items():
        target = folder / path_name(name)
        require(target.resolve().is_relative_to(folder), "Unsafe snapshot path")
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as handle:
            handle.write(content.encode())
            handle.flush()
            os.fsync(handle.fileno())
    return folder


def upload(store, db, p, data):
    name = path_name(data["path"])
    content = data["content"]
    require(
        isinstance(content, str)
        and len(content.encode()) <= MAX_FILE_BYTES
        and "\0" not in content,
        "Invalid UTF-8 text",
    )
    s = store.state(db, p)
    for existing in s["files"]:
        left, right = existing.casefold(), name.casefold()
        require(
            existing == name
            or (
                left != right
                and not left.startswith(right + "/")
                and not right.startswith(left + "/")
            ),
            "Path collision",
        )
    s["files"][name] = content
    s["version"] += 1
    store.publish(db, p, s)
    store.event(db, p, "upload", path=name)
