"""Read-only diagnostics for the local, disposable two-engine memory lab."""
import asyncio


def memory_options(ai, directory):
    # Both engines need the same SQLite file, even though each owns its own pool.
    return dict(
        general_memory_enabled=True, memory_db_type="sqlite",
        memory_db_path=str(directory / "memory.sqlite3"), memory_db_auto_create=True,
        memory_embedding_provider="qwen", memory_embedding_model=str(ai / "models/qwen3"),
        general_memory_write_policy="classic", general_memory_search_policy="dynamic",
        general_memory_context_max_chars=8000, general_memory_small_records=15,
        mindmap_enabled=True, mindmap_model_path=str(ai / "models/mindmap/selected.pt"),
        chat_idle_seconds=30,
    )


def _stored(general, user):
    from app.modules.memory.engines.mindmap.repository import visible

    snapshot = general.repository.load(user)
    rows = sorted(snapshot.records.values(), key=lambda r: r.updated_at, reverse=True)
    with general.repository.engine.connect() as db:
        # Respect the server's owner and deletion-epoch filters, including for forgotten events.
        events = [row.content for row in db.execute(visible(user))]
    return {
        "records": [{"kind": r.kind, "key": r.key, "status": r.status, "content": r.content}
                    for r in rows],
        "events": events,
    }


async def inspect_memory(runtime, user):
    agent = await runtime.agents.get_agent(user)
    status = {"archiving": bool(agent and agent.archiving),
              "pending": bool(agent and agent.unarchived),
              "mindmap": runtime.mindmap_status["state"]}
    try:
        return {**status, **await asyncio.to_thread(_stored, runtime.general_memory, user)}
    except Exception as exc:
        # A failed read must not look like an empty database or interrupt chat polling.
        return {**status, "error": type(exc).__name__}
