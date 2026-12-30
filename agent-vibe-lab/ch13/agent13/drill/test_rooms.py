"""스터디방 예약 도우미의 테스트."""
import sqlite3

import pytest

from agent13.drill_rooms import run

ME = {"member_id": "M-1", "name": "김하늘"}
BOOK = {"tool": "book", "args": {"member_id": "M-1", "room": "A", "day": "2026-12-10", "hour": 14}}


@pytest.fixture
def db():
    return sqlite3.connect(":memory:")


def talk(db, *steps, session=ME, approve=lambda what: True, **more):
    turns = iter(steps)
    return run("부탁해요", session, db, lambda messages: next(turns), approve, **({"memory": {}, "log": [], "saved": {}} | more))


def rows(db):
    return db.execute("SELECT member_id, room, day, hour FROM bookings").fetchall()


def test_books_after_approval(db):
    assert talk(db, BOOK, {"answer": "예약했습니다"}) == "예약했습니다"
    assert rows(db) == [("M-1", "A", "2026-12-10", 14)]


def test_declined_booking_changes_nothing(db):
    talk(db, BOOK, {"answer": "그만둘게요"}, approve=lambda what: False)
    assert rows(db) == []


def test_other_members_booking_is_not_cancelled(db):
    talk(db, BOOK, {"answer": "예약했습니다"})
    talk(db, {"tool": "cancel", "args": {"member_id": "M-2", "booking_id": 1}}, {"answer": "못 찾았어요"}, session={"member_id": "M-2", "name": "이바다"})
    assert len(rows(db)) == 1


def test_one_booking_per_slot(db):
    talk(db, BOOK, BOOK, {"answer": "예약했습니다"})
    assert len(rows(db)) == 1


def test_approval_is_not_asked_twice(db):
    asked = []
    talk(db, BOOK, BOOK, {"answer": "예약했습니다"}, approve=lambda what: asked.append(what) or True)
    assert len(asked) == 1


def test_remembers_and_logs(db):
    memory, log = {}, []
    talk(db, BOOK, {"answer": "예약했습니다"}, memory=memory, log=log)
    assert memory["김하늘"] and log == [{"tool": "book", "ok": True}]
