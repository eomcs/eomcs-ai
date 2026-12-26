"""8장 인수 테스트의 준비물. 캐시가 든 사용량, 주문 데이터베이스, 로그인 세션. 고치지 않는다."""
from datetime import date

import pytest


@pytest.fixture
def used():
    """used(새 입력, 쓴 것, 읽은 것, 출력) → API가 주는 모양의 사용량. input_tokens에는 캐시의 토큰이 없다."""
    return lambda fresh=0, write=0, read=0, output=0: {
        "input_tokens": fresh, "cache_creation_input_tokens": write, "cache_read_input_tokens": read, "output_tokens": output}


@pytest.fixture
def db(tmp_path):
    import shop
    path = tmp_path / "order-shop.db"
    shop.reset_db(path)
    return path


@pytest.fixture
def login(db):
    from tools import Session
    return lambda customer="C-1001", today=date(2026, 12, 9): Session(customer, today, db_path=db)


@pytest.fixture
def asks(api):
    """다음 요청에 도구 호출로 답한다. asks("get_order", {…}, usage=…)"""
    def reply(name: str, value: dict, usage: dict | None = None) -> None:
        api.say(content=[{"type": "tool_use", "id": "toolu_1", "name": name, "input": value}],
                stop_reason="tool_use", usage=usage)
    return reply


@pytest.fixture
def marks():
    """요청에서 cache_control이 붙은 자리의 이름. 맨 위는 "요청", 블록은 "system"이나 "messages", 도구는 "tools"."""
    def count(value) -> int:
        if isinstance(value, dict):
            return ("cache_control" in value) + sum(count(v) for v in value.values())
        return sum(map(count, value)) if isinstance(value, list) else 0

    def find(request: dict) -> list[str]:
        places = ["요청"] * ("cache_control" in request)
        return places + [name for name in ("tools", "system", "messages") for _ in range(count(request.get(name)))]
    return find
