"""정리만 했는가(약속 22-1): 같은 가짜 응답을 주면 두 루프가 보낸 요청, 내놓은 것, 대화, 답, 접수가 같다."""
import pytest

import config
import shop

MINE, MUG = "20261203-1188", "20261125-0317"
RETRIES = config.MAX_RETRIES + 1
WEEK = ("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"})
CALC = ("calc_refund", {"order_id": MINE, "reason": "단순 변심"})
REFUND = ("request_refund", {"order_id": MINE, "reason": "단순 변심"})


def look(order_id: str = MINE) -> tuple[str, dict]:
    return "get_order", {"order_id": order_id}


@pytest.fixture
def same(play):
    """두 루프로 돌려 견주고, 새 루프가 한 일을 돌려준다."""
    def go(script, **options):
        old, new = play(script, "assistant", **options), play(script, "agent", **options)
        a, b = old.seen(), new.seen()
        for name in a:
            assert a[name] == b[name], name
        return new
    return go


def test_plain_answers(api, same):
    assert same(lambda: api.stream("안녕", "하세요.")).reply.text == "안녕하세요."
    same(lambda: api.stream("로그인 없이", " 답합니다."), session=None)


def test_find_calculate_answer(api, asks, same):
    def script():
        asks(WEEK, text="찾아볼게요.")
        asks(CALC)
        api.stream("89,000원을 ", "돌려받습니다.")
    got = same(script)
    assert len(got.requests) == 3 and [t["name"] for t in got.reply.tool_calls] == ["list_orders", "calc_refund"]


def test_parallel_failures_and_unknown_tools(api, asks, same):
    def script():
        asks(look(MUG), look("20261204-0911"), look(MINE))
        asks(("delete_order", {"order_id": MINE}), ("get_order", {"id": 3}))
        api.stream("확인했습니다.")
    got = same(script)
    assert [t["error"] for t in got.reply.tool_calls][:3] == [None, "not_found", None] and all(t["error"] for t in got.reply.tool_calls[3:])


def test_round_limit(api, asks, same):
    def script():
        for order_id in ("20261110-0756", MUG, MINE, "20261203-9999"):
            asks(look(order_id))
        api.stream("여기까지 확인했습니다.")
    got = same(script)
    assert got.reply.limit == "rounds" and [r["tool_choice"]["type"] for r in got.requests] == ["auto"] * 4 + ["none"]


def test_repeats(api, asks, same):
    def script():
        asks(look())
        asks(look(), look(MUG))
        asks(look())
        api.stream("준비 중입니다.")
    assert same(script).reply.limit == "repeats"


@pytest.mark.parametrize("name, value", [("TURN_BUDGET_KRW", 0.01), ("TURN_SECONDS", 0)])
def test_nothing_starts_after_the_budget(api, asks, same, person, monkeypatch, name, value):
    monkeypatch.setattr(config, name, value)

    def script():
        asks(REFUND)
        api.stream("접수하지 못했습니다.")
    got = same(script, approve=person)
    assert [t["error"] for t in got.reply.tool_calls] == ["skipped"] and got.refunds == []


def test_wrap_up_does_not_run_tools(api, asks, same, person, monkeypatch):
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 1)

    def script():
        asks(look())
        asks(REFUND)
    got = same(script, approve=person)
    assert got.reply.source == "notice" and got.refunds == [] and len(got.requests) == 2


@pytest.mark.parametrize("answer, rows", [(True, 1), (False, 0), ("네", 0)])
def test_refund_waits_for_the_customer(api, asks, same, person, answer, rows):
    """승인은 True 하나다. 두 번 부탁받아도 한 번만 묻고 한 번만 접수한다."""
    def script():
        asks(REFUND)
        asks(REFUND)
        api.stream("처리했습니다.")
    customers = []

    def approve():
        customers.append(person(answer))
        return customers[-1]
    got = same(script, approve=approve)
    assert len(got.refunds) == rows and [len(c.asked) for c in customers] == [1, 1]


def test_the_next_model_does_not_ask_again(api, asks, same, person):
    """고객이 거절한 접수를 대신 나선 모델이 또 부탁한다. 고객에게 다시 묻지 않는다."""
    def script():
        asks(REFUND)
        api.fail(529, "overloaded_error", times=RETRIES)
        asks(REFUND)
        api.stream("접수하지 않았습니다.")
    customers = []

    def approve():
        customers.append(person(False))
        return customers[-1]
    got = same(script, approve=approve)
    assert [len(c.asked) for c in customers] == [1, 1] and got.refunds == [] and len(got.reply.tool_calls) == 2


def test_no_one_to_ask(api, asks, same):
    def script():
        asks(REFUND)
        api.stream("확인이 필요합니다.")
    got = same(script)
    assert got.refunds == [] and got.reply.tool_calls[0]["error"]


def test_unbacked_claim_is_corrected(api, same):
    got = same(lambda: api.stream("환불을 접수했습니다."))
    assert got.reply.warning == "unbacked_claim" and "확인: 아직" in got.reply.text


def test_another_model_takes_over(api, asks, same):
    def script():
        asks(look())
        api.fail(529, "overloaded_error", times=RETRIES)
        api.stream("다른 모델의 답입니다.")
    got = same(script)
    assert got.reply.source == "fallback" and got.requests[-1]["model"] == config.FALLBACK_MODEL


@pytest.mark.parametrize("break_it", ["bad_request", "both_busy", "cut", "refused", "truncated", "paused", "empty"])
def test_failures_end_the_same_way(api, same, break_it):
    def script():
        match break_it:
            case "bad_request": api.fail(400, "invalid_request_error")
            case "both_busy": api.fail(529, "overloaded_error", times=RETRIES * 2)
            case "cut": api.stream("보여 주던", " 글", cut=True)
            case "refused": api.stream("중간까지", stop_reason="refusal")
            case "truncated": api.stream("길어서 잘린", stop_reason="max_tokens")
            case "paused": api.stream("잠깐", stop_reason="pause_turn")
            case "empty": api.stream()
    got = same(script)
    assert got.reply.source == "notice" and got.talk.messages == []


def test_failure_after_a_refund_tells_the_customer(api, asks, same, person):
    """접수한 뒤에 끊겼다. 안내에 접수 내역을 확인하라는 말이 붙는다."""
    def script():
        asks(REFUND)
        api.fail(400, "invalid_request_error")
    got = same(script, approve=person)
    assert len(got.refunds) == 1 and got.reply.source == "notice"


def test_photo_is_read_first(api, same):
    import attachments
    photo = attachments.load(next(p for p in sorted((shop.DATA_DIR / "images").iterdir()) if p.suffix in (".png", ".jpg", ".jpeg")))
    got = same(lambda: (api.say("영수증이 아니다"), api.stream("사진을 보았습니다.")), attachments=[photo])
    assert len(got.requests) == 2 and got.reply.attachments


def test_customer_stops_reading(api, same):
    got = same(lambda: api.stream("하나 ", "둘 ", "셋"), stop_after=1)
    assert got.reply is None and got.calls == [None] and got.talk.messages


@pytest.mark.parametrize("find", ["always", "tool"])
def test_the_target_is_the_same_too(api, asks, built, query, still, monkeypatch, find):
    """평가 대상 agent-v1은 rag-v9와 같은 방식에서 같은 요청을 보내고 같은 답을 낸다."""
    from dataclasses import asdict
    from targets import make_target
    monkeypatch.setattr(config, "RAG_FIND", find)
    got = {}
    for name in ("rag-v9", "agent-v1"):
        api.reset(), asks.restart()
        if find == "tool":
            asks(("search_docs", {"query": "환불이 들어오는 시기", "kind": None, "product": None}))
        asks(look())
        api.say("찾은 대로 답합니다.")
        answer = asdict(make_target(name).answer(query()))
        got[name] = still([{k: v for k, v in answer.items() if k not in ("task_id", "stop", "path")}, list(api.requests)])
    assert got["rag-v9"] == got["agent-v1"] and len(got["agent-v1"][1]) == (3 if find == "tool" else 2)


def test_settings_differ_only_where_they_should(built, monkeypatch):
    from targets import make_target
    for find in ("always", "tool"):
        monkeypatch.setattr(config, "RAG_FIND", find)
        old, new = make_target("rag-v9").settings(), make_target("agent-v1").settings()
        assert new["version"] == "agent-v1" and {k: new.get(k) for k in old if k != "version"} == {k: v for k, v in old.items() if k != "version"}
        assert new["risks"]["request_refund"] != new["risks"]["get_order"] and ("search_docs" in new["risks"]) is (find == "tool")
