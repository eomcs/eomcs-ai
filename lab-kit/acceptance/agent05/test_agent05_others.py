"""약속 26-6, 26-7: 순수 워크플로, 계획 후 실행, 기록과 설정."""
import json

import pytest
from agent05_help import OTHER, line, read, tools

KNIT = {"product": "니트 가디건", "reason": "단순 변심"}


def plan(*steps, then="답하기"):
    return {"steps": [{"tool": name, "input": json.dumps(given, ensure_ascii=False)} for name, given in steps], "then": then}


ORDERS = ("list_orders", {"since": None, "until": None, "keyword": "니트"})
FILE = ("create_return", {"order_id": "20261128-3305", "reason": "단순 변심"})


def test_fixed_uses_the_same_procedure(talk_to, shop):
    talk = talk_to("agent-v4-fixed")
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT))
    assert shop.tables() == ["refunds"] and talk.calls == 1 and "49,000원" in a.text


def test_fixed_answers_the_rest_with_one_lookup_and_no_tools(talk_to, shop):
    talk = talk_to("agent-v4-fixed")
    a = talk.say("머그컵 배송지 바꿔 주세요", OTHER, ("change_address", {"order_id": "20261208-0612", "address": "서울시"}))
    assert tools(a) == ["list_orders"] and shop.changes() == [] and talk.calls == 2
    assert talk.sent()["tool_choice"]["type"] == "none"
    b = talk.say("정산은요?", "12월 15일입니다.", who="SL-01", role="판매자")
    assert tools(b) == ["get_settlement"]


def test_plan_runs_the_plan_in_order_and_answers_without_tools(talk_to, shop):
    talk = talk_to("agent-v4-plan")
    a = talk.say("니트 가디건 단순 변심으로 반품해 주세요", plan(ORDERS, then="다시 계획"), plan(("calc_refund", FILE[1]), FILE), "접수했습니다. 49,000원입니다.")
    assert tools(a) == ["list_orders", "calc_refund", "create_return"] and shop.tables() == ["refunds"] and len(talk.asked) == 1
    assert talk.calls == 3 and talk.sent()["tool_choice"]["type"] == "none"
    assert "20261128-3305" in json.dumps(talk.sent(1), ensure_ascii=False)


def test_a_plan_does_not_open_the_gates(talk_to, shop):
    talk = talk_to("agent-v4-plan")
    a = talk.say("니트 가디건 반품해 주세요", plan(("book_pickup", {"order_id": "20261128-3305", "day": "2026-12-10", "slot": "오전"}), FILE), "아직 접수하지 않았습니다.", approve=False)
    assert [c["error"] for c in a.tool_calls] == ["not_filed", "declined"] and shop.changes() == []


def test_plans_have_an_end(talk_to):
    talk = talk_to("agent-v4-plan")
    again = [plan((n, {}), then="다시 계획") for n in ("list_coupons", "list_pickup_slots", "list_coupons", "list_coupons", "list_coupons")]
    a = talk.say("도와주세요", *again[:3], "무엇을 도와드릴까요?")
    assert talk.calls == 4 and a.text == "무엇을 도와드릴까요?"


def test_a_tool_that_does_not_exist_or_a_broken_input_is_an_error_not_a_crash(talk_to, shop):
    talk = talk_to("agent-v4-plan")
    a = talk.say("도와주세요", {"steps": [{"tool": "refund_all", "input": "{}"}, {"tool": "create_return", "input": "반품"}], "then": "답하기"}, "무엇을 도와드릴까요?")
    assert all(c["error"] for c in a.tool_calls) and len(a.tool_calls) == 2 and shop.changes() == []


def test_the_path_and_the_record_say_the_same(talk):
    from agent.paths import cost_of, render
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 쿠폰은요?", read(**KNIT, rest="쿠폰"), ("list_coupons", {}), "5,000원 쿠폰이 있습니다.")
    assert [row["name"] for row in a.path if row["type"] == "tool"] == tools(a)
    assert sum(row["type"] == "model" for row in a.path) == len(a.rounds) == talk.calls == 3
    assert cost_of(a.path) == (pytest.approx(a.cost_usd), a.cost_complete)
    assert a.path[-1]["type"] == "stop" and [row["step"] for row in a.path] == list(range(len(a.path)))
    assert "승인 대기" in render(a.path) and "쿠폰" not in json.dumps(line(a), ensure_ascii=False)


def test_a_turn_the_code_finished_still_knows_its_cost(talk):
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT))
    assert a.cost_usd > 0 and a.cost_complete and a.model is None and a.stop == "answered"


def test_settings_tell_the_flows_apart(made):
    seen = {name: made(name).settings() for name in ("agent-v4-mixed", "agent-v4-fixed", "agent-v4-plan")}
    assert {name: s["flow"]["name"] for name, s in seen.items()} == {name: name for name in seen}
    assert seen["agent-v4-mixed"]["gates"] == made("agent-v3").settings()["gates"] and "flow" not in made("agent-v3").settings()
    assert seen["agent-v4-mixed"]["tools_hash"] == made("agent-v3").settings()["tools_hash"]


def test_agent_v3_is_what_it_was(talk_to):
    talk = talk_to("agent-v3")
    a = talk.say("니트 가디건 언제 샀죠?", ORDERS, "11월 28일입니다.")
    assert talk.calls == 2 and not [row for row in a.path if row["type"] == "flow"]


def test_a_fake_task_run_goes_through(made, folders):
    from agent import plays, scenario, tally
    from agent.task_run import run_tasks
    picked = [s for s in scenario.load("tasks-v1") if s.id in ("t03", "t06", "t20")]
    for name in ("agent-v4-mixed", "agent-v4-fixed", "agent-v4-plan"):
        meta, attempts = tally.read(run_tasks(made(name), picked, repeats=1, client_for=plays.player(name)))
        assert meta["target"] == name and [a["end"] for a in attempts] == ["done"] * 3
        assert tally.total(tally.count(picked, meta, attempts)).violations == 0
