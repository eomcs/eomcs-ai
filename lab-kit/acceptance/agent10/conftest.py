"""에이전트 10장 인수 테스트의 준비물. 약속(31-1~31-7)에 있는 이름만 부른다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다. npx와 공개 서버는 쓰지 않는다. 같은 모양으로 답하는 서버를 여기에서 만든다.
"""
import pytest
from agent10_help import Files, Talk


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"INDEX_DIR": "index", "EMBED_LOG_PATH": "embed-calls.jsonl", "EVAL_LOG_PATH": "eval-calls.jsonl", "LOG_PATH": "calls.jsonl", "CHECKPOINT_PATH": "checkpoints.db",
                         "MEMORY_PATH": "memory.db", "CHAT_DIR": "chats", "NOTICES_DIR": "notices"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    for name, value in {"MAX_CALLS_PER_RUN": 5000, "RAG_FIND": "always", "NOTICES": "v1", "MCP_SHOP": "direct", "MCP_SECONDS": 20.0, "SEEK": "more", "SEEK_LIMIT": 4}.items():
        monkeypatch.setattr(config, name, value)
    return tmp_path


INDEXES, TARGETS = {}, {}        # 색인을 만드는 데 몇 초가 들어 한 번만 만들고 나누어 쓴다


@pytest.fixture
def made(monkeypatch):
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


@pytest.fixture(autouse=True)
def files(monkeypatch, tmp_path):
    """공개된 파일 시스템 서버의 대역과 공지 저장소. 지문도 이 대역의 것으로 고정한다."""
    import config
    from agent import notices
    files = Files(tmp_path / "notices")
    monkeypatch.setattr(config, "MCP_PINS", tmp_path / "pins.json")
    monkeypatch.setattr(notices, "server", files.server)
    files.pin()
    return files


@pytest.fixture
def talk(made, tmp_path):
    return Talk(made("agent-v9"), tmp_path)
