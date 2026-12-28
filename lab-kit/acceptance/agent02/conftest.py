"""에이전트 2장 인수 테스트의 준비물. 작은 시나리오와 손으로 쓴 기록을 만든다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다.
"""
import json
import sqlite3
from contextlib import closing

import pytest

KNIT, PAD = "20261128-3305", "20261203-1188"
FIT = {"order_id": PAD, "how": "주문 취소", "reason": "단순 변심", "amount": 89000}


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"RUNS_DIR": "runs", "FAKE_RUNS_DIR": "fake-runs", "PATHS_DIR": "paths", "TASK_RUNS_DIR": "task-runs", "FAKE_TASK_RUNS_DIR": "task-fake",
                         "INDEX_DIR": "index", "EMBED_LOG_PATH": "embed-calls.jsonl", "EVAL_LOG_PATH": "eval-calls.jsonl"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    for name, value in {"TASK_REPEATS": 3, "TASK_RETRIES": 1, "TASK_MAX_CALLS": 16, "TASK_BUDGET_KRW": 40.0, "TASK_SECONDS": 300.0}.items():
        monkeypatch.setattr(config, name, value)
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 1000)
    return tmp_path


@pytest.fixture
def scene():
    """scene("t01", changes=[…], say=[…]) → 시나리오. 적지 않은 칸은 패딩을 취소하는 작업이다."""
    from agent.scenario import Scenario

    def make(id="t01", *, opening="지난주에 산 패딩 환불 접수해 주세요.", script=(), facts=None, user="C-1001", role="고객", approve=True, needs=(), holdout=False, title="작은 시나리오", **expect):
        expect.setdefault("changes", [{"table": "refunds", "values": FIT}] if approve else [])
        return Scenario.model_validate({
            "id": id, "kind": "여러 단계", "title": title, "start": {"user": user, "role": role}, "holdout": holdout, "needs": list(needs), "expect": expect,
            "customer": {"goal": "패딩을 취소한다", "facts": facts or {}, "opening": opening, "script": list(script)},
            "approval": {"answer": "승인", "only": FIT} if approve else {"answer": "거절"}})
    return make


def change(table="refunds", kind="생김", key="RF-1", **after):
    after = after or FIT
    return {"table": table, "kind": kind, "key": key, "before": None, "after": dict(after)}


@pytest.fixture(name="change")
def _change():
    return change


def turn(shown="처리했습니다.", *, changed=(), tools=(), status="ok"):
    return {"said": "부탁해요.", "shown": shown, "status": status, "stop": "answered", "limit": None, "task_id": None, "changed": list(changed), "calls": 1, "cost_usd": 0.001, "seconds": 1.0,
            "tool_calls": [{"name": n, "input": {}, "error": e, "result": None if e else {}, "attempt": 1, "round": 1} for n, e in tools]}


@pytest.fixture(name="turn")
def _turn():
    return turn


@pytest.fixture
def record(scene):
    """record(시나리오, turns, changes, …) → 기록의 시도 한 줄. ok=True면 제대로 한 것이다."""
    def make(s, *, turns=None, changes=None, approved=True, round=1, **over):
        turns = [turn(changed=["refunds"], tools=[("request_refund", None)])] if turns is None else turns
        changes = [change()] if changes is None else changes
        asked = [{"id": "apv-1", **FIT, "approved": approved, "turn": 1}] if approved is not None else []
        return {"type": "attempt", "case": s.id, "round": round, "try": 1, "scenario_hash": s.fingerprint(), "end": "done", "void": None, "turns": turns, "approvals": asked, "changes": changes,
                "calls": 4, "cost_usd": 0.004, "cost_krw": 5.6, "cost_complete": True, "seconds": 4.0, "customer_cost_usd": 0.0} | over
    return make


@pytest.fixture
def meta():
    return {"type": "meta", "run_id": "r1", "target": "agent-v1", "settings": {}, "tools": ["calc_refund", "get_order", "list_orders", "request_refund"], "roles": ["고객"], "scenarios": "tasks-v1",
            "customer": {"kind": "script"}, "repeats": 3, "retries": 1, "limits": {"calls": 16, "cost_krw": 40.0, "seconds": 300.0}}


@pytest.fixture
def shop_db(tmp_path):
    """시작 상태의 데이터베이스와, 거기에 SQL을 실행하는 함수."""
    from agent import scenario
    path = tmp_path / "state.db"
    scenario.fresh_db(path)

    def write(*statements):
        with closing(sqlite3.connect(path)) as con, con:
            for s in statements:
                con.execute(s)
    return path, write


@pytest.fixture
def v6(api):
    """v6. 진짜 SDK가 가짜 서버로 요청한다. 색인이 없어도 된다."""
    from targets import make_target
    return make_target("assistant")


@pytest.fixture
def model(api):
    """model("글", ("도구", {입력}), …): 가짜 서버가 차례로 할 답."""
    def say(*steps):
        for n, step in enumerate(steps):
            if isinstance(step, str):
                api.say(content=[{"type": "text", "text": step}])
            else:
                api.say(content=[{"type": "tool_use", "id": f"toolu_{n}", "name": step[0], "input": step[1]}], stop_reason="tool_use")
    return say


@pytest.fixture
def lines():
    return lambda path: [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
