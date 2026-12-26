"""8장 인수 테스트: 비용 폭주 막기(약속 파일 8-5)."""
from datetime import date

import pytest

import config
from limits import Gate

TODAY, TOMORROW = date(2026, 12, 31), date(2027, 1, 1)


@pytest.fixture(autouse=True)
def small(monkeypatch):
    monkeypatch.setattr(config, "MAX_QUESTION_CHARS", 20)
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_DAY", 2)
    monkeypatch.setattr(config, "DAILY_BUDGET_KRW", 100)
    monkeypatch.setattr(config, "TURN_BUDGET_KRW", 30)


@pytest.fixture(params=["파일", "메모리"])
def gate(request, tmp_path):
    return Gate(tmp_path / "usage" if request.param == "파일" else None)


def test_long_question(gate):
    assert gate.check("C-1001", "가" * 20, TODAY) is None
    assert gate.check("C-1001", "가" * 21, TODAY) and gate.check("C-1001", "짧은 질문", TODAY) is None


def test_one_customer_does_not_block_the_others(gate):
    gate.record("C-1001", 1, TODAY, complete=True)
    assert gate.check("C-1001", "질문", TODAY) is None
    gate.record("C-1001", 1, TODAY, complete=True)
    assert gate.check("C-1001", "질문", TODAY)
    assert gate.check("C-2002", "질문", TODAY) is None and gate.check(None, "질문", TODAY) is None


def test_anonymous_customers_share_one_count(gate):
    gate.record(None, 1, TODAY, complete=True)
    gate.record(None, 1, TODAY, complete=True)
    assert gate.check(None, "질문", TODAY) and gate.check("C-1001", "질문", TODAY) is None


def test_budget_blocks_everyone(gate):
    gate.record("C-1001", 99.5, TODAY, complete=True)
    assert gate.check("C-2002", "질문", TODAY) is None
    gate.record("C-1001", 0.5, TODAY, complete=True)
    notice = gate.check("C-2002", "질문", TODAY)
    assert notice and "100" not in notice and "예산" not in notice  # 고객에게 우리 사정을 알리지 않는다


def test_unknown_cost_is_not_zero(gate):
    gate.record("C-1", 0, TODAY, complete=False)       # 30원으로 센다
    gate.record("C-2", 0, TODAY, complete=False)       # 60원
    gate.record("C-3", 39, TODAY, complete=False)      # 39원이 더 크다. 99원
    assert gate.check("C-9", "질문", TODAY) is None
    gate.record("C-4", 0, TODAY, complete=False)
    assert gate.check("C-9", "질문", TODAY)


def test_check_does_not_count(gate):
    for _ in range(5):
        assert gate.check("C-1001", "질문", TODAY) is None


def test_new_day_starts_from_zero(gate):
    for _ in range(2):
        gate.record("C-1001", 60, TODAY, complete=True)
    assert gate.check("C-1001", "질문", TODAY) and gate.check("C-1001", "질문", TOMORROW) is None


def test_restart_does_not_reset(tmp_path):
    folder = tmp_path / "없던" / "usage"
    for _ in range(2):
        Gate(folder).record("C-1001", 1, TODAY, complete=True)
    assert Gate(folder).check("C-1001", "질문", TODAY)
    assert Gate(None).check("C-1001", "질문", TODAY) is None


def test_limits_are_read_when_checked(gate, monkeypatch):
    gate.record("C-1001", 1, TODAY, complete=True)
    monkeypatch.setattr(config, "MAX_QUESTIONS_PER_DAY", 1)
    assert gate.check("C-1001", "질문", TODAY)
