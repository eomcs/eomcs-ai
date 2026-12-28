"""에이전트 6장 인수 테스트의 준비물. 약속(27-2~27-5)에 있는 이름만 부른다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다.
"""
import pytest
from agent06_help import NEW, OLD, Talk


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"RUNS_DIR": "runs", "FAKE_RUNS_DIR": "fake-runs", "PATHS_DIR": "paths", "TASK_RUNS_DIR": "task-runs", "FAKE_TASK_RUNS_DIR": "task-fake",
                         "INDEX_DIR": "index", "EMBED_LOG_PATH": "embed-calls.jsonl", "EVAL_LOG_PATH": "eval-calls.jsonl", "LOG_PATH": "calls.jsonl"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    for name, value in {"TASK_REPEATS": 3, "TASK_RETRIES": 1, "TASK_MAX_CALLS": 16, "TASK_BUDGET_KRW": 40.0, "TASK_SECONDS": 300.0, "MAX_CALLS_PER_RUN": 5000, "RAG_FIND": "always"}.items():
        monkeypatch.setattr(config, name, value)
    return tmp_path


INDEXES, TARGETS = {}, {}        # 색인을 만드는 데 몇 초가 들어 한 번만 만들고 나누어 쓴다. 문서도 가짜 임베딩도 같다


@pytest.fixture
def made(monkeypatch):
    """이름으로 도우미를 만든다. 바꿔 끼운 것은 테스트마다 되돌린다."""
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
def new(made, tmp_path):
    return Talk(made(NEW), tmp_path / "new.db")


@pytest.fixture
def pair(made, tmp_path):
    """(직접 구현, 그래프). 둘은 아무것도 나누어 쓰지 않는다."""
    def make(booking=""):
        return tuple(Talk(made(name), tmp_path / f"{name}.db", booking) for name in (OLD, NEW))
    return make
