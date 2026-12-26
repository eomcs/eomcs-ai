"""7장 인수 테스트: 호출 기록과 저장한 대화에 사진을 남기지 않기(약속 파일 7-4)."""
import base64
import hashlib
import json

import pytest

import attachments
import llm
from attachments import load
from conversation import Conversation

ANSWER = [{"type": "text", "text": "네."}]


@pytest.fixture
def asked(photo, warranty):
    """첨부가 둘 든 질문의 내용과 그 첨부들."""
    items = [load(photo()), load(warranty)]
    return attachments.content("이거 뭐예요?", items), items


def test_log_keeps_size_and_fingerprint_only(api, log, asked):
    blocks, items = asked
    messages = [{"role": "user", "content": blocks}]
    llm.call(messages)
    list(llm.stream(messages))
    for a in items:
        assert base64.b64encode(a.data).decode()[:200] not in log.raw()
    assert len(log.raw()) < 20_000
    for line, request in zip(log(), api.requests, strict=True):
        kept = [b for b in line["messages"][0]["content"] if "source" in b]
        for block, a in zip(kept, items, strict=True):
            assert (block["source"]["bytes"], block["source"]["sha256"]) == (len(a.data), hashlib.sha256(a.data).hexdigest())
        assert line["messages"][0]["content"][-1]["text"] == "이거 뭐예요?"
        sent = [b["source"]["data"] for b in request["messages"][0]["content"] if "source" in b]
        assert [base64.b64decode(d) for d in sent] == [a.data for a in items]  # 보내는 요청은 그대로다


def test_saved_conversation_has_no_photo_inside(asked, tmp_path):
    blocks, items = asked
    talk = Conversation("규칙")
    talk.add_turn(blocks, ANSWER)
    path = talk.save(tmp_path / "chats")
    assert "base64" not in path.read_text(encoding="utf-8") and path.stat().st_size < 5_000
    stored = [p.read_bytes() for p in (tmp_path / "chats" / "media").iterdir()]
    assert sorted(stored) == sorted(a.data for a in items)
    assert Conversation.load(path, "규칙").messages == talk.messages  # 되돌리면 처음 보낸 그대로다


@pytest.mark.parametrize("damage", [lambda p: p.unlink(), lambda p: p.write_bytes(b"other")], ids=["없어짐", "바뀜"])
def test_conversation_with_a_lost_photo_is_not_opened(asked, tmp_path, damage):
    talk = Conversation("규칙")
    talk.add_turn(asked[0], ANSWER)
    path = talk.save(tmp_path / "chats")
    damage(next(iter((tmp_path / "chats" / "media").iterdir())))
    with pytest.raises(Exception):
        Conversation.load(path, "규칙")


def test_question_with_a_photo_is_a_question(asked):
    """도구 결과도 첨부가 든 질문도 role이 user인 블록의 목록이다."""
    talk = Conversation("규칙")
    assert (talk.turns, talk.attached) == (0, 0)
    result = [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}]
    call = [{"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {}}]
    talk.add_turn(asked[0], ANSWER, [{"role": "assistant", "content": call}, {"role": "user", "content": result}])
    talk.add_turn("고마워요", ANSWER)
    assert (talk.turns, talk.attached) == (2, 2)
