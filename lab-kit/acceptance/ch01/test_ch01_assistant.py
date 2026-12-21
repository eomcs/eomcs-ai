"""1장 인수 테스트: 질문 하나에 답하는 도우미(약속 파일 1-6). 5장에서 여러 턴 도우미로 바뀌면 은퇴한다."""
import pytest

import assistant
import llm


def test_ask_sends_system_prompt_and_returns_result(api, log):
    api.say("안녕하세요")
    result = assistant.ask("안녕하세요?")
    assert isinstance(result, llm.CallResult) and result.text == "안녕하세요"
    assert api.requests[0]["system"] == assistant.SYSTEM and assistant.SYSTEM.strip()
    assert log()[0]["purpose"] == f"assistant-{assistant.VERSION}"  # 나중에 버전마다 비용을 나눠 본다


def test_usable_answer_is_shown(api):
    api.say("환불은 돈을 돌려받는 것입니다.")
    assert assistant.reply_text(assistant.ask("환불이 뭐예요?")) == "환불은 돈을 돌려받는 것입니다."


@pytest.mark.parametrize("text, stop_reason", [
    ("반품은 받은 날부터", "max_tokens"), ("그건", "refusal"), ("음", "brand_new_reason"), ("", "end_turn")])
def test_unusable_answer_becomes_notice(api, text, stop_reason):
    """잘린 답·거부·빈 답은 고객에게 그대로 보이지 않는다."""
    api.say(text, stop_reason)
    shown = assistant.reply_text(assistant.ask("반품 기한은요?"))
    assert "고객센터" in shown and (not text or not shown.startswith(text))


def test_program_answers_one_question(api, run_python):
    api.say("하루마켓 상담 도우미입니다.")
    done = run_python(file="assistant.py", args=["안녕하세요?"], env={"LAB_LOG_TEXT": "0"})
    assert done.returncode == 0 and "하루마켓 상담 도우미입니다." in done.stdout, done.stderr


def test_program_hides_truncated_answer(api, run_python):
    api.say("반품은 받은 날부터", "max_tokens")
    done = run_python(file="assistant.py", args=["반품 기한은요?"], env={"LAB_LOG_TEXT": "0"})
    assert "반품은 받은 날부터" not in done.stdout and "고객센터" in done.stdout
