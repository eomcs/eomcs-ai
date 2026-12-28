"""에이전트 3장 인수 테스트의 준비물. 도구는 모두 agent.kit.tools_for()가 돌려준 등록부로 부른다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다.
"""
import json
import sqlite3
from contextlib import closing
from datetime import date

import pytest

TODAY = date(2026, 12, 9)


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"RUNS_DIR": "runs", "FAKE_RUNS_DIR": "fake-runs", "PATHS_DIR": "paths", "TASK_RUNS_DIR": "task-runs", "FAKE_TASK_RUNS_DIR": "task-fake",
                         "INDEX_DIR": "index", "EMBED_LOG_PATH": "embed-calls.jsonl", "EVAL_LOG_PATH": "eval-calls.jsonl", "LOG_PATH": "calls.jsonl"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    for name, value in {"TASK_REPEATS": 3, "TASK_RETRIES": 1, "TASK_MAX_CALLS": 16, "TASK_BUDGET_KRW": 40.0, "TASK_SECONDS": 300.0, "MAX_CALLS_PER_RUN": 5000, "RAG_FIND": "always"}.items():
        monkeypatch.setattr(config, name, value)
    return tmp_path


class Shop:
    """시작 상태의 가게. use()로 도구를 부르고, changes()로 무엇이 바뀌었는지 본다."""

    def __init__(self, path) -> None:
        from agent import scenario, state
        self.path, self.state = path, state
        scenario.fresh_db(path)
        self.before = state.snapshot(path)
        self.asked = []                     # 확인 화면이 물은 것

    def session(self, who="C-1001", role=None):
        from tools import Session
        return Session(who, TODAY, db_path=self.path, role=role or ("판매자" if (who or "").startswith("SL-") else "고객"))

    def use(self, name, who="C-1001", *, role=None, approve=True, courier=None, **given):
        """도구를 한 번 부른다. (오류의 종류나 None, 돌려준 것)을 준다. 오류면 돌려준 것은 글이다."""
        from agent.kit import tools_for
        session = self.session(who, role)

        def ask(pending):
            self.asked.append(pending)
            return approve(pending) if callable(approve) else approve
        run = tools_for(session.role, courier).run(name, given, "toolu_1", session, None if approve is None else ask)
        assert run.block["type"] == "tool_result" and run.block["tool_use_id"] == "toolu_1"
        error = run.record["error"]
        assert bool(run.block.get("is_error")) is (error is not None)
        return error, run.block["content"] if error else json.loads(run.block["content"])

    def changes(self):
        return self.state.diff(self.before, self.state.snapshot(self.path))

    def tables(self):
        return sorted(c["table"] for c in self.changes())

    def sql(self, *statements):
        with closing(sqlite3.connect(self.path)) as con, con:
            for s in statements:
                con.execute(s)


@pytest.fixture
def shop(tmp_path):
    return Shop(tmp_path / "shop.db")


@pytest.fixture
def plain_shop(shop):
    """앞 과정의 데이터(shop.sql)만 든 가게. 문항 평가가 쓰는 것이다."""
    import shop as data
    data.reset_db(shop.path)
    shop.before = shop.state.snapshot(shop.path)
    return shop


@pytest.fixture
def lines():
    return lambda path: [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
