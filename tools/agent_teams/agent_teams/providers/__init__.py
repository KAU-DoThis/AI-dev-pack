"""Provider modules implement tags(connection) and chat(connection, model, messages, structured=False)."""

from . import ollama

ADAPTERS = {"ollama": ollama}


def adapter(connection):
    try:
        return ADAPTERS[connection["provider"]]
    except KeyError as exc:
        raise ValueError("Unknown model provider") from exc
