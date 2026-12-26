"""6장 인수 테스트의 준비물. 임시 폴더의 데이터베이스, 로그인 세션, 도구를 여럿 요청하는 답. 고치지 않는다."""
import json
import sqlite3
from contextlib import closing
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
def sql(db):
    """sql("UPDATE …") → 결과 줄. 우리 코드를 거치지 않고 데이터베이스를 바꾸거나 본다."""
    def run(text: str, *values) -> list[tuple]:
        with closing(sqlite3.connect(db)) as con, con:
            return con.execute(text, values).fetchall()
    return run


@pytest.fixture
def refunds(sql):
    """접수된 줄. 표가 아직 없으면 0건이다."""
    def read() -> list[tuple]:
        exists = sql("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'refunds'")
        return sql("SELECT refund_id, approval_id, order_id, customer_id, how, amount FROM refunds") if exists else []
    return read


@pytest.fixture
def login(db):
    """login("C-1001") → 그 고객의 세션. login(None)은 로그인하지 않은 고객이다."""
    from tools import Session
    return lambda customer="C-1001", today=date(2026, 12, 9): Session(customer, today, db_path=db)


@pytest.fixture
def run(login):
    """run("도구", {입력}) → (결과나 오류 글, 오류의 종류)"""
    import tools

    def call(name: str, tool_input: dict, session=None, approve=None):
        done = tools.run_tool(name, tool_input, "toolu_1", session or login(), approve)
        error = done.record["error"]
        assert bool(done.block.get("is_error")) is (error is not None)
        return (done.block["content"] if error else json.loads(done.block["content"])), error
    return call


class Person:
    """확인 화면 앞의 고객. 물은 것을 모으고, 정한 대로 답한다. before는 답하기 전에 일어나는 일이다."""

    def __init__(self, answer: bool = True, before=lambda pending: None) -> None:
        self.answer, self.before, self.asked = answer, before, []

    def __call__(self, pending) -> bool:
        self.asked.append(pending)
        self.before(pending)
        return self.answer


@pytest.fixture
def person():
    return Person


@pytest.fixture
def asks(api):
    """다음 요청에 도구 호출로 답한다. asks(("get_order", {…}), ("list_orders", {…}), text="…"). ID는 부를 때마다 새것이다."""
    count = iter(range(1, 1000))

    def reply(*calls: tuple[str, dict], text: str = "", stop_reason: str = "tool_use") -> None:
        content = [{"type": "thinking", "thinking": "", "signature": "sig_fake"}]
        content += [{"type": "text", "text": text}] if text else []
        content += [{"type": "tool_use", "id": f"toolu_{next(count)}", "name": n, "input": i} for n, i in calls]
        api.say(content=content, stop_reason=stop_reason)
    return reply


@pytest.fixture
def ask(login):
    """ask("질문", approve=…) → (내놓은 것들, Reply, 대화)"""
    import assistant
    from conversation import Conversation

    def call(question="질문이에요.", *, session=None, talk=None, **options):
        talk = talk if talk is not None else Conversation(assistant.SYSTEM)
        *items, reply = assistant.stream_reply(talk, question, session=session or login(), **options)
        assert isinstance(reply, assistant.Reply)
        return items, reply, talk
    return call
