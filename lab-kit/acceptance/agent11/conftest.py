"""에이전트 11장 인수 테스트의 준비물. 약속(32-1~32-6)에 있는 이름만 부른다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다. 모델은 정해 둔 대로 답하는 가짜다.
"""
import pytest
from agent11_help import Desk


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"LOG_PATH": "calls.jsonl", "INBOX_DIR": "inbox", "CHECKPOINT_PATH": "checkpoints.db", "MEMORY_PATH": "memory.db", "CHAT_DIR": "chats"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 5000)
    return tmp_path


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)
