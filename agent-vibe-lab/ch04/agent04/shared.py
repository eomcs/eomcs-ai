"""관찰 도구들이 함께 쓰는 것(에이전트 4장, 교재 제공). 약속에 있는 이름만 부른다. 내 코드의 다른 이름에는 기대지 않는다."""
import sys

import config


def line(change: dict) -> str:
    """바뀐 줄 하나를 사람이 읽는 글로."""
    row, old = change["after"] or change["before"], change["before"]
    if change["kind"] == "바뀜":
        values = [f"{k} {old[k]} → {v}" for k, v in row.items() if old.get(k) != v]
    else:
        values = [str(row[k]) for k in row if k in ("order_id", "how", "reason", "amount", "day", "slot", "to_option", "customer_id")]
    return f"{change['table']} {change['key']} {change['kind']}: " + ", ".join(values)


def system_of(name: str) -> str:
    """그 도우미의 시스템 프롬프트(약속 24-5, 25-2). 이어 가는 대화는 이것으로 시작한다."""
    if name == "agent-v2":
        from agent import kit as made
    elif name == "agent-v3":
        from agent import gates as made         # 4절에서 만든다
    else:
        sys.exit(f"agent-v2나 agent-v3을 적는다: {name}")
    return made.system(config.RAG_FIND)
