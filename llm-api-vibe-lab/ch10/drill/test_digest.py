from datetime import date

import pytest

import shop
from ch10.digest import NEED_LOGIN, NO_ORDERS, digest
from tools import Session


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "shop.db"
    shop.reset_db(path)
    return path


def test_recent_orders(db):
    lines = digest(Session("C-1001", date(2026, 12, 9), db_path=db), limit=2).splitlines()
    assert lines[0] == "20261203-1188 · 배송 준비 중"
    assert lines[-1].startswith("외 ")


def test_no_orders(db):
    assert digest(Session("C-0000", date(2026, 12, 9), db_path=db)) == NO_ORDERS


def test_login(db):
    assert digest(Session(None, date(2026, 12, 9), db_path=db)) == NEED_LOGIN
