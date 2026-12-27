"""도구 등록부(약속 22-2): 정의는 그대로이고, 등급이 없는 도구는 들어오지 못하고, 승인 함수는 쓰기에만 간다."""
import json

import pytest

import tools
from agent.registry import READ, RISKS, Registry, Tool, for_turn


def tool(name="look", risk=READ, run=None) -> Tool:
    return Tool(name, "설명", {"type": "object", "properties": {}, "required": [], "additionalProperties": False}, risk, "보고 있어요", run)


def test_definitions_are_what_the_model_saw_before():
    """한 글자, 한 칸의 차례라도 바뀌면 요청이 달라지고 캐시도 깨진다."""
    assert json.dumps(for_turn().definitions(), ensure_ascii=False) == json.dumps(tools.TOOLS, ensure_ascii=False)


def test_extra_tools_come_last():
    from rag.desk import Desk
    from rag.policy import POLICIES
    desk = Desk(None, POLICIES["current"])
    assert json.dumps(for_turn(desk).definitions(), ensure_ascii=False) == json.dumps([*tools.TOOLS, *desk.tools], ensure_ascii=False)


def test_every_tool_has_a_risk_and_writes_are_marked():
    found = for_turn()
    risks = {d["name"]: found.risk(d["name"]) for d in found.definitions()}
    assert set(risks.values()) <= set(RISKS) and {n for n, r in risks.items() if r != READ} == tools.WRITES
    assert risks["request_refund"] == RISKS[-1] and found.risk("없는 도구") is None


@pytest.mark.parametrize("risk", ["", None, "안전"])
def test_unknown_risk_is_refused(risk):
    """등급을 빠뜨린 도구를 읽기로 여기지 않는다. 시작할 때 멈춘다."""
    with pytest.raises(ValueError):
        Registry([tool(risk=risk)])


def test_same_name_twice_is_refused():
    with pytest.raises(ValueError):
        Registry([tool(), tool()])


def test_only_writes_get_the_approval():
    got = {}
    items = Registry([tool(str(n), risk, lambda value, id, session, approve, n=n: got.setdefault(n, approve)) for n, risk in enumerate(RISKS)])
    ask = lambda pending: True
    for n in range(len(RISKS)):
        items.run(str(n), {}, "toolu_1", None, ask)
    assert got == {0: None, 1: ask, 2: ask}


def test_unknown_tool_fails_as_before(login):
    session = login()
    new, old = for_turn().run("delete_order", {"order_id": "1"}, "toolu_1", session), tools.run_tool("delete_order", {"order_id": "1"}, "toolu_1", session)
    assert (new.block, new.record) == (old.block, old.record) and new.record["error"]
