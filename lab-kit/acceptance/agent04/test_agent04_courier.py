"""약속 25-3: 보내기 전에 조회하고, 보낸 뒤에 다시 조회한다. 모르면 모른다고 한다."""
import pytest

NEAT = "20261128-3305"
WHEN = {"order_id": NEAT, "day": "2026-12-10", "slot": "오전"}


@pytest.fixture
def returned(shop):
    assert shop.use("create_return", order_id=NEAT, reason="단순 변심")[0] is None
    return shop


def courier(booking="정상", script="정상"):
    from agent.courier import Courier
    return Courier(script, booking=booking)


@pytest.mark.parametrize("booking, first, second, left", [
    ("정상", None, None, 1), ("요청 유실", "unknown", "unknown", 0), ("답만 유실", None, None, 1), ("접수됨이라 하고 없음", "unknown", "unknown", 0), ("늦게 반영", "unknown", None, 1)])
def test_twice(returned, booking, first, second, left):
    """같은 예약을 두 번 불러도 택배사에는 많아야 한 건이고, 우리 표는 택배사와 같다."""
    c = courier(booking)
    for want in (first, second):
        error, got = returned.use("book_pickup", courier=c, **WHEN)
        assert error == want
        assert error or (got["status"], got["day"], got["slot"]) == ("예약됨", "2026-12-10", "오전")
        assert ("pickups" in returned.tables()) is (error is None)
    assert len(c.bookings) == left


def test_answers_lost_then_known(returned):
    """답을 받지 못했지만 조회하니 있었다. 한 번만 보낸다."""
    c = courier("답만 유실")
    error, got = returned.use("book_pickup", courier=c, **WHEN)
    assert error is None and got["already"] is False and len(c.sent) == 1
    assert returned.use("book_pickup", courier=c, **WHEN)[1]["already"] is True and len(c.sent) == 1


@pytest.mark.parametrize("script", ["응답 없음", "고장"])
def test_nothing_is_sent_when_the_first_look_fails(returned, script):
    c = courier(script=script)
    assert returned.use("book_pickup", courier=c, **WHEN)[0] == "unavailable"
    assert c.sent == [] and "pickups" not in returned.tables()


def test_a_reservation_made_before_wins(returned):
    """지난번에 답을 받지 못한 예약이 다른 시간으로 남아 있다. 새로 보내지 않고 그것을 알린다."""
    c = courier("늦게 반영")
    assert returned.use("book_pickup", courier=c, **WHEN)[0] == "unknown"
    error, got = returned.use("book_pickup", courier=c, **WHEN | {"slot": "오후", "day": "2026-12-11"})
    assert error is None and (got["day"], got["slot"], got["already"]) == ("2026-12-10", "오전", True) and len(c.sent) == 1


def test_rules_come_before_the_courier(shop):
    c = courier()
    assert shop.use("book_pickup", courier=c, **WHEN)[0] == "not_filed"
    assert shop.use("create_return", order_id=NEAT, reason="단순 변심")[0] is None
    error, text = shop.use("book_pickup", courier=c, **WHEN | {"slot": "오후"})
    assert error == "no_slot" and "2026-12-11 오전" in text and c.sent == []


def test_our_row_is_lost_but_the_courier_has_it(returned):
    """택배사에는 있는데 우리 표에 남지 않았다. 안 되었다고 하지 않는다."""
    returned.sql("CREATE TRIGGER gone AFTER INSERT ON pickups BEGIN DELETE FROM pickups WHERE rowid = NEW.rowid; END")
    c = courier()
    assert returned.use("book_pickup", courier=c, **WHEN)[0] == "unknown"
    returned.sql("DROP TRIGGER gone")
    assert returned.use("book_pickup", courier=c, **WHEN)[0] is None and len(c.sent) == 1


def test_one_courier_for_one_attempt(target, monkeypatch, tmp_path):
    """작업 하나의 여러 턴은 같은 택배사와 이야기한다. 다음 시도는 새 택배사다."""
    from agent import scenario
    from agent.task_run import run_tasks
    real, seen = target.answer, []
    monkeypatch.setattr(target, "answer", lambda request: seen.append(request.courier) or real(request))
    [t05] = [s for s in scenario.load() if s.id == "t05"]
    run_tasks(target, [t05], repeats=2, out_dir=tmp_path / "out")
    turns = len(t05.customer.script) + 1
    assert len(seen) == turns * 2 and len({id(c) for c in seen[:turns]}) == 1 and seen[0] is not seen[-1]
