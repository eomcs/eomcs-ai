"""에이전트 5장 인수 테스트의 준비물. 약속(26-2~26-7)에 있는 이름만 부른다. 고치지 않는다.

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
    """한 도우미와 여러 턴을 이야기한다. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, shop, courier=None) -> None:
        import config
        from agent import gates
        from agent.courier import Courier
        from conversation import Conversation
        self.shop, self.courier, self.target, self.asked = shop, courier or Courier(), target, []
        self.conversation, self.api = Conversation(gates.system(config.RAG_FIND)), None

    def say(self, text, *steps, who="C-1001", role="고객", approve=True, attachments=(), raw_first=False):
        """steps는 모델이 차례로 할 일: 글, (도구, 입력), 값을 얻는 호출의 답({…}). raw_first면 첫째는 fakes가 만든 응답이고 그대로 넘긴다."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)

        def ask(pending):
            self.asked.append(pending)
            return approve(pending) if callable(approve) else approve
        raw, rest = (steps[:1], steps[1:]) if raw_first else ((), steps or ("부르면 안 되는 호출",))
        self.api = fakes.FakeAPI(*raw, *map(one, rest))
        self.target.client = self.api.client()
        answer = self.target.answer(Request(text, [], list(attachments), who, TODAY, "Asia/Seoul", self.shop.path, conversation=self.conversation, approve=ask, courier=self.courier, role=role))
        self.calls = len(self.api.requests)
        return answer

    def sent(self, n=-1):
        """n째 요청의 본문. 적지 않으면 마지막."""
        return json.loads(self.api.requests[n].content)


INDEXES, TARGETS = {}, {}        # 색인을 만드는 데 몇 초가 들어 한 번만 만들고 나누어 쓴다. 문서도 가짜 임베딩도 같다


@pytest.fixture
def made(monkeypatch):
    """이름으로 도우미를 만든다. 바꿔 끼운 것은 테스트마다 되돌린다. 남겨 두면 뒤에 도는 다른 장의 테스트가 실패한다."""
    from rag import index
    from targets import make_target
    build = index.build

    def once(name, *rest, **more):
        if name not in INDEXES:
            INDEXES[name] = build(name, *rest, **more)
        return INDEXES[name]

    def make(name):
        if name not in TARGETS:
            TARGETS[name] = make_target(name, fake=True)
        return TARGETS[name]
    monkeypatch.setattr(index, "build", once)
    return make


@pytest.fixture
def talk(made, shop):
    return Talk(made("agent-v4-mixed"), shop)


@pytest.fixture
def talk_to(made, shop):
    return lambda name, courier=None: Talk(made(name), shop, courier)
