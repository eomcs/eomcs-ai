"""1장 인수 테스트: 설정, 데이터베이스, 저장소의 모양(약속 파일 1-1, 1-5)."""
import re
import sqlite3
import subprocess
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

import config
import shop

ROOT = Path(config.HERE).resolve()


# ── 설정 ──────────────────────────────────────────────────────
def test_model_and_prices_are_in_config():
    assert config.MODEL in config.PRICES
    for model, price in config.PRICES.items():
        assert price["input"] > 0 and price["output"] > 0, model
    date.fromisoformat(config.PRICES_CHECKED_ON)  # 단가를 공식 가격표에서 확인한 날. YYYY-MM-DD
    assert config.USD_TO_KRW > 0


def test_limits_are_set():
    assert 1 <= config.MAX_TOKENS <= config.MAX_TOKENS_LIMIT
    assert config.HERE.samefile(ROOT) and config.LOG_PATH.name == "calls.jsonl"


def test_settings_follow_environment(run_python):
    done = run_python("import config; print(config.MODEL, config.LOG_TEXT, config.MAX_CALLS_PER_RUN > 0, "
                      "config.LOG_PATH.relative_to(config.HERE).as_posix())",
                      env={"LAB_MODEL": "claude-다른-모델", "LAB_LOG_TEXT": "0"})
    assert done.stdout.split() == ["claude-다른-모델", "False", "True", "logs/calls.jsonl"], done.stderr


def test_model_names_are_only_in_config():
    """모델 이름이 흩어지면 모델을 바꿀 때 한두 곳을 빠뜨린다. 가짜 응답을 만드는 fakes.py는 뺀다."""
    found = [f"{path.name}:{n}" for path in sorted(ROOT.glob("*.py")) if path.name not in ("config.py", "fakes.py")
             for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1)
             if re.search(r"""["']claude-""", line)]
    assert found == []


# ── 저장소 ────────────────────────────────────────────────────
@pytest.mark.parametrize("name", [".env", "logs/calls.jsonl", "data/shop.db"])
def test_secrets_and_logs_are_ignored_by_git(name):
    assert subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0


def test_sdk_version_is_pinned():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"""["']anthropic==\d""", text) and (ROOT / "uv.lock").is_file()


def test_live_marker_is_excluded_by_default(run_python):
    """live 표시가 있는 테스트는 평소에 돌지 않는다."""
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert re.search(r"""markers\s*=\s*\[[^\]]*["']live""", text) and "not live" in text


# ── 하루마켓 데이터베이스 ────────────────────────────────────────
@pytest.fixture
def database():
    """data/shop.db를 처음 상태로 만든다. 있던 파일은 끝난 뒤 되돌려 놓는다."""
    before = shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None
    shop.reset_db()
    yield shop.DB_PATH
    if before is None:
        shop.DB_PATH.unlink(missing_ok=True)
    else:
        shop.DB_PATH.write_bytes(before)


def test_reset_db_makes_the_first_state(database):
    with closing(sqlite3.connect(database)) as con, con:
        con.execute("DELETE FROM shipments")
    shop.reset_db()
    with closing(shop.connect()) as con:
        assert con.execute("SELECT name FROM customers WHERE customer_id = 'C-1001'").fetchone()["name"] == "김하늘"
        assert con.execute("SELECT count(*) AS n FROM shipments").fetchone()["n"] > 0


def test_connect_is_read_only(database):
    with closing(shop.connect()) as con, pytest.raises(sqlite3.OperationalError):
        con.execute("DELETE FROM customers")


def test_reset_db_keeps_old_file_when_sql_is_missing(database, monkeypatch):
    """새로 만들 자료가 없으면 있던 것을 지우기 전에 멈춘다."""
    monkeypatch.setattr(shop, "SQL_PATH", shop.DATA_DIR / "없는-파일.sql")
    with pytest.raises(FileNotFoundError):
        shop.reset_db()
    assert database.exists()
