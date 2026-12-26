"""5장 인수 테스트: 도구 왕복이 든 대화의 기록(약속 파일 5-2)."""
from conversation import Conversation

NOTE = "[앱 알림] 오늘은 2026-12-09(수)이다."
STEPS = [
    {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "sig_1"},
                                      {"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": "20261203-1188"}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "{}"}]}]
ANSWER = [{"type": "thinking", "thinking": "", "signature": "sig_2"}, {"type": "text", "text": "배송 준비 중입니다."}]


def used_tool() -> Conversation:
    talk = Conversation("규칙")
    talk.add_turn("언제 와요?", ANSWER, STEPS, [NOTE])
    return talk


def test_request_puts_the_note_after_the_question():
    """앱 알림은 고객의 글에 섞지 않는다. 섞으면 고객도 같은 모양으로 지시를 흉내 낼 수 있다."""
    talk = Conversation("규칙")
    assert talk.request("언제 와요?", [NOTE]) == [{"role": "user", "content": "언제 와요?"}, {"role": "system", "content": NOTE}]
    assert talk.request("언제 와요?") == [{"role": "user", "content": "언제 와요?"}] and talk.messages == []


def test_turn_is_kept_as_it_was_sent():
    talk = used_tool()
    assert [m["role"] for m in talk.messages] == ["user", "system", "assistant", "user", "assistant"]
    assert talk.messages[2:4] == STEPS and talk.messages[4]["content"] == ANSWER
    assert talk.request("고마워요")[:5] == talk.messages


def test_turns_counts_questions():
    """도구 결과도 role이 user다. 메시지의 역할로만 세면 도구를 쓴 턴이 둘이 된다."""
    talk = used_tool()
    talk.add_turn("고마워요", [{"type": "text", "text": "네."}])
    assert talk.turns == 2


def test_stopped_turn_keeps_only_what_was_shown():
    talk = Conversation("규칙")
    talk.add_stopped_turn("언제 와요?", "확인해 ", [NOTE])
    assert [m["role"] for m in talk.messages] == ["user", "system", "assistant"]
    assert talk.messages[-1]["content"] == [{"type": "text", "text": "확인해 "}]
    talk.add_stopped_turn("또요?", " ", [NOTE])
    assert talk.turns == 1


def test_saved_tool_turn_comes_back(tmp_path):
    path = used_tool().save(tmp_path)
    assert Conversation.load(path, "규칙").messages == used_tool().messages
    changed = Conversation.load(path, "바뀐 규칙").messages
    kinds = [[b["type"] for b in m["content"]] for m in changed if isinstance(m["content"], list)]
    assert kinds == [["tool_use"], ["tool_result"], ["text"]]  # 사고 블록만 빠지고 짝은 남는다
