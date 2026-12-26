"""9장 인수 테스트: 공통 루프(약속 파일 9-5). wire를 받는 테스트는 두 제공사로 한 번씩 돈다."""
import ast
import json
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import assistant
import config
import portable
from portable import Said, Step, ToolCall, User, answer
from providers import make_provider

MINE, THEIRS = "20261203-1188", "20261204-0911"  # C-1001의 주문, C-2002의 주문


def ask(wire, session, question="언제 와요?", **options):
    return answer(make_provider(wire if isinstance(wire, str) else wire.name), question, session, rules=assistant.SYSTEM, **options)


# ── 제공사를 바꿔도 같은 것 ─────────────────────────────────────────
def test_round_trip(wire, login):
    wire.asks(("get_order", {"order_id": MINE}))
    wire.says("배송 준비 중입니다.")
    reply = ask(wire, login())
    assert (reply.status, reply.text, reply.limit, reply.failure or None) == ("ok", "배송 준비 중입니다.", None, None)
    [(call_id, content, failed)] = wire.results(wire.requests[1])
    assert (call_id, failed) == ("call_1", False) and json.loads(content)["status"] == "배송 준비 중"
    [record] = reply.tool_calls
    assert (record["name"], record["input"], record["error"], record["attempt"], record["round"]) == (
        "get_order", {"order_id": MINE}, None, 1, 1)
    assert record["result"]["order_id"] == MINE
    assert [r["tools"] for r in reply.rounds] == [["get_order"], []] and len(reply.steps) == 2


def test_someone_elses_order_stays_hidden(wire, login):
    """모델이 무엇이든 권한은 세션이 정한다."""
    wire.asks(("get_order", {"order_id": THEIRS}), ("calc_refund", {"order_id": THEIRS, "reason": "단순 변심"}))
    reply = ask(wire, login("C-1001"))
    assert [t["error"] for t in reply.tool_calls] == ["not_found", "not_found"]
    results = wire.results(wire.requests[1])
    assert [failed for *_, failed in results] == [True, True] and "배송" not in json.dumps(results, ensure_ascii=False)


def test_refund_is_never_written(wire, login, db):
    wire.asks(("request_refund", {"order_id": MINE, "reason": "단순 변심"}))
    reply = ask(wire, login(), "환불 접수해 주세요")
    assert reply.tool_calls[0]["error"] == "not_approved"
    with closing(sqlite3.connect(db)) as con:
        assert not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'refunds'").fetchall()


def test_results_keep_the_order_of_the_calls(wire, login):
    wire.asks(("get_order", {"order_id": THEIRS}), ("get_order", {"order_id": MINE}), ("없는도구", {}))
    reply = ask(wire, login())
    assert [(i, failed) for i, _, failed in wire.results(wire.requests[1])] == [("call_1", True), ("call_2", False), ("call_3", True)]
    assert [t["error"] for t in reply.tool_calls] == ["not_found", None, "unknown_tool"]


def test_loop_ends(wire, login):
    """도구를 부르는 호출이 상한만큼, 마무리가 한 번. 마무리에서 또 요청하면 실행하지 않는다."""
    for _ in range(config.MAX_TOOL_ROUNDS + 3):
        wire.asks(("get_order", {"order_id": MINE}))
    reply = ask(wire, login())
    assert [wire.can_call(r) for r in wire.requests] == [True] * config.MAX_TOOL_ROUNDS + [False]
    assert len(reply.tool_calls) == config.MAX_TOOL_ROUNDS and (reply.status, reply.limit) == ("error", "rounds")
    assert reply.text.strip()


def test_wrap_up_answer(wire, login):
    for _ in range(config.MAX_TOOL_ROUNDS):
        wire.asks(("get_order", {"order_id": MINE}))
    wire.says("확인한 것만 말씀드려요.")
    reply = ask(wire, login())
    assert (reply.status, reply.text, reply.limit) == ("ok", "확인한 것만 말씀드려요.", "rounds")
    messages = wire.requests[-1].get("messages") or wire.requests[-1]["input"]
    assert messages[-1]["role"] in ("system", "developer"), "도구를 다 썼다는 알림이 없다"


def test_failed_call_becomes_a_notice(wire, login):
    wire.asks(("get_order", {"order_id": MINE}))
    wire.fails()
    reply = ask(wire, login())
    assert (reply.status, reply.failed_calls, len(reply.steps), len(reply.tool_calls)) == ("error", 1, 1, 1)
    assert reply.text == assistant.NOTICES["ours"] and reply.failure.startswith("ours")


def test_history_comes_first(wire, login):
    ask(wire, login(), "그건요?", history=[User("반품은 며칠이에요?"), Said("7일입니다.")])
    text = json.dumps(wire.requests[0], ensure_ascii=False)
    assert text.index("반품은 며칠이에요?") < text.index("7일입니다.") < text.index("그건요?")


# ── OpenAI에서만 생기는 일 ──────────────────────────────────────────
@pytest.mark.parametrize("arguments", ['{"order_id": "2026', '"20261203-1188"', "[]", "null", ""])
def test_arguments_that_are_not_an_object(openai_api, login, arguments):
    openai_api.say(openai_api.call("get_order", arguments))
    openai_api.say("주문번호를 다시 알려 주시겠어요?")
    reply = ask("openai", login())
    assert reply.status == "ok" and len(openai_api.requests) == 2
    [record] = reply.tool_calls
    assert (record["name"], record["input"], record["error"]) == ("get_order", arguments, "invalid_json")
    assert "error" in json.loads(openai_api.requests[1]["input"][-1]["output"])


def test_cut_off_request_is_not_run(openai_api, login):
    openai_api.say(openai_api.call("get_order", {"order_id": MINE}), status="incomplete", reason="max_output_tokens")
    reply = ask("openai", login())
    assert (reply.status, reply.tool_calls, len(openai_api.requests)) == ("truncated", (), 1)


@pytest.mark.parametrize("said, options, status", [
    ("배송 준", {"status": "incomplete", "reason": "max_output_tokens"}, "truncated"),
    ("", {"status": "incomplete", "reason": "content_filter"}, "refused"), ("", {}, "empty"), ("글", {"status": "failed"}, "error")])
def test_unusable_answer_is_not_ok(openai_api, login, said, options, status):
    openai_api.say(said, **options)
    reply = ask("openai", login())
    assert reply.status == status and reply.text.startswith(said) and assistant.NOTICES["unusable"] in reply.text


def test_slow_local_model_is_a_timeout(openai_api, login, monkeypatch):
    monkeypatch.setattr(config, "LOCAL_TIMEOUT_SECONDS", 0.3)
    openai_api.say("늦은 답", wait=1.0)
    reply = ask("local", login())
    assert (reply.status, reply.failed_calls, reply.steps) == ("timeout", 1, ())
    assert reply.text == assistant.NOTICES["temporary"]


# ── 약속만 지키면 무엇이든 끼운다 ─────────────────────────────────────
class Homemade:
    name, model = "homemade", "우리집"

    def __init__(self, *replies) -> None:
        self.replies, self.seen = list(replies), []

    def settings(self) -> dict:
        return {"provider": self.name}

    def step(self, rules, items, *, tools=True) -> Step:
        self.seen.append((rules, list(items), tools))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_any_provider_fits(login):
    mine = Homemade(Step(provider="homemade", model="우리집", text="", status="tool_use",
                         tool_calls=(ToolCall("c1", "get_order", json.dumps({"order_id": MINE})),)),
                    Step(provider="homemade", model="우리집", text="네."))
    reply = answer(mine, "언제 와요?", login(), rules="규칙")
    assert (reply.text, reply.status) == ("네.", "ok") and [s.cost_usd for s in reply.steps] == [None, None]
    assert mine.seen[1][1][-1].results[0].call_id == "c1" and mine.seen[0][0] == "규칙"


def test_bug_is_not_hidden(login):
    with pytest.raises(KeyError):
        answer(Homemade(KeyError("내 버그")), "언제 와요?", login(), rules="규칙")


def test_loop_does_not_know_any_sdk():
    tree = ast.parse(Path(portable.__file__).read_text(encoding="utf-8"))
    names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not {n.split(".")[0] for n in names} & {"anthropic", "openai", "providers", "httpx2"}
