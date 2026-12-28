"""에이전트 4장 인수 테스트의 준비물. 도구는 모두 agent.gates.tools_for()가 돌려준 등록부로 부른다. 고치지 않는다.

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

    def use(self, name, who="C-1001", *, role=None, approve=True, courier=None, said="", seen="", **given):
        """도구를 한 번 부른다. (오류의 종류나 None, 돌려준 것)을 준다. 오류면 돌려준 것은 글이다."""
        from agent.gates import tools_for
        session = self.session(who, role)

        def ask(pending):
            self.asked.append(pending)
            return approve(pending) if callable(approve) else approve
        run = tools_for(session.role, courier, said=said, seen=seen).run(name, given, "toolu_1", session, None if approve is None else ask)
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


class Talk:
    """agent-v3과 여러 턴을 이야기한다. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, shop, courier=None) -> None:
        import config
        from agent import gates
        from agent.courier import Courier
        from conversation import Conversation
        self.shop, self.courier, self.target = shop, courier or Courier(), target
        self.conversation, self.api = Conversation(gates.system(config.RAG_FIND)), None

    def say(self, text, *steps, who="C-1001", approve=True):
        """steps는 모델이 차례로 할 일: 글, (도구, 입력), (도구, 입력, 먼저 한 말), 또는 fakes의 응답 그대로."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, str):
                return fakes.streamed(step)
            return step if isinstance(step[0], int) else fakes.tool_streamed(step[0], step[1], text=step[2] if len(step) > 2 else "")
        self.api = fakes.FakeAPI(*map(one, steps))
        self.target.client = self.api.client()
        return self.target.answer(Request(text, [], [], who, TODAY, "Asia/Seoul", self.shop.path, conversation=self.conversation,
                                          approve=approve if callable(approve) else (lambda pending: approve), courier=self.courier))

    def sent(self):
        """마지막 요청의 본문."""
        return json.loads(self.api.requests[-1].content)


@pytest.fixture(scope="session")
def target():
    """색인을 만드는 데 몇 초가 든다. 한 번만 만들고, 대화와 가게는 테스트마다 새로 만든다."""
    from targets import make_target
    return make_target("agent-v3", fake=True)


@pytest.fixture
def talk(target, shop):
    return Talk(target, shop)


@pytest.fixture
def talk_with(target, shop):
    return lambda courier: Talk(target, shop, courier)
