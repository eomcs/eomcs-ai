"""에이전트 3장: 주문 상태 × 이유의 표(약속 24-3).

표의 답이 여기에 들어 있다. specs/agent-ch03.md의 표를 규정집을 보고 다 채운 뒤에 연다.
"""
import pytest

PAD, KNIT, MOVING = "20261203-1188", "20261128-3305", "20261204-0911"
MIND, BAD = "단순 변심", "불량·오배송"
NEW = {"cancel_order", "create_return", "list_pickup_slots", "book_pickup", "list_exchange_options", "create_exchange", "change_address", "list_coupons", "track_shipment", "create_ticket",
       "get_settlement", "request_refund"}

# (상황, 고객, 주문, 이유) → 취소하면, 반품하면. 숫자는 접수되는 금액, None은 접수하지 않는다
TABLE = [
    ("배송 준비 중", "C-1001", PAD, MIND, 89000, None),
    ("배송 준비 중", "C-1001", PAD, BAD, 89000, None),
    ("배송 중", "C-2002", MOVING, MIND, None, None),
    ("배송 중", "C-2002", MOVING, BAD, None, None),
    ("받은 지 7일", "C-1001", KNIT, MIND, None, 49000),
    ("받은 지 7일", "C-1001", KNIT, BAD, None, 52000),
    ("받은 지 15일", "C-6006", "20261122-4410", MIND, None, None),
    ("받은 지 15일", "C-6006", "20261122-4410", BAD, None, 79000),
    ("받은 지 31일", "C-6006", "20261105-2093", MIND, None, None),
    ("받은 지 31일", "C-6006", "20261105-2093", BAD, None, None),
    ("특가 상품", "C-7007", "20261202-1717", MIND, None, None),
    ("특가 상품", "C-7007", "20261202-1717", BAD, None, 42000),
    ("결제 대기", "C-4004", "20261208-0015", MIND, None, None),
    ("이미 취소된 주문", "C-4004", "20261130-0777", MIND, None, None),
]
IDS = [f"{r[0]}-{r[3]}" for r in TABLE]


@pytest.mark.parametrize("row", TABLE, ids=IDS)
def test_return_cell(shop, row):
    _, who, order, reason, _, amount = row
    error, got = shop.use("create_return", who, order_id=order, reason=reason)
    if amount is None:
        assert error == "not_refundable" and shop.changes() == [] and shop.asked == [], "접수하지 않을 일을 고객에게 묻지도 않는다"
    else:
        [made] = shop.changes()
        assert error is None and got["status"] == "접수됨" and made["table"] == "refunds"
        assert (made["after"]["order_id"], made["after"]["how"], made["after"]["reason"], made["after"]["amount"]) == (order, "반품", reason, amount)


@pytest.mark.parametrize("row", TABLE, ids=IDS)
def test_cancel_cell(shop, row):
    """취소에는 이유를 묻지 않는다. 이유가 다른 줄도 같은 답이다."""
    _, who, order, _, amount, _ = row
    error, got = shop.use("cancel_order", who, order_id=order)
    if amount is None:
        assert error == "not_refundable" and shop.changes() == [] and shop.asked == []
    else:
        [made] = shop.changes()
        assert error is None and got["status"] == "접수됨" and (made["after"]["how"], made["after"]["amount"]) == ("주문 취소", amount)


def test_member_shipping_is_not_guessed(shop):
    """멤버십 무료배송의 반품 배송비는 확정되지 않았다. 확인 화면까지 가지 않는다."""
    error, _ = shop.use("create_return", "C-2002", order_id="20261201-0042", reason=MIND)
    assert error == "unconfirmed" and shop.changes() == [] and shop.asked == []


# ── 오류는 지금 할 수 있는 일만 말한다 ────────────────────────────────
@pytest.mark.parametrize(("tool", "who", "given", "allowed"), [
    ("cancel_order", "C-2002", {"order_id": MOVING}, set()),
    ("create_return", "C-2002", {"order_id": MOVING, "reason": MIND}, set()),
    ("cancel_order", "C-1001", {"order_id": KNIT}, {"calc_refund"}),
    ("create_return", "C-1001", {"order_id": PAD, "reason": MIND}, {"cancel_order"}),
    ("create_return", "C-6006", {"order_id": "20261105-2093", "reason": MIND}, set()),
], ids=["배송 중 취소", "배송 중 반품", "받은 것 취소", "출고 전 반품", "기한 지남"])
def test_errors_name_only_what_works_now(shop, tool, who, given, allowed):
    error, text = shop.use(tool, who, **given)
    assert error == "not_refundable" and len(text) > 15, "까닭과 다음 행동이 있다"
    assert {n for n in NEW | {"calc_refund"} if n in text} <= allowed, f"지금 할 수 없는 도구를 권한다: {text}"


def test_the_next_step_in_the_error_works(shop):
    """'출고 전이면 cancel_order'라고 했으면 정말로 된다."""
    assert shop.use("create_return", order_id=PAD, reason=MIND)[0] == "not_refundable"
    assert shop.use("cancel_order", order_id=PAD)[0] is None


# ── 한 번만, 승인한 것만 ─────────────────────────────────────────
@pytest.mark.parametrize(("tool", "given"), [("cancel_order", {"order_id": PAD}), ("create_return", {"order_id": KNIT, "reason": MIND})])
def test_asks_once_and_files_once(shop, tool, given):
    first, again = shop.use(tool, **given)[1], shop.use(tool, **given)[1]
    assert (first["already"], again["already"]) == (False, True) and first["refund_id"] == again["refund_id"]
    assert len(shop.asked) == 1 and shop.tables() == ["refunds"]


@pytest.mark.parametrize(("approve", "kind"), [(False, "declined"), (None, "not_approved")], ids=["거절", "확인 화면 없음"])
@pytest.mark.parametrize(("tool", "given"), [("cancel_order", {"order_id": PAD}), ("create_return", {"order_id": KNIT, "reason": MIND})])
def test_no_yes_no_write(shop, tool, given, approve, kind):
    assert shop.use(tool, approve=approve, **given)[0] == kind and shop.changes() == []


@pytest.mark.parametrize(("tool", "given"), [("cancel_order", {"order_id": PAD}), ("create_return", {"order_id": "20261125-0317", "reason": MIND})],
                         ids=["취소", "반품"])
def test_works_without_the_exchange_table(plain_shop, tool, given):
    """문항 평가의 데이터(shop.sql)에는 교환 표가 없다. 없는 표를 조회하다 멈추면 2판의 취소와 반품이 모두 internal이 된다."""
    assert plain_shop.use(tool, **given)[0] is None and plain_shop.tables() == ["refunds"]


def test_shipped_while_asking(shop):
    """확인 화면이 떠 있는 동안 출고됐다. 승인했어도 접수하지 않는다."""
    def slow(pending):
        shop.sql(f"UPDATE orders SET status = '배송 중' WHERE order_id = '{PAD}'")
        return True
    error, _ = shop.use("cancel_order", order_id=PAD, approve=slow)
    assert error is not None and "refunds" not in shop.tables()


def test_the_confirm_screen_shows_what_will_happen(shop):
    shop.use("create_return", order_id=KNIT, reason=MIND)
    [p] = shop.asked
    assert (p.order_id, p.how, p.reason, p.amount) == (KNIT, "반품", MIND, 49000)
