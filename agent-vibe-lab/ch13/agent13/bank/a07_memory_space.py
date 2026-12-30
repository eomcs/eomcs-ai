"""고객이 늘 원하는 것을 기억한다(예: 수거는 오전). 다음 상담에서 꺼내 쓴다."""


def space(session: dict) -> tuple[str, ...]:
    return ("고객", session.get("name") or "손님", "선호")


def remember(store, session: dict, name: str, value: str) -> None:
    store.put(space(session), name, {"value": value})


def recall(store, session: dict) -> dict[str, str]:
    return {item.key: item.value["value"] for item in store.search(space(session), limit=100)}
