"""5장 인수 테스트의 준비물. 임시 폴더의 데이터베이스와 로그인 세션. 고치지 않는다."""
from datetime import date

import pytest


@pytest.fixture
def db(tmp_path):
    """처음 상태의 하루마켓 데이터베이스. 학습자의 data/shop.db는 건드리지 않는다."""
    import shop
    path = tmp_path / "order-shop.db"
    shop.reset_db(path)
    return path


@pytest.fixture
def login(db):
    """login("C-1001") → 그 고객의 세션. login(None)은 로그인하지 않은 고객이다."""
    from tools import Session
    return lambda customer="C-1001", today=date(2026, 12, 9): Session(customer, today, db_path=db)


@pytest.fixture
def asks_tool(api):
    """다음 요청에 도구 호출로 답한다. asks_tool({"order_id": …}) 또는 asks_tool(입력, 입력…)"""
    def reply(*inputs: dict, name: str = "get_order", text: str = "", stop_reason: str = "tool_use") -> None:
        content = [{"type": "thinking", "thinking": "", "signature": "sig_fake"}]
        content += [{"type": "text", "text": text}] if text else []
        content += [{"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": value}
                    for n, value in enumerate(inputs, start=1)]
        api.say(content=content, stop_reason=stop_reason)
    return reply
