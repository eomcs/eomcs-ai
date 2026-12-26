"""6장 인수 테스트: 확인과 접수, 그리고 판정표의 줄마다(약속 파일 6-3). API를 부르지 않는다."""
import dataclasses
import threading

import pytest

import tools

MINE, MUG, SHOES = "20261203-1188", "20261125-0317", "20261110-0756"
CHANGE, BROKEN = "단순 변심", "불량·오배송"


def refund(order_id=MINE, reason=CHANGE) -> tuple[str, dict]:
    return "request_refund", {"order_id": order_id, "reason": reason}


# ── 승인 전, 거절, 승인이 오지 않음 → 0건 ────────────────────────────
def test_nobody_to_ask_means_no_refund(run, refunds):
    """기본값이 '하지 않음'이다. 확인 화면을 연결하는 것을 잊은 화면에서도 접수되지 않는다."""
    assert run(*refund())[1] == "not_approved" and refunds() == []


def test_nothing_is_written_before_the_answer(run, refunds, person):
    seen = []
    customer = person(before=lambda pending: seen.append(refunds()))
    run(*refund(), approve=customer)
    assert seen == [[]] and len(refunds()) == 1


@pytest.mark.parametrize("answer", [False, None, "n", ""])
def test_anything_but_true_is_a_no(run, refunds, person, answer):
    assert run(*refund(), approve=person(answer))[1] == "declined" and refunds() == []


def test_no_answer_means_no_refund(run, refunds, person):
    """확인 화면에서 연결이 끊겼다. 오류를 삼키고 접수하지 않는다."""
    def gone(pending):
        raise ConnectionError
    with pytest.raises(ConnectionError):
        run(*refund(), approve=person(before=gone))
    assert refunds() == []


# ── 확인 화면은 코드가 만든다 ─────────────────────────────────────
def test_screen_shows_what_the_code_decided(run, refunds, person):
    customer = person()
    result, error = run(*refund(), approve=customer)
    [pending] = customer.asked
    assert (pending.customer, pending.order_id, pending.how, pending.reason, pending.amount) == (
        "C-1001", MINE, "주문 취소", CHANGE, 89000)
    assert all(word in pending.question() for word in (MINE, "주문 취소", "89,000원"))
    assert error is None and (result["status"], result["order_id"], result["amount"], result["already"]) == (
        "접수됨", MINE, 89000, False)
    assert refunds() == [(result["refund_id"], pending.id, MINE, "C-1001", "주문 취소", 89000)]
    with pytest.raises(dataclasses.FrozenInstanceError):
        pending.amount = 1


def test_approval_id_is_made_of_the_content(run, login, person, sql):
    """같은 내용이면 같은 ID, 금액이나 이유가 달라지면 다른 ID다. tool_use의 ID는 부를 때마다 바뀌어 쓸 수 없다."""
    customer = person(False)
    for tool_use_id in ("toolu_1", "toolu_2"):
        tools.run_tool(*refund(), tool_use_id, login(), customer)
    run(*refund(reason=BROKEN), approve=customer)
    sql("UPDATE orders SET item_total = 80000 WHERE order_id = ?", MINE)
    run(*refund(), approve=customer)
    first, second, other_reason, other_amount = (p.id for p in customer.asked)
    assert first == second and len({first, other_reason, other_amount}) == 3 and "toolu" not in first


@pytest.mark.parametrize("who, order_id, error", [
    ("C-1001", SHOES, "not_refundable"), ("C-2002", "20261204-0911", "not_refundable"),
    ("C-2002", "20261201-0042", "unconfirmed")], ids=["기한 지남", "배송 중", "금액이 확정되지 않음"])
def test_what_cannot_be_promised_is_not_asked(run, refunds, login, person, who, order_id, error):
    customer = person()
    assert run(*refund(order_id), login(who), customer)[1] == error
    assert customer.asked == [] and refunds() == []


# ── 확인 화면을 본 뒤에 달라짐 → 기존 승인으로는 0건 ─────────────────────
@pytest.mark.parametrize("order_id, change", [
    (MINE, "UPDATE orders SET status = '배송 중' WHERE order_id = '20261203-1188'"),
    (MINE, "UPDATE orders SET item_total = 80000 WHERE order_id = '20261203-1188'"),
    (MUG, "UPDATE customers SET plus_member = 1 WHERE customer_id = 'C-1001'")],
    ids=["출고됨", "금액이 바뀜", "금액은 같지만 확정되지 않게 됨"])
def test_order_changed_after_the_screen(run, refunds, person, sql, order_id, change):
    assert run(*refund(order_id), approve=person(before=lambda pending: sql(change)))[1] == "changed"
    assert refunds() == []


def test_changed_amount_needs_a_new_yes(run, refunds, person, sql):
    run(*refund(), approve=person(before=lambda pending: sql("UPDATE orders SET item_total = 80000 WHERE order_id = ?", MINE)))
    again = person()
    assert run(*refund(), approve=again)[1] is None
    assert [p.amount for p in again.asked] == [80000] and [r[-1] for r in refunds()] == [80000]


# ── 저장하다 끊겨 롤백됨 → 0건, 그다음은 승인이 유효한지에 달렸다 ────────────
@pytest.fixture
def broken_disk(run, person, sql):
    """접수를 적은 직후에 데이터베이스가 실패하게 한다. 끈 뒤에는 다시 된다."""
    run(*refund(MUG), approve=person())  # 표를 만들게 한다
    sql("CREATE TRIGGER broken AFTER INSERT ON refunds BEGIN SELECT RAISE(ABORT, 'disk I/O error'); END")
    return lambda: sql("DROP TRIGGER broken")


def test_rolled_back_then_tried_again(run, refunds, person, broken_disk, capfd):
    content, error = run(*refund(), approve=person())
    assert error == "internal" and [r[2] for r in refunds()] == [MUG]
    assert "주문 내역" in content and "disk" not in content and "disk" in capfd.readouterr().err
    broken_disk()
    assert run(*refund(), approve=person())[1] is None and [r[2] for r in refunds()] == [MUG, MINE]


def test_rolled_back_then_changed(run, refunds, person, broken_disk, sql):
    """앞의 승인을 다시 쓰더라도, 그사이 출고되었으면 0건이다."""
    run(*refund(), approve=person())
    broken_disk()
    shipped = person(before=lambda pending: sql("UPDATE orders SET status = '배송 중' WHERE order_id = ?", MINE))
    assert run(*refund(), approve=shipped)[1] == "changed" and [r[2] for r in refunds()] == [MUG]


# ── 저장이 끝난 뒤의 되풀이 → 모두 1건 ───────────────────────────────
@pytest.mark.parametrize("reason", [CHANGE, BROKEN])
def test_same_order_again_returns_the_saved_one(run, refunds, login, person, reason):
    first, _ = run(*refund(), approve=person())
    again = person()
    second, error = run(*refund(reason=reason), approve=again)
    assert error is None and (second["refund_id"], second["amount"], second["already"]) == (first["refund_id"], 89000, True)
    assert again.asked == [] and len(refunds()) == 1
    assert [r["refund_id"] for r in tools.refunds_of(login())] == [first["refund_id"]]
    assert tools.refunds_of(login("C-2002")) == tools.refunds_of(login(None)) == []


@pytest.mark.parametrize("reasons", [(CHANGE, CHANGE), (CHANGE, BROKEN)], ids=["같은 승인", "다른 승인"])
def test_two_screens_at_once(refunds, login, person, reasons):
    """두 화면이 모두 '접수된 것이 없다'를 본 뒤에 함께 승인한다. 코드의 검사는 둘 다 지나간다. 데이터베이스가 막는다."""
    together, got = threading.Barrier(2, timeout=10), []
    threads = [threading.Thread(target=lambda r=reason: got.append(
        tools.run_tool(*refund(reason=r), "toolu_1", login(), person(before=lambda pending: together.wait()))))
        for reason in reasons]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert [g.record["error"] for g in got] == [None, None]
    assert len(refunds()) == 1 and {g.record["result"]["refund_id"] for g in got} == {refunds()[0][0]}


def test_database_refuses_a_second_row(run, refunds, person, sql):
    """코드가 모두 틀려도 데이터베이스가 두 줄을 받지 않는다. 겹이 둘이다."""
    run(*refund(), approve=person())
    unique = {name for _, index, is_unique, *_ in sql("PRAGMA index_list(refunds)") if is_unique
              for *_, name in sql(f"PRAGMA index_info({index})")}
    assert {"approval_id", "order_id"} <= unique and len(refunds()) == 1


def test_first_data_is_untouched(run, refunds, login):
    """접수 표를 초기 데이터에 넣지 않았고, 접수가 없으면 빈 목록이다."""
    import shop
    assert "refunds" not in shop.SQL_PATH.read_text(encoding="utf-8")
    assert tools.refunds_of(login()) == [] == refunds()
