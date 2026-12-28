"""약속 28-2, 28-3: 멈추고, 이어받고, 다시 확인한다."""
import json
import time
from datetime import timedelta

import pytest
from agent07_help import ASK_CANCEL, ASK_RETURN, CANCEL, KNIT, OTHER, PADDING, RETURN, START, Talk


def start(talk, words=ASK_CANCEL, reading=CANCEL):
    answer = talk.ask(words, reading)
    assert answer.stop == "waiting"
    return answer


def test_no_answer_yet_is_not_a_refusal(talk):
    from agent import keep
    answer = start(talk)
    assert (answer.text, answer.status) == ("", "ok") and talk.rows("refunds") == [] and talk.conversation.messages == []
    screen = answer.screen
    assert (screen["order_id"], screen["how"], screen["amount"]) == (PADDING, "주문 취소", 89000) and "89,000원" in screen["question"]
    assert (screen["shown_at"], screen["until"]) == (START.isoformat(), (START + timedelta(hours=24)).isoformat())
    assert keep.waiting(talk.conversation.id) == screen
    assert [row["reason"] for row in answer.path if row["type"] == "stop"] == ["waiting"]


def test_yes_the_next_day_finishes_the_same_turn(talk):
    first = start(talk)
    talk.reopen()
    done = talk.resume("승인", screen=first.screen, hours=20)
    assert done.stop == "answered" and done.screen is None and "접수했습니다" in done.text and "89,000원" in done.text
    [row] = talk.rows("refunds")
    assert (row["amount"], row["approval_id"], row["requested_on"]) == (89000, first.screen["id"], "2026-12-10")
    assert done.task_id == first.task_id and talk.api.requests == []                             # 라우터의 모델을 다시 부르지 않는다
    assert [t["name"] for t in done.tool_calls] == ["list_orders", "calc_refund", "cancel_order"]
    assert done.cost_usd == first.cost_usd > 0 and len(done.rounds) == 1
    assert talk.conversation.turns == 1 and talk.conversation.messages[0]["content"][-1]["text"] == ASK_CANCEL


def test_the_path_tells_one_turn_with_the_wait_in_it(talk):
    done = talk.resume("승인", screen=start(talk).screen, hours=3)
    assert [row["step"] for row in done.path] == list(range(len(done.path))) and {row["task_id"] for row in done.path} == {done.task_id}
    kinds = [row["type"] for row in done.path]
    assert kinds.count("task") == kinds.count("stop") == kinds.count("resume") == kinds.count("approval") == 1
    [line] = [row for row in done.path if row["type"] == "resume"]
    assert line["how"] == "승인" and line["waited"] == 3 * 3600
    from agent import paths
    assert "10,800" in paths.render(done.path)


def test_waiting_is_not_working(talk):
    def slow(pending):
        time.sleep(0.6)
        return True
    started = time.perf_counter()
    done = talk.ask(ASK_CANCEL, CANCEL, approve=slow)
    assert done.elapsed <= time.perf_counter() - started - 0.6      # 느린 컴퓨터에서도 기다린 만큼은 빠져 있다
    assert len(talk.rows("refunds")) == 1


def test_no_writes_nothing(talk):
    done = talk.resume("거절", screen=start(talk).screen)
    assert done.stop == "answered" and "접수하지 않았습니다" in done.text and talk.rows("refunds") == []
    assert [t["error"] for t in done.tool_calls][-1] == "declined"


@pytest.mark.parametrize("hours, count", [(24, 1), (25, 0)])
def test_an_approval_does_not_live_forever(talk, hours, count):
    done = talk.resume("승인", screen=start(talk).screen, hours=hours)
    assert len(talk.rows("refunds")) == count and done.stop == "answered" and talk.api.requests == []
    assert ([t["error"] for t in done.tool_calls][-1] == "expired") is (count == 0)
    assert ("접수하지 않았습니다" in done.text) is (count == 0)


def test_a_different_amount_is_asked_again(talk):
    from agent import keep
    first = start(talk)
    talk.sql(f"UPDATE orders SET item_total = 79000 WHERE order_id = '{PADDING}'")
    second = talk.resume("승인", screen=first.screen)
    assert second.stop == "waiting" and second.screen["amount"] == 79000 and talk.rows("refunds") == []
    late = talk.resume("승인", screen=first.screen)                                            # 다른 창에 남아 있던 옛 화면의 '네'
    assert late.stop == "waiting" and late.screen == second.screen == keep.waiting(talk.conversation.id) and talk.rows("refunds") == []
    done = talk.resume("승인", screen=second.screen)
    assert "79,000원" in done.text and [r["amount"] for r in talk.rows("refunds")] == [79000]


def test_a_shipped_order_is_not_cancelled(talk):
    first = start(talk)
    talk.sql(f"UPDATE orders SET status = '배송 중' WHERE order_id = '{PADDING}'")
    done = talk.resume("승인", "출고되어 취소할 수 없습니다.", screen=first.screen)
    assert talk.rows("refunds") == [] and "접수했습니다" not in done.text and done.stop == "answered"


def test_go_on_does_not_answer_for_the_customer(talk):
    first = start(talk)
    again = talk.resume("이어서", hours=1)
    assert again.stop == "waiting" and again.screen == first.screen and talk.rows("refunds") == []


def test_only_the_same_customer_goes_on(talk):
    first = start(talk)
    with pytest.raises(ValueError):
        talk.resume("승인", screen=first.screen, who="C-2002")
    assert talk.rows("refunds") == []
    assert talk.resume("승인", screen=first.screen).stop == "answered"


def test_nothing_to_go_on_with(talk):
    with pytest.raises(ValueError):
        talk.resume("이어서")
    first = start(talk)
    with pytest.raises(ValueError):
        talk.resume("네", screen=first.screen)
    talk.resume("승인", screen=first.screen)
    talk.reopen()
    with pytest.raises(ValueError):                                                            # '네'를 두 번 눌렀다
        talk.resume("승인", screen=first.screen)
    assert len(talk.rows("refunds")) == 1 and talk.conversation.turns == 1


def test_a_new_question_closes_the_old_screen(talk):
    from agent import keep
    first = start(talk)
    answer = talk.ask("고마워요", OTHER, "네, 또 말씀해 주세요.")
    assert answer.text == "네, 또 말씀해 주세요." and keep.waiting(talk.conversation.id) is None
    assert talk.conversation.turns == 2 and "접수하지 않았" in json.dumps(talk.conversation.messages[:3], ensure_ascii=False)
    with pytest.raises(ValueError):
        talk.resume("승인", screen=first.screen)
    assert talk.rows("refunds") == []


def test_nothing_of_the_last_turn_is_left(talk):
    """같은 스레드에 앞 턴의 값이 남으면 지나온 길과 도구 기록이 이어 붙는다."""
    talk.ask(ASK_CANCEL, CANCEL, approve=True)
    second = talk.ask(ASK_RETURN, RETURN, approve=True)
    assert [t["name"] for t in second.tool_calls][0] == "list_orders" and [t["name"] for t in second.tool_calls].count("create_return") == 1
    [flow] = [row for row in second.path if row["type"] == "flow"]
    assert flow["moves"][0][0] == "주문 확인" and len(flow["moves"]) == len({tuple(m) for m in flow["moves"]})
    assert len(talk.rows("refunds")) == 2


@pytest.mark.parametrize("day, booked", [("내일", None), ("금요일", "2026-12-11")])
def test_tomorrow_is_the_day_after_it_was_said(talk, day, booked):
    first = start(talk, ASK_RETURN.replace("목요일", day), RETURN | {"day": day})
    done = talk.resume("승인", screen=first.screen, hours=20)                                  # 12월 10일 아침 8시
    assert [r["order_id"] for r in talk.rows("refunds")] == [KNIT] and [r["day"] for r in talk.rows("pickups")] == ([booked] if booked else [])
    assert ("언제가 좋으세요" in done.text) is (booked is None)


def test_the_model_cannot_wait(talk):
    """그래프 밖에서 모델이 부른 접수는 이어 갈 자리가 없다. 거절로 적지 않는다."""
    done = talk.ask("20261203-1188 취소요", OTHER, ("cancel_order", {"order_id": PADDING}), "앱의 주문 내역에서 신청해 주세요.")
    assert [t["error"] for t in done.tool_calls] == ["not_approved"] and done.stop == "answered" and talk.rows("refunds") == []


def test_what_is_saved_is_not_believed_blindly(talk):
    """접수했다고 적어 둔 뒤 끊겼는데 접수 내역에는 없다. 접수했다고 말하지 않는다."""
    from agent import cuts

    def die():
        raise cuts.Cut
    first = start(talk)
    with pytest.raises(cuts.Cut), cuts.at("답하는 중", die):
        talk.resume("승인", screen=first.screen)
    talk.sql("DELETE FROM refunds")
    done = talk.resume("이어서", "접수 내역에 없습니다. 다시 접수할까요?")
    assert "접수했습니다" not in done.text and talk.rows("refunds") == []


def test_two_talks_do_not_mix(talk, tmp_path):
    from agent import keep
    first, other = start(talk), Talk(talk.target, tmp_path / "other")
    second = other.ask(ASK_RETURN, RETURN)
    assert keep.waiting(talk.conversation.id) == first.screen and keep.waiting(other.conversation.id) == second.screen
    assert "89,000원" in talk.resume("승인", screen=first.screen).text and other.rows("refunds") == []
