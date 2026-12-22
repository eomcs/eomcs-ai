"""3장 인수 테스트: 대화 기록(약속 파일 3-1, 3-2). API를 부르지 않는다."""
import json
import subprocess
from pathlib import Path

import pytest
from anthropic.types import TextBlock, ThinkingBlock

import config
from conversation import Conversation

SYSTEM = "너는 상담 도우미다."
THINKING = {"type": "thinking", "thinking": "", "signature": "sig_fake"}


def text(value: str) -> dict:
    return {"type": "text", "text": value}


def answered(*questions: str) -> Conversation:
    """질문마다 사고 블록과 글 블록으로 답한 대화."""
    conversation = Conversation(SYSTEM)
    for question in questions:
        conversation.add_turn(question, [THINKING, text(f"{question}의 답")])
    return conversation


def without_none(block: dict) -> dict:
    """SDK의 블록을 바꿀 때 값이 없는 칸을 null로 적었는지는 따지지 않는다."""
    return {k: v for k, v in block.items() if v is not None}


# ── 설정 ──────────────────────────────────────────────────────
def test_config_names_and_gitignore():
    assert config.MAX_TURNS >= 1 and config.CHAT_MAX_CALLS >= 1
    assert config.CHAT_DIR == config.HERE / "chats"
    done = subprocess.run(["git", "check-ignore", "-q", "chats/20261222-101500-a3f9.json"], cwd=Path(config.HERE))
    assert done.returncode == 0, "저장한 대화가 Git에 올라간다. .gitignore에 chats/를 넣는다"


# ── 새 대화 ────────────────────────────────────────────────────
def test_new_conversation_is_empty():
    conversation = Conversation(SYSTEM)
    assert (conversation.system, conversation.messages, conversation.turns) == (SYSTEM, [], 0)


def test_conversations_do_not_share_history():
    """기본값으로 목록 하나를 함께 쓰면 다른 고객의 대화가 섞인다."""
    first, second = Conversation(SYSTEM), Conversation(SYSTEM)
    first.add_turn("제 주문번호는 O-5001이에요.", [text("네.")])
    assert second.messages == [] and second.turns == 0
    assert Conversation(SYSTEM).messages == []


def test_ids_differ_even_in_the_same_moment():
    assert len({Conversation(SYSTEM).id for _ in range(20)}) == 20


# ── 보낼 목록과 기록 ────────────────────────────────────────────
def test_request_does_not_change_history():
    conversation = answered("하나")
    before = json.dumps(conversation.messages)
    request = conversation.request("둘")
    assert request == [*conversation.messages, {"role": "user", "content": "둘"}]
    request.append({"role": "user", "content": "받은 쪽이 더한 것"})
    assert json.dumps(conversation.messages) == before


def test_add_turn_appends_question_and_answer():
    conversation = answered("하나", "둘")
    assert [m["role"] for m in conversation.messages] == ["user", "assistant", "user", "assistant"]
    assert conversation.messages[2] == {"role": "user", "content": "둘"}
    assert conversation.turns == 2


def test_blocks_are_kept_whole():
    """글만 뽑지 않는다. 내용이 빈 사고 블록도, 처음 보는 종류의 블록도 차례 그대로 둔다."""
    tool = {"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": "O-5001"}}
    conversation = Conversation(SYSTEM)
    conversation.add_turn("질문", [THINKING, text("확인하겠습니다."), tool])
    assert conversation.messages[1]["content"] == [THINKING, text("확인하겠습니다."), tool]


def test_sdk_blocks_become_plain_data():
    conversation = Conversation(SYSTEM)
    conversation.add_turn("질문", [ThinkingBlock(**THINKING), TextBlock(type="text", text="답")])
    content = json.loads(json.dumps(conversation.messages))[1]["content"]  # 저장할 수 있는 값이다
    assert [without_none(block) for block in content] == [THINKING, text("답")]


def test_stopped_turn_keeps_only_what_was_shown():
    conversation = answered("하나")
    conversation.add_stopped_turn("둘", "반품은 받으신")
    assert conversation.messages[2:] == [{"role": "user", "content": "둘"},
                                         {"role": "assistant", "content": [text("반품은 받으신")]}]


@pytest.mark.parametrize("shown", ["", "  \n"])
def test_stopped_turn_without_text_is_not_added(shown):
    """빈 답을 넣으면 답 없는 질문이나 빈 블록이 남아 다음 요청이 어긋난다."""
    conversation = answered("하나")
    conversation.add_stopped_turn("둘", shown)
    assert len(conversation.messages) == 2


# ── 저장과 불러오기 ─────────────────────────────────────────────
def test_save_and_load_give_the_same_conversation(tmp_path):
    conversation = answered("하나", "둘")
    path = conversation.save(tmp_path / "없던 폴더")
    assert path == tmp_path / "없던 폴더" / f"{conversation.id}.json"
    loaded = Conversation.load(path, SYSTEM)
    assert (loaded.id, loaded.system, loaded.messages) == (conversation.id, SYSTEM, conversation.messages)


def test_saved_file_is_readable_json(tmp_path):
    conversation = answered("한글 질문")
    data = json.loads(conversation.save(tmp_path).read_text(encoding="utf-8"))
    assert (data["id"], data["system"], data["messages"]) == (conversation.id, SYSTEM, conversation.messages)


def test_saving_again_overwrites_the_same_file(tmp_path):
    conversation = answered("하나")
    first = conversation.save(tmp_path)
    conversation.add_turn("둘", [text("둘의 답")])
    assert conversation.save(tmp_path) == first and len(list(tmp_path.iterdir())) == 1
    assert Conversation.load(first, SYSTEM).turns == 2


def test_load_with_a_changed_system_prompt_drops_all_thinking(tmp_path):
    """사고 블록의 서명은 앞부분(시스템 프롬프트)에 묶여 있다. 앞부분이 바뀌면 모두 뺀다."""
    conversation = answered("하나", "둘")
    conversation.add_turn("셋", [{"type": "redacted_thinking", "data": "가린 사고"}, text("셋의 답")])
    path = conversation.save(tmp_path)
    before = path.read_bytes()
    loaded = Conversation.load(path, "고친 시스템 프롬프트")
    assert loaded.system == "고친 시스템 프롬프트"
    assert [m["content"] for m in loaded.messages[1::2]] == [[text("하나의 답")], [text("둘의 답")], [text("셋의 답")]]
    assert [m["content"] for m in loaded.messages[::2]] == ["하나", "둘", "셋"]
    assert path.read_bytes() == before
