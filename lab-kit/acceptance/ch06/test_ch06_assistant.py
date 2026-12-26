"""6장 인수 테스트: 도구를 되풀이해 쓰는 도우미 v4(약속 파일 6-4).

교재의 가짜 서버가 도구를 요청하게 하고, 무엇을 보냈는지와 고객이 무엇을 보는지를 본다.
"""
import json
from datetime import date

import pytest

import assistant
import config
import shop
from conversation import Conversation

MINE, MUG = "20261203-1188", "20261125-0317"
WEEK = ("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"})
CALC = ("calc_refund", {"order_id": MINE, "reason": "단순 변심"})
REFUND = ("request_refund", {"order_id": MINE, "reason": "단순 변심"})
RETRIES = config.MAX_RETRIES + 1


def look(order_id: str = MINE) -> tuple[str, dict]:
    return "get_order", {"order_id": order_id}


def errors(reply) -> list:
    return [t["error"] for t in reply.tool_calls]


def words(items) -> str:
    return "".join(i for i in items if isinstance(i, str))


# ── 루프 ──────────────────────────────────────────────────────
def test_find_then_calculate_then_answer(api, ask, asks):
    asks(WEEK)
    asks(CALC)
    api.stream("89,000원을 ", "돌려받습니다.")
    items, reply, talk = ask("지난주에 산 패딩 환불하면 얼마 받아요?")
    assert (reply.text, reply.source, reply.limit, reply.warning) == ("89,000원을 돌려받습니다.", "model", None, None)
    assert len(api.requests) == 3 and all(r["tool_choice"] == {"type": "auto"} and len(r["tools"]) == 4 for r in api.requests)
    last = api.requests[2]["messages"]  # 앞의 왕복을 모두, 보낸 차례대로 다시 보낸다
    assert last[:len(api.requests[1]["messages"])] == api.requests[1]["messages"]
    found, quoted = (json.loads(m["content"][0]["content"]) for m in last if isinstance(m["content"], list) and m["role"] == "user")
    assert found["orders"][0]["order_id"] == MINE and quoted["amount"] == 89000
    assert talk.messages[:-1] == last and talk.turns == 1


def test_parallel_results_go_in_one_message(api, ask, asks):
    """요청의 차례대로, 하나의 user 메시지에. 나누거나 하나라도 빠지면 API가 400으로 거절한다."""
    asks(look(MUG), look("20261204-0911"), look(MINE))
    _, reply, _ = ask()
    *_, asked, answered = api.requests[1]["messages"]
    ids = [b["id"] for b in asked["content"] if b["type"] == "tool_use"]
    assert answered["role"] == "user" and [b["tool_use_id"] for b in answered["content"]] == ids and len(ids) == 3
    assert [bool(b.get("is_error")) for b in answered["content"]] == [False, True, False]
    assert errors(reply) == [None, "not_found", None]


def test_progress_is_shown_but_is_not_the_answer(api, ask, asks, login, monkeypatch):
    """도구를 실행하기 전에 내놓는다. 답도, 대화도, 첫 글자도 아니다."""
    order, real = [], shop.connect
    monkeypatch.setattr(shop, "connect", lambda *a, **k: order.append("조회") or real(*a, **k))
    asks(WEEK)
    api.stream("찾았습니다.")
    items, reply, talk = ask()
    [progress] = [i for i in items if isinstance(i, assistant.Progress)]
    assert progress.text.strip() and words(items) == reply.text == "찾았습니다."
    assert progress.text not in json.dumps(talk.messages, ensure_ascii=False)
    order.clear()
    asks(WEEK)
    stream = assistant.stream_reply(talk, "다시요", session=login())
    assert isinstance(next(stream), assistant.Progress) and order == []
    stream.close()


def test_app_note_counts_the_week_for_the_model(api, ask, login):
    for today, first, last in ((date(2026, 12, 9), "2026-11-30", "2026-12-06"), (date(2027, 1, 3), "2026-12-21", "2026-12-27")):
        api.reset()
        ask(session=login(today=today))
        [note] = [m["content"] for m in api.requests[0]["messages"] if m["role"] == "system"]
        assert today.isoformat() in note and note.index(first) < note.index(last)


# ── 상한 ──────────────────────────────────────────────────────
def assert_wrapped_up(request: dict) -> None:
    assert request["tool_choice"] == {"type": "none"} and request["tools"]
    assert request["messages"][-1]["role"] == "system" and request["messages"][-2]["role"] == "user"


def test_loop_ends_after_the_last_round(api, ask, asks):
    """모델이 끝없이 부르려 해도 도구를 부르는 호출은 네 번, 그 뒤에 글로만 답하는 호출 한 번이다."""
    for order_id in ("20261110-0756", MUG, MINE, "20261203-9999"):
        asks(look(order_id))
    api.stream("여기까지 확인했습니다.")
    _, reply, talk = ask()
    assert len(api.requests) == config.MAX_TOOL_ROUNDS + 1 and len(reply.tool_calls) == 4
    assert (reply.limit, reply.text, reply.source) == ("rounds", "여기까지 확인했습니다.", "model")
    assert [r["tool_choice"]["type"] for r in api.requests] == ["auto"] * 4 + ["none"]
    assert_wrapped_up(api.requests[-1])
    assert talk.messages[:-1] == api.requests[-1]["messages"]


def test_wrap_up_does_not_run_tools(api, ask, asks, monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 1)
    asks(look())
    asks(REFUND)
    _, reply, talk = ask(approve=lambda pending: pytest.fail("마무리 호출의 요청으로 고객에게 물었다"))
    assert len(api.requests) == 2 and len(reply.tool_calls) == 1
    assert (reply.source, reply.failure, reply.limit) == ("notice", "unusable: tool_use", "rounds") and talk.messages == []


@pytest.mark.parametrize("name, value, limit", [("TURN_BUDGET_KRW", 0.01, "cost"), ("TURN_SECONDS", 0, "time")])
def test_nothing_starts_after_the_budget(api, ask, asks, refunds, person, monkeypatch, name, value, limit):
    """상한을 넘긴 뒤에 온 접수 요청은 고객에게 묻지도 않는다."""
    monkeypatch.setattr(config, name, value)
    asks(REFUND)
    api.stream("시간이 부족해 접수하지 못했습니다.")
    customer = person()
    _, reply, _ = ask(approve=customer)
    assert reply.limit == limit and errors(reply) == ["skipped"] and customer.asked == [] and refunds() == []
    assert_wrapped_up(api.requests[1])


def test_time_is_checked_before_each_tool(api, ask, asks, refunds, person, monkeypatch):
    """앞의 확인 화면에서 시간이 다 갔다. 이미 승인한 것은 접수하고, 같은 답의 다음 접수는 시작하지 않는다."""
    asks(REFUND, ("request_refund", {"order_id": MUG, "reason": "단순 변심"}))
    customer = person(before=lambda pending: monkeypatch.setattr(config, "TURN_SECONDS", 0))
    _, reply, _ = ask(approve=customer)
    assert errors(reply) == [None, "skipped"] and [p.order_id for p in customer.asked] == [MINE]
    assert [r[2] for r in refunds()] == [MINE] and reply.limit == "time"


def test_same_call_is_not_run_twice(api, ask, asks, refunds, person):
    asks(look())
    asks(look(), look(MUG))
    asks(look())
    api.stream("준비 중입니다.")
    _, reply, _ = ask()
    assert errors(reply) == [None, "repeated", None, "repeated"] and reply.limit == "repeats" and len(api.requests) == 4
    assert api.requests[2]["messages"][-1]["content"][0]["is_error"] is True
    assert_wrapped_up(api.requests[3])


def test_no_other_model_after_the_limit(api, ask, asks, monkeypatch):
    """쓸 것을 다 쓴 턴을 비싼 모델로 처음부터 다시 하지 않는다."""
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 1)
    asks(look())
    api.fail(529, "overloaded_error", times=50)
    _, reply, _ = ask()
    assert {r["model"] for r in api.requests} == {config.MODEL} and (reply.source, reply.limit) == ("notice", "rounds")


# ── 접수: 턴 안에서 ─────────────────────────────────────────────
def test_refund_in_one_turn(api, ask, asks, refunds, person):
    asks(REFUND)
    api.stream("환불을 ", "접수했습니다.")
    customer = person()
    _, reply, _ = ask("접수해 주세요", approve=customer)
    assert len(customer.asked) == len(refunds()) == 1 and (reply.text, reply.warning) == ("환불을 접수했습니다.", None)
    sent = json.dumps(api.requests, ensure_ascii=False)
    assert "C-1001" not in sent and customer.asked[0].id not in sent


def test_no_screen_no_refund(api, ask, asks, refunds):
    asks(REFUND)
    _, reply, _ = ask()
    assert errors(reply) == ["not_approved"] and refunds() == []


@pytest.mark.parametrize("answer, rows", [(True, 1), (False, 0)])
def test_other_model_does_not_ask_again(api, ask, asks, refunds, person, answer, rows):
    """접수한 뒤 기본 모델이 붐벼 턴을 처음부터 다시 한다. 고객은 한 번만 답하고, 접수는 한 번만 된다."""
    asks(REFUND)
    api.fail(529, "overloaded_error", times=RETRIES)
    asks(REFUND)
    api.stream("처리했습니다.")
    customer = person(answer)
    _, reply, _ = ask(approve=customer)
    assert reply.source == "fallback" and len(customer.asked) == 1 and len(refunds()) == rows
    assert [t["attempt"] for t in reply.tool_calls] == [1, 2]


def test_changed_order_is_shown_and_asked_again(api, ask, asks, refunds, person, sql):
    """승인한 뒤 금액이 바뀌었다. 같은 턴에서 다시 계산하고, 바뀐 금액으로 다시 묻는다."""
    changes = iter(["UPDATE orders SET item_total = 80000 WHERE order_id = '20261203-1188'"])
    customer = person(before=lambda pending: [sql(change) for change in changes])
    asks(CALC)
    asks(REFUND)
    asks(CALC)
    asks(REFUND)
    api.stream("바뀐 금액으로 접수했습니다.")
    _, reply, _ = ask(approve=customer)
    assert errors(reply) == [None, "changed", None, None]
    assert [p.amount for p in customer.asked] == [89000, 80000] and [r[-1] for r in refunds()] == [80000]


def test_rolled_back_write_can_be_tried_again(api, asks, refunds, person, sql, run, login):
    """잠깐의 실패는 되풀이로 세지 않는다. 내용이 그대로면 이미 받은 승인으로 다시 한다."""
    run("request_refund", {"order_id": MUG, "reason": "단순 변심"}, approve=person())
    sql("CREATE TRIGGER broken BEFORE INSERT ON refunds BEGIN SELECT RAISE(ABORT, 'disk'); END")
    asks(REFUND)
    asks(REFUND)
    api.stream("접수했습니다.")
    customer, items = person(), []
    for item in assistant.stream_reply(Conversation("규칙"), "접수해 주세요", session=login(), approve=customer):
        if isinstance(item, assistant.Progress) and customer.asked:
            sql("DROP TRIGGER IF EXISTS broken")  # 둘째 시도의 진행 표시가 나왔다. 데이터베이스가 돌아왔다
        items.append(item)
    assert errors(items[-1]) == ["internal", None] and len(customer.asked) == 1 and len(refunds()) == 2


def test_cut_off_after_the_commit(api, ask, asks, refunds, person):
    """저장은 끝났는데 답이 끊겼다. 되었는지 단정하지 않고 확인할 곳을 알린다. 다시 부탁해도 묻지 않고 1건이다."""
    asks(REFUND)
    api.fail(400, "invalid_request_error")
    _, reply, talk = ask("접수해 주세요", approve=person())
    assert reply.source == "notice" and "주문 내역" in reply.text and len(refunds()) == 1 and talk.messages == []
    asks(REFUND)
    api.stream("이미 접수되어 있습니다.")
    again = person()
    _, reply, _ = ask("접수됐나요? 다시 해 주세요", talk=talk, approve=again)
    assert again.asked == [] and len(refunds()) == 1 and reply.tool_calls[0]["result"]["already"] is True


def test_plain_failure_does_not_mention_refunds(api, ask, asks, person):
    """접수를 시작하지 않은 턴과 거절한 턴은 0건인 것을 안다. 괜히 걱정하게 하지 않는다."""
    for call, customer in ((look(), None), (REFUND, person(False))):
        api.reset()
        asks(call)
        api.fail(400, "invalid_request_error")
        assert "주문 내역" not in ask(approve=customer)[1].text


# ── 말과 데이터 ────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["네, 환불을 접수했습니다.", "접수되었습니다. 감사합니다.", "환불 접수가 완료되었습니다."])
def test_claim_without_a_refund_is_corrected(api, ask, text):
    api.stream(text)
    items, reply, talk = ask("접수해 주세요")
    assert reply.warning == "unbacked_claim" and reply.text.startswith(text) and len(reply.text) > len(text) + 5
    assert words(items) == reply.text  # 고객이 본 것과 남긴 것이 같다
    assert "".join(b.get("text", "") for b in talk.messages[-1]["content"]) == reply.text


@pytest.mark.parametrize("text", ["이대로 접수할까요?", "아직 접수되지 않았습니다.", "앱에서 접수하실 수 있습니다."])
def test_other_words_are_left_alone(api, ask, text):
    api.stream(text)
    _, reply, _ = ask()
    assert (reply.text, reply.warning) == (text, None)


# ── 기록 ──────────────────────────────────────────────────────
def test_record_tells_why_it_answered_so(api, ask, asks):
    asks(WEEK, look("20261204-0911"))
    asks(CALC)
    api.stream("89,000원입니다.")
    _, reply, _ = ask()
    assert [(r["attempt"], r["round"], r["stop_reason"], r["tools"]) for r in reply.rounds] == [
        (1, 1, "tool_use", ["list_orders", "get_order"]), (1, 2, "tool_use", ["calc_refund"]), (1, 3, "end_turn", [])]
    assert all(r["model"] == config.MODEL and r["cost_usd"] > 0 for r in reply.rounds)
    assert [r["at"] for r in reply.rounds] == sorted(r["at"] for r in reply.rounds) and reply.rounds[-1]["at"] <= reply.elapsed
    assert [(t["round"], t["name"], t["error"]) for t in reply.tool_calls] == [
        (1, "list_orders", None), (1, "get_order", "not_found"), (2, "calc_refund", None)]
    listed, missing, quoted = (t["result"] for t in reply.tool_calls)
    assert listed == {"orders": [MINE], "more": False} and missing is None
    assert quoted == {"order_id": MINE, "status": "배송 준비 중", "refundable": True, "how": "주문 취소", "amount": 89000,
                      "confirmed": True}
