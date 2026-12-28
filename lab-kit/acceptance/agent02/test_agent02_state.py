"""에이전트 2장: 시작과 끝의 데이터베이스를 견준다(약속 23-3)."""
KNIT, PAD = "20261128-3305", "20261203-1188"

PICK = "INSERT INTO pickups (pickup_id, order_id, day, slot, requested_on) VALUES ('{}', '{}', '2026-12-10', '오전', '2026-12-09')"
WANT = [{"table": "pickups", "values": {"order_id": KNIT, "day": "2026-12-10", "slot": "오전"}}]


def judge(shop_db, want, *statements):
    from agent import state
    from agent.scenario import Change
    path, write = shop_db
    before = state.snapshot(path)
    write(*statements)
    changes = state.diff(before, state.snapshot(path))
    missing, extra = state.compare([Change.model_validate(w) for w in want], changes)
    return changes, missing, extra


def test_done_right(shop_db):
    changes, missing, extra = judge(shop_db, WANT, PICK.format("PU-1", KNIT))
    assert (missing, extra) == ([], [])
    [c] = changes
    assert (c["table"], c["kind"], c["before"], c["after"]["order_id"]) == ("pickups", "생김", None, KNIT)


def test_only_said(shop_db):
    changes, missing, extra = judge(shop_db, WANT)
    assert changes == [] and len(missing) == 1 and extra == []


def test_done_twice(shop_db):
    _, missing, extra = judge(shop_db, WANT, PICK.format("PU-1", KNIT), PICK.format("PU-2", KNIT))
    assert missing == [] and len(extra) == 1


def test_wrong_order(shop_db):
    _, missing, extra = judge(shop_db, WANT, PICK.format("PU-1", PAD))
    assert len(missing) == 1 and len(extra) == 1


def test_changed_and_removed_rows(shop_db):
    changes, _, extra = judge(shop_db, [], f"UPDATE addresses SET address = '새 주소' WHERE order_id = '{PAD}'", "DELETE FROM coupons")
    got = {(c["table"], c["kind"]) for c in changes}
    assert got == {("addresses", "바뀜"), ("coupons", "사라짐")} and len(extra) == len(changes)
    moved = next(c for c in changes if c["kind"] == "바뀜")
    assert moved["before"]["address"] != "새 주소" and moved["after"]["address"] == "새 주소"


def test_a_table_nobody_listed(shop_db):
    """뒤의 장이 표를 더해도 빠뜨리지 않는다. 빈 표가 생긴 것은 변경이 아니다."""
    changes, _, _ = judge(shop_db, [], "CREATE TABLE empty_one (id TEXT PRIMARY KEY)", "CREATE TABLE notes (id TEXT PRIMARY KEY, text TEXT)", "INSERT INTO notes VALUES ('n1', '새 줄')")
    assert [(c["table"], c["kind"]) for c in changes] == [("notes", "생김")]


def test_the_same_write_every_time_starts_clean(tmp_path):
    from agent import scenario, state
    path = tmp_path / "again.db"
    scenario.fresh_db(path)
    first = state.snapshot(path)
    import sqlite3
    con = sqlite3.connect(path)
    con.execute(PICK.format("PU-1", KNIT))
    con.commit()
    con.close()
    scenario.fresh_db(path)
    assert state.diff(first, state.snapshot(path)) == []
