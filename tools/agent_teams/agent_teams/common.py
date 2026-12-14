import hashlib
import json
import uuid


def uid():
    return uuid.uuid4().hex


def require(condition, message):
    if not condition:
        raise ValueError(message)


def string(value, limit=8192):
    require(
        isinstance(value, str) and value.strip() and len(value.encode()) <= limit,
        "Invalid text or size",
    )
    return value


def digest(value):
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def encoded(value):
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
