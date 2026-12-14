from .. import catalog_store
from ..common import require, string, uid
from ..config import DEFAULT_MODEL


def save(db, data, key=None):
    if key:
        catalog_store.get(db, "agents", key)
    item = dict(id=key or uid(), name=string(data["name"], 200))
    traits = data.get("traits", [])
    require(isinstance(traits, list) and len(traits) <= 32, "특성은 최대 32개입니다")
    connection = data.get("connection_id") or None
    if connection:
        catalog_store.get(db, "connections", connection)
    item.update(
        persona=string(data["persona"]),
        traits=list(dict.fromkeys(string(v, 150) for v in traits)),
        connection_id=connection,
        model=string(data.get("model", DEFAULT_MODEL), 200),
    )
    return catalog_store.put(db, "agents", item)


def memberships(db, selected, previous=()):
    require(
        isinstance(selected, list) and len(selected) <= 32, "참여자는 최대 32명입니다"
    )
    seen = set()
    ids = {m["profile_id"]: m["id"] for m in previous}
    result = []
    for item in selected:
        key = item["profile_id"]
        catalog_store.get(db, "agents", key)
        require(
            key not in seen and type(item["propose"]) is bool,
            "참여자 또는 제안권을 확인하세요",
        )
        seen.add(key)
        result.append(
            dict(id=ids.get(key) or uid(), profile_id=key, propose=item["propose"])
        )
    return result


def resolve(db, project):
    result = []
    for link in project["memberships"]:
        profile = catalog_store.get(db, "agents", link["profile_id"])
        conn = (
            catalog_store.get(db, "connections", profile["connection_id"])
            if profile["connection_id"]
            else None
        )
        reason = (
            "연결을 선택하세요"
            if not conn
            else {
                "unchecked": "서버 연결을 확인하세요",
                "offline": "서버에 연결할 수 없습니다",
            }.get(conn["status"], "")
        )
        if conn and not reason and profile["model"] not in conn["models"]:
            reason = f'{profile["model"]} 미설치 · ollama pull {profile["model"]}'
        result.append(
            dict(
                **{**profile, **link},
                connection=(
                    {k: conn[k] for k in ("name", "url", "provider")} if conn else None
                ),
                reason=reason,
            )
        )
    return result
