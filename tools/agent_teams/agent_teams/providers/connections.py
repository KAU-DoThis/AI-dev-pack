from urllib.parse import urlsplit
from . import adapter
from .. import catalog_store
from ..config import DEFAULT_MODEL, DEFAULT_URL
from ..common import require, string, uid


def save(db, data, key=None):
    previous = catalog_store.get(db, "connections", key) if key else {}
    item = dict(id=key or uid(), name=string(data["name"], 200))
    url = string(data.get("url", DEFAULT_URL), 2048).strip().rstrip("/")
    addr = urlsplit(url)
    require(
        addr.scheme in ("http", "https")
        and addr.hostname
        and not (addr.username or addr.password or addr.query or addr.fragment),
        "HTTP 서버 주소를 입력하세요",
    )
    item.update(provider="ollama", url=url, models=[], status="unchecked", tests={})
    if url == previous.get("url"):
        item.update({k: previous[k] for k in ("models", "status", "tests")})
    return catalog_store.put(db, "connections", item)


def probe(store, key, operation, data):

    with store.tx() as db:
        conn = catalog_store.get(db, "connections", key)
    try:
        models = adapter(conn).tags(conn)
        status = "online"
    except (ValueError, OSError, KeyError, TypeError):
        models, status = [], "offline"
    model = data.get("model", DEFAULT_MODEL)
    test = None
    if operation == "test" and status == "online" and model in models:
        try:
            reply, _ = adapter(conn).chat(
                conn, model, [dict(role="user", content="한국어로 짧게 인사하세요.")]
            )
            test = dict(ok=True, message=reply[:1000])
        except (ValueError, OSError, KeyError, TypeError) as exc:
            test = dict(ok=False, message=str(exc)[:300])
    with store.tx() as db:
        current = catalog_store.get(db, "connections", key)
        require(
            current["url"] == conn["url"], "연결 주소가 변경되었습니다. 다시 확인하세요"
        )
        current.update(status=status, models=models)
        if test:
            current["tests"][model] = test
        return catalog_store.put(db, "connections", current)
