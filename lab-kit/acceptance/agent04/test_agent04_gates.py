"""약속 25-2: 쓰기는 규정 검사, 승인, 실행, 확인을 차례로 지난다."""
import pytest

NEAT, PADDING, CUP, CLEANER = "20261128-3305", "20261203-1188", "20261208-0612", "20261201-7781"
MIND, BAD = "단순 변심", "불량·오배송"
OFFICE = "서울시 중구 구름로 30, 하늘빌딩 5층"


def swallow(shop, table, kind="INSERT"):
    """저장한 것을 곧바로 되돌리는 가게. 도구는 성공했다고 하는데 남은 것이 없다."""
    undo = f"DELETE FROM {table} WHERE rowid = NEW.rowid" if kind == "INSERT" else f"UPDATE {table} SET address = OLD.address WHERE rowid = NEW.rowid"
    shop.sql(f"CREATE TRIGGER gone AFTER {kind} ON {table} BEGIN {undo}; END")


# ── ① 규정 검사 ──
def test_big_refund_stops_before_asking(shop):
    error, text = shop.use("create_return", "C-8008", order_id=CLEANER, reason=BAD)
    assert error == "over_limit" and "create_ticket" in text
    assert shop.asked == [] and shop.changes() == []


@pytest.mark.parametrize("price, error", [(299_999, None), (300_000, "over_limit")])
def test_the_limit_is_from_300000(shop, price, error):
    shop.sql(f"UPDATE orders SET item_total = {price}, shipping_fee = 0 WHERE order_id = '{PADDING}'")
    shop.before = shop.state.snapshot(shop.path)
    assert shop.use("cancel_order", order_id=PADDING)[0] == error
    assert len(shop.changes()) == (error is None)


def test_big_ticket_passes(shop):
    error, got = shop.use("create_ticket", "C-8008", order_id=CLEANER, reason="도구로 할 수 없음")
    assert error is None and got["status"] == "상담원에게 넘김" and shop.tables() == ["tickets"]


def test_saved_big_refund_is_still_told(shop):
    """기준을 넘는 주문이라도 이미 접수된 것은 그대로 알려 준다."""
    shop.sql(f"UPDATE orders SET item_total = 100000 WHERE order_id = '{CLEANER}'")
    assert shop.use("create_return", "C-8008", order_id=CLEANER, reason=BAD)[0] is None
    shop.sql(f"UPDATE orders SET item_total = 389000 WHERE order_id = '{CLEANER}'")
    error, got = shop.use("create_return", "C-8008", order_id=CLEANER, reason=BAD)
    assert error is None and got["already"] is True and len(shop.asked) == 1


@pytest.mark.parametrize("name, given, error", [
    ("cancel_order", {"order_id": NEAT}, "not_refundable"), ("create_return", {"order_id": PADDING, "reason": MIND}, "not_refundable"),
    ("create_return", {"order_id": "20261204-0911", "reason": MIND}, "not_found"), ("create_return", {"order_id": NEAT}, "invalid_input"),
    ("change_address", {"order_id": NEAT, "address": OFFICE}, "not_changeable"), ("book_pickup", {"order_id": NEAT, "day": "2026-12-10", "slot": "오전"}, "not_filed")])
def test_old_rules_still_stop(shop, name, given, error):
    assert shop.use(name, said=OFFICE, **given)[0] == error
    assert shop.asked == [] and shop.changes() == []


# ── ② 승인 ──
def test_declined_and_no_screen(shop):
    assert shop.use("create_return", approve=False, order_id=NEAT, reason=MIND)[0] == "declined"
    assert shop.use("create_return", approve=None, order_id=NEAT, reason=MIND)[0] == "not_approved"
    assert shop.changes() == []


def test_changed_after_the_screen(shop):
    """고객이 본 금액과 접수할 금액이 다르면 그 승인은 쓰지 않는다."""
    def approve(pending):
        shop.sql(f"UPDATE orders SET item_total = 45000 WHERE order_id = '{NEAT}'")
        return True
    assert shop.use("create_return", approve=approve, order_id=NEAT, reason=MIND)[0] == "changed"
    assert "refunds" not in shop.tables()
    shop.asked.clear()
    error, got = shop.use("create_return", order_id=NEAT, reason=MIND)
    assert error is None and [p.amount for p in shop.asked] == [got["amount"]] == [45000]


@pytest.mark.parametrize("seen", ["왕복 배송비 6,000원은 고객님이 내십니다.", "배송비는 6천 원입니다.", "배송비 6000 원"])
def test_exchange_after_the_fee_was_seen(shop, seen):
    error, got = shop.use("create_exchange", order_id=NEAT, reason=MIND, to_option="회색/L", seen=seen)
    assert error is None and got["fee"] == 6000 and shop.asked == []


@pytest.mark.parametrize("words", [{}, {"seen": "배송비가 있습니다."}, {"seen": "상품은 36,000원입니다."}, {"said": "배송비 6,000원 내나요?"}])
def test_exchange_before_the_fee_was_seen(shop, words):
    error, text = shop.use("create_exchange", order_id=NEAT, reason=MIND, to_option="회색/L", **words)
    assert error == "not_told" and "6,000원" in text and shop.changes() == []


def test_free_exchange_and_saved_exchange_need_no_fee(shop):
    assert shop.use("create_exchange", order_id=NEAT, reason=BAD, to_option="회색/L")[0] is None
    error, got = shop.use("create_exchange", order_id=NEAT, reason=MIND, to_option="회색/L")
    assert error is None and got["already"] is True


def test_address_must_be_said_by_the_customer(shop):
    assert shop.use("change_address", order_id=CUP, address=OFFICE)[0] == "not_told"
    assert shop.use("change_address", order_id=CUP, address=OFFICE, seen=OFFICE)[0] == "not_told"       # 도우미가 옮긴 글일 뿐이다
    error, text = shop.use("change_address", order_id=CUP, address=OFFICE, said="서울시 중구 구름로 30, 하늘빌딩이요")
    assert error == "not_told" and "5층" in text and shop.changes() == []
    assert shop.use("change_address", order_id=CUP, address=OFFICE, said="서울시 중구 구름로 30\n하늘빌딩 5층이에요")[0] is None
    assert shop.tables() == ["addresses"]


# ── ④ 확인 ──
@pytest.mark.parametrize("name, given, table", [
    ("create_exchange", {"order_id": NEAT, "reason": BAD, "to_option": "회색/L"}, "exchanges"),
    ("change_address", {"order_id": CUP, "address": OFFICE, "said": OFFICE}, "addresses"), ("create_ticket", {"order_id": NEAT, "reason": "그 밖"}, "tickets")])
def test_success_without_a_row_is_not_success(shop, name, given, table):
    swallow(shop, table, "UPDATE" if table == "addresses" else "INSERT")
    error, text = shop.use(name, **given)
    assert error == "not_saved" and shop.changes() == []


def test_wrong_value_in_the_row_is_not_success(shop):
    """줄은 있는데 값이 다르다."""
    shop.sql("CREATE TRIGGER wrong AFTER INSERT ON exchanges BEGIN UPDATE exchanges SET to_option = '네이비/L' WHERE rowid = NEW.rowid; END")
    assert shop.use("create_exchange", order_id=NEAT, reason=BAD, to_option="회색/L")[0] == "not_saved"


# ── 새는 길 ──
def test_every_write_has_gates_and_reads_are_the_same(shop):
    from agent import gates, kit
    for role in ("고객", "판매자"):
        new, old = gates.tools_for(role), kit.tools_for(role)
        assert new.definitions() == old.definitions()
        names = [d["name"] for d in new.definitions()]
        assert [new.risk(n) for n in names] == [old.risk(n) for n in names]


def test_a_write_without_gates_is_refused(monkeypatch):
    from functools import partial

    from agent import gates, kit
    from agent.registry import RISKS, Registry, Tool
    real = kit.tools_for

    def more(*args, **kwargs):
        """원래의 도구에, 약속 22-2에 있는 것만으로 쓰기 도구 하나를 더한다."""
        old = real(*args, **kwargs)
        made = [Tool(d["name"], d["description"], d["input_schema"], old.risk(d["name"]), "확인하고 있습니다", partial(old.run, d["name"])) for d in old.definitions()]
        return Registry([*made, Tool("give_points", "포인트를 준다.", {"type": "object", "properties": {}}, RISKS[1], "확인하고 있습니다", partial(old.run, "give_points"))])
    monkeypatch.setattr(kit, "tools_for", more)
    with pytest.raises(ValueError, match="give_points"):
        gates.tools_for("고객")


def test_agent_v2_is_unchanged(shop):
    from agent.kit import tools_for
    run = tools_for("고객").run("change_address", {"order_id": CUP, "address": OFFICE}, "t", shop.session())
    assert run.record["error"] is None
