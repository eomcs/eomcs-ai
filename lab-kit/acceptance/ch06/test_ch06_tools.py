"""6장 인수 테스트: 주문 목록과 환불 계산(약속 파일 6-1, 6-2). API를 부르지 않는다."""
import json
from datetime import date

import pytest

import shop
import tools

ALL = {"since": None, "until": None, "keyword": None}
MINE, OTHERS = "20261203-1188", "20261204-0911"
CHANGE, BROKEN = "단순 변심", "불량·오배송"


def test_settings_are_in_config(run_python):
    done = run_python("import config as c; print(c.MAX_TOOL_ROUNDS, c.TURN_SECONDS, c.TURN_BUDGET_KRW, c.MAX_REPEATS,"
                      " c.EVAL_CALLS_PER_ANSWER)")
    *limits, calls = [float(v) for v in done.stdout.split()]
    assert limits == [4, 45, 30, 2] and calls >= (4 + 1) * 2, done.stderr  # 뒤의 장이 다른 호출을 더할 수 있다


# ── 정의: 모델에게 무엇을 정하게 하는가 ──────────────────────────────
def test_model_never_decides_money_or_identity():
    """금액·고객·승인을 입력에 두면 모델(과 모델을 속인 사람)이 그것을 정한다."""
    inputs = {t["name"]: set(t["input_schema"]["properties"]) for t in tools.TOOLS}
    assert inputs == {"get_order": {"order_id"}, "list_orders": {"since", "until", "keyword"},
                      "calc_refund": {"order_id", "reason"}, "request_refund": {"order_id", "reason"}}
    for tool in tools.TOOLS:
        schema = tool["input_schema"]
        assert tool["strict"] is True and schema["additionalProperties"] is False and tool["description"].strip()
        assert set(schema["required"]) == set(schema["properties"])
    assert tools.WRITES == {"request_refund"}


# ── 주문 목록 ─────────────────────────────────────────────────
def test_list_finds_last_weeks_padding(run):
    found, error = run("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"})
    [order] = found["orders"]
    assert error is None and found["more"] is False
    assert (order["order_id"], order["ordered_on"], order["status"], order["order_total"]) == (
        MINE, "2026-12-03", "배송 준비 중", 89000)
    assert "겨울 패딩 점퍼" in json.dumps(order["items"], ensure_ascii=False)


def test_list_shows_only_my_orders_newest_first(run, login, sql):
    for customer in ("C-1001", "C-2002", "C-3003", "C-4004"):
        found, _ = run("list_orders", ALL, login(customer))
        mine = [i for i, in sql("SELECT order_id FROM orders WHERE customer_id = ? ORDER BY ordered_on DESC", customer)]
        assert [o["order_id"] for o in found["orders"]] == mine and mine
    content, error = run("list_orders", ALL, login(None))
    assert error == "login" and MINE not in content


def test_list_includes_both_ends_of_the_period(run):
    day = {"since": "2026-12-03", "until": "2026-12-03"}
    assert [o["order_id"] for o in run("list_orders", ALL | day)[0]["orders"]] == [MINE]
    assert run("list_orders", ALL | {"since": "2026-12-04"})[0]["orders"] == []


@pytest.mark.parametrize("keyword", ["%", "_", "없는 상품", "' OR 1=1 --"])
def test_keyword_is_only_text(run, keyword):
    """%와 _는 LIKE에서 아무 글자나 뜻한다. 고객이 쓴 글자로만 찾는다. 찾은 것이 없는 것은 실패가 아니다."""
    assert run("list_orders", ALL | {"keyword": keyword}) == ({"orders": [], "more": False}, None)


def test_long_list_says_there_is_more(run, sql):
    """열 개에서 잘랐다는 것을 알리지 않으면 모델은 그것이 전부라고 말한다."""
    for n in range(12):
        sql("INSERT INTO orders (order_id, customer_id, ordered_on, payment_method, status, item_total, shipping_fee)"
            " VALUES (?, 'C-1001', '2026-01-01', '카드', '배송 완료', 1000, 0)", f"20260101-{n:04d}")
    found, _ = run("list_orders", ALL)
    assert len(found["orders"]) == 10 and found["more"] is True and found["orders"][0]["order_id"] == MINE


@pytest.mark.parametrize("name, tool_input", [
    ("list_orders", {}), ("list_orders", ALL | {"customer_id": "C-2002"}), ("list_orders", ALL | {"since": "지난주"}),
    ("list_orders", ALL | {"since": "2026-13-01"}), ("list_orders", ALL | {"since": "2026-12-06", "until": "2026-11-30"}),
    ("list_orders", ALL | {"keyword": ""}), ("list_orders", ALL | {"keyword": "가" * 21}), ("list_orders", ALL | {"keyword": 1}),
    ("calc_refund", {"order_id": MINE}), ("calc_refund", {"order_id": MINE, "reason": "그냥"}),
    ("calc_refund", {"order_id": "1188", "reason": CHANGE}),
    ("request_refund", {"order_id": MINE, "reason": CHANGE, "amount": 890000}),
    ("request_refund", {"order_id": MINE, "reason": CHANGE, "approved": True})], ids=str)
def test_wrong_input_is_refused(run, person, name, tool_input):
    asked = person()
    assert run(name, tool_input, approve=asked)[1] == "invalid_input" and asked.asked == []


# ── 환불 계산: 규정의 갈래마다 한 줄 ──────────────────────────────────
@pytest.mark.parametrize("customer, order_id, reason, refundable, how, amount, confirmed, deadline", [
    ("C-1001", MINE, CHANGE, True, "주문 취소", 89000, True, None),
    ("C-1001", "20261125-0317", CHANGE, True, "반품", 32500, True, "2026-12-12"),
    ("C-1001", "20261125-0317", BROKEN, True, "반품", 35500, True, "2026-12-28"),
    ("C-1001", "20261110-0756", CHANGE, False, "반품", None, True, "2026-11-27"),
    ("C-1001", "20261110-0756", BROKEN, True, "반품", 79000, True, "2026-12-13"),
    ("C-2002", OTHERS, CHANGE, False, "받은 뒤 반품", None, True, None),
    ("C-2002", "20261201-0042", CHANGE, True, "반품", 56000, False, "2026-12-18"),
    ("C-2002", "20261201-0042", BROKEN, True, "반품", 59000, True, "2027-01-03"),
    ("C-3003", "20261120-0534", CHANGE, True, "반품", 71000, True, "2026-12-10"),
    ("C-3003", "20261127-0208", CHANGE, False, "반품", None, True, "2026-12-15"),
    ("C-3003", "20261127-0208", BROKEN, True, "반품", 32900, True, "2026-12-31"),
    ("C-4004", "20261130-0777", CHANGE, False, None, None, True, None),
    ("C-4004", "20261208-0015", CHANGE, False, "주문 취소", 0, True, None)],
    ids=["출고 전", "배송비를 낸 반품", "불량", "기한 지남", "불량은 30일째까지", "배송 중", "하루플러스", "하루플러스 불량",
         "무료배송 반품", "특가", "특가 불량", "취소된 주문", "결제 전"])
def test_refund_follows_the_handbook(run, login, customer, order_id, reason, refundable, how, amount, confirmed, deadline):
    got, error = run("calc_refund", {"order_id": order_id, "reason": reason}, login(customer))
    assert error is None and got["note"].strip()
    assert (got["refundable"], got["how"], got["amount"], got["confirmed"], got["deadline"]) == (
        refundable, how, amount, confirmed, deadline)


@pytest.mark.parametrize("today, refundable", [(date(2026, 12, 12), True), (date(2026, 12, 13), False)])
def test_day_after_delivery_is_day_one(run, login, today, refundable):
    """11월 28일에 받았다. 다음 날이 1일째이므로 14일째는 12월 12일이다. 시계가 아니라 세션의 오늘로 센다."""
    got, _ = run("calc_refund", {"order_id": "20261125-0317", "reason": CHANGE}, login(today=today))
    assert got["refundable"] is refundable


def test_others_order_looks_like_a_missing_one(run, login, person):
    for name in ("calc_refund", "request_refund"):
        asked = person()
        same = [run(name, {"order_id": i, "reason": CHANGE}, approve=asked) for i in (OTHERS, "20261204-9999")]
        assert same[0] == same[1] and same[0][1] == "not_found" and asked.asked == []
        assert run(name, {"order_id": MINE, "reason": CHANGE}, login(None), asked)[1] == "login"


def test_only_the_write_tool_opens_for_writing(run, monkeypatch, person, tmp_path):
    """읽기 도구가 쓸 수 있는 연결을 쥐고 있지 않으면, 실수로도 바꾸지 못한다."""
    opened, real = [], shop.connect_rw
    monkeypatch.setattr(shop, "connect_rw", lambda *a, **k: opened.append(1) or real(*a, **k))
    run("get_order", {"order_id": MINE})
    run("list_orders", ALL)
    run("calc_refund", {"order_id": MINE, "reason": CHANGE})
    assert opened == []
    run("request_refund", {"order_id": MINE, "reason": CHANGE}, approve=person())
    assert opened
    with pytest.raises(Exception):
        real(tmp_path / "none.db")
    assert not (tmp_path / "none.db").exists()
