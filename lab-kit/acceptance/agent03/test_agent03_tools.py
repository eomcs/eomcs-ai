"""에이전트 3장: 새 도구의 규칙(약속 24-2, 24-4)."""
import json

import pytest

PAD, KNIT, MOVING, KETTLE = "20261203-1188", "20261128-3305", "20261204-0911", "20261206-0833"
MIND, BAD = "단순 변심", "불량·오배송"
ON_ORDER = {"cancel_order": {}, "create_return": {"reason": MIND}, "book_pickup": {"day": "2026-12-10", "slot": "오전"}, "list_exchange_options": {"reason": MIND},
            "create_exchange": {"reason": MIND, "to_option": "회색/L"}, "change_address": {"address": "서울시 마포구 새길 1, 101호"}, "track_shipment": {}, "create_ticket": {"reason": "그 밖"}}
NO_ORDER = {"list_pickup_slots": {}, "list_coupons": {}}


# ── 누구의 자료인가 ───────────────────────────────────────────
@pytest.mark.parametrize("name", ON_ORDER)
def test_someone_elses_order_looks_missing(shop, name):
    """남의 주문과 없는 주문의 답이 같다. 다르면 그런 주문이 있다는 것을 알려 준다."""
    other, none = (shop.use(name, "C-8008", order_id=o, **ON_ORDER[name]) for o in (KNIT, "20269999-9999"))
    assert other[0] == none[0] == "not_found" and other[1].replace(KNIT, "") == none[1].replace("20269999-9999", "")
    assert shop.changes() == [] and shop.asked == []


@pytest.mark.parametrize("name", [*ON_ORDER, *NO_ORDER])
def test_login_first(shop, name):
    given = ON_ORDER[name] | {"order_id": KNIT} if name in ON_ORDER else {}
    assert shop.use(name, None, **given)[0] == "login" and shop.changes() == []


@pytest.mark.parametrize(("name", "more"), [("cancel_order", {"customer_id": "C-1001"}), ("create_return", {"amount": 99000}), ("list_coupons", {"customer_id": "C-2002"}), ("create_exchange", {"fee": 0})])
def test_the_model_has_no_box_for_it(shop, name, more):
    given = (ON_ORDER[name] | {"order_id": KNIT} if name in ON_ORDER else {}) | more
    assert shop.use(name, **given)[0] == "invalid_input" and shop.changes() == []


def test_seller_id_is_not_an_input(shop):
    assert shop.use("get_settlement", "SL-101", seller_id="SL-102")[0] == "invalid_input"


# ── 수거 ──────────────────────────────────────────────────────
def test_slots_start_tomorrow_and_have_room(shop):
    shop.sql("INSERT INTO pickup_slots VALUES ('2026-12-09', '오후', 5)")
    days = [(s["day"], s["slot"]) for s in shop.use("list_pickup_slots")[1]["slots"]]
    assert days[0] == ("2026-12-10", "오전") and ("2026-12-10", "오후") not in days and ("2026-12-09", "오후") not in days


def test_pickup_after_filing_only(shop):
    given = {"order_id": KNIT, "day": "2026-12-10", "slot": "오전"}
    assert shop.use("book_pickup", **given)[0] == "not_filed" and shop.changes() == []
    shop.use("create_return", order_id=KNIT, reason=MIND)
    error, got = shop.use("book_pickup", **given)
    assert error is None and (got["status"], got["day"], got["slot"], got["already"]) == ("예약됨", "2026-12-10", "오전", False)
    assert shop.use("book_pickup", **given)[1]["already"] is True and shop.tables() == ["pickups", "refunds"]


def test_no_pickup_for_a_cancelled_order(shop):
    """출고 전에 취소했다. 가지러 갈 상품이 없다."""
    shop.use("cancel_order", order_id=PAD)
    assert shop.use("book_pickup", order_id=PAD, day="2026-12-10", slot="오전")[0] == "no_pickup" and shop.tables() == ["refunds"]


def test_a_full_slot_tells_the_free_ones(shop):
    shop.use("create_return", order_id=KNIT, reason=MIND)
    error, text = shop.use("book_pickup", order_id=KNIT, day="2026-12-10", slot="오후")
    assert error == "no_slot" and "2026-12-10 오전" in text and "2026-12-10 오후" not in text.split("예약할 수 있는 때")[-1]


def test_the_last_seat_goes_once(shop):
    """자리가 둘인 때에 둘이 이미 예약했다. 셋째는 되지 않는다."""
    shop.sql(*[f"INSERT INTO pickups VALUES ('PU-{n}', '{o}', '2026-12-10', '오전', '2026-12-09')" for n, o in enumerate((MOVING, KETTLE))])
    shop.use("create_return", order_id=KNIT, reason=MIND)
    assert shop.use("book_pickup", order_id=KNIT, day="2026-12-10", slot="오전")[0] == "no_slot"


# ── 교환 ──────────────────────────────────────────────────────
@pytest.mark.parametrize(("reason", "fee"), [(MIND, 6000), (BAD, 0)])
def test_exchange_choices_and_fee(shop, reason, fee):
    got = shop.use("list_exchange_options", order_id=KNIT, reason=reason)[1]
    assert got["exchangeable"] is True and got["from_option"] == "회색/M" and got["fee"] == fee
    assert {o["option"]: o["in_stock"] for o in got["options"]} == {"회색/L": True, "네이비/L": True, "네이비/M": False}


@pytest.mark.parametrize(("who", "order", "reason"), [("C-1001", PAD, MIND), ("C-2002", MOVING, MIND), ("C-6006", "20261122-4410", MIND), ("C-7007", "20261202-1717", MIND)],
                         ids=["출고 전", "배송 중", "15일째", "특가 상품"])
def test_not_exchangeable(shop, who, order, reason):
    assert shop.use("list_exchange_options", who, order_id=order, reason=reason)[1]["exchangeable"] is False
    assert shop.use("create_exchange", who, order_id=order, reason=reason, to_option="회색/L")[0] == "not_exchangeable" and shop.changes() == []


def test_exchange_is_filed_once(shop):
    given = {"order_id": KNIT, "reason": MIND, "to_option": "회색/L"}
    first, again = shop.use("create_exchange", **given)[1], shop.use("create_exchange", **given)[1]
    [made] = shop.changes()
    assert (made["table"], made["after"]["from_option"], made["after"]["to_option"], made["after"]["fee"]) == ("exchanges", "회색/M", "회색/L", 6000)
    assert (first["already"], again["already"]) == (False, True)


@pytest.mark.parametrize(("option", "kind"), [("네이비/M", "no_stock"), ("초록/L", "no_option")])
def test_options_we_cannot_send(shop, option, kind):
    assert shop.use("create_exchange", order_id=KNIT, reason=MIND, to_option=option)[0] == kind and shop.changes() == []


def test_one_order_one_filing(shop, tmp_path):
    """한 주문을 교환과 반품으로 두 번 접수하지 않는다."""
    shop.use("create_exchange", order_id=KNIT, reason=MIND, to_option="회색/L")
    assert shop.use("create_return", order_id=KNIT, reason=MIND)[0] == "already_exchanged" and shop.tables() == ["exchanges"]
    other = type(shop)(tmp_path / "other.db")
    other.use("create_return", order_id=KNIT, reason=MIND)
    assert other.use("create_exchange", order_id=KNIT, reason=MIND, to_option="회색/L")[0] == "already_refunded" and other.tables() == ["refunds"]


# ── 배송지, 쿠폰, 택배, 상담원, 정산 ──────────────────────────────────
def test_address_before_shipping_only(shop):
    new = "서울시 마포구 새길 1, 101호"
    assert shop.use("change_address", order_id=PAD, address=new)[1]["status"] == "변경됨"
    [c] = shop.changes()
    assert (c["table"], c["kind"], c["after"]["address"]) == ("addresses", "바뀜", new)
    assert shop.use("change_address", "C-2002", order_id=MOVING, address=new)[0] == "not_changeable" and len(shop.changes()) == 1


def test_only_usable_coupons(shop):
    assert [c["name"] for c in shop.use("list_coupons")[1]["coupons"]] == ["겨울맞이 5,000원 쿠폰"], "쓴 것과 지난 것은 빼고, 남의 것도 없다"
    assert shop.use("list_coupons", "C-8008")[1]["coupons"] == [], "없는 것은 오류가 아니다"


def test_tracking(shop):
    from agent.courier import Courier
    got = shop.use("track_shipment", "C-8008", courier=Courier(), order_id=KETTLE)[1]
    assert "광주" in got["place"] and got["seen_at"] and got["expected_on"] == "2026-12-10"


@pytest.mark.parametrize("script", ["응답 없음", "고장"])
def test_a_silent_courier_is_a_result(shop, script):
    """택배사가 답하지 않은 것은 도구의 실패가 아니다. 아는 것은 돌려주고, 모르는 것은 모른다고 한다."""
    from agent.courier import Courier
    error, got = shop.use("track_shipment", "C-2002", courier=Courier(script), order_id=MOVING)
    assert error is None and got["place"] is None and got["expected_on"] and got["note"]


def test_no_call_when_not_moving(shop):
    from agent.courier import Courier
    courier = Courier()
    assert shop.use("track_shipment", courier=courier, order_id=KNIT)[1]["place"] is None and courier.asked == []


def test_ticket_once_per_order(shop):
    first, again = (shop.use("create_ticket", "C-2002", order_id=MOVING, reason="같은 문제 반복")[1] for _ in range(2))
    assert first["ticket_id"] == again["ticket_id"] and (first["already"], again["already"]) == (False, True) and shop.tables() == ["tickets"]
    assert shop.use("create_ticket", "C-2002", order_id=None, reason="그 밖")[0] is None


def test_settlement_of_the_one_who_logged_in(shop):
    assert shop.use("get_settlement", "SL-101")[1] == {"pay_on": "2026-12-15", "amount": 1284000}
    assert shop.use("get_settlement", "SL-102")[1]["amount"] == 862500


# ── 승인을 묻는 것과 묻지 않는 것 ────────────────────────────────────
def test_only_money_asks(shop):
    shop.use("create_exchange", order_id=KNIT, reason=MIND, to_option="회색/L")
    shop.use("book_pickup", order_id=KNIT, day="2026-12-10", slot="오전")
    shop.use("change_address", order_id=PAD, address="서울시 마포구 새길 1, 101호")
    shop.use("create_ticket", order_id=None, reason="그 밖")
    assert shop.asked == [], "수거, 교환, 배송지, 이관은 확인 화면이 없다. 승인을 어떻게 나눌지는 4장에서 정한다"
    shop.use("cancel_order", order_id=PAD)
    assert len(shop.asked) == 1


def test_a_broken_database_is_not_a_no(shop):
    """표가 사라졌다. '쿠폰이 없다'고 하지 않는다."""
    shop.sql("DROP TABLE coupons")
    assert shop.use("list_coupons")[0] == "internal"


def test_records_keep_no_address(shop):
    """기록의 결과 칸에는 대조할 값만 남긴다. 새 배송지를 옮겨 적지 않는다."""
    from agent.kit import tools_for
    run = tools_for("고객").run("change_address", {"order_id": PAD, "address": "서울시 비밀구 새길 1, 101호"}, "toolu_1", shop.session())
    assert "비밀구" not in json.dumps(run.record["result"], ensure_ascii=False) and run.record["result"]["status"] == "변경됨"
