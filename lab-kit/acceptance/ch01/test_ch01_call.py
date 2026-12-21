"""1장 인수 테스트: call()과 CallResult(약속 파일 1-2, 1-3)."""
import dataclasses

import anthropic
import pytest

import config
import llm

THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}


def text(value: str) -> dict:
    return {"type": "text", "text": value}


# ── 답은 블록의 종류로 고른다 ────────────────────────────────────
def test_answer_is_chosen_by_block_type(api):
    """사고 블록이 먼저 와도 글을 찾는다. content[0].text로 꺼내면 실패한다."""
    api.say(content=[THINKING, text("파란색")])
    assert llm.call("하늘은 무슨 색?").text == "파란색"


def test_all_text_blocks_are_joined(api):
    api.say(content=[text("14일 "), THINKING, text("안에")])
    assert llm.call("반품 기한은?").text == "14일 안에"


def test_original_message_is_kept(api):
    """3장부터 블록 목록이 통째로 필요하다."""
    api.say(content=[THINKING, text("답")])
    assert [block.type for block in llm.call("질문").message.content] == ["thinking", "text"]


# ── 종료 이유부터 읽는다 ────────────────────────────────────────
@pytest.mark.parametrize("stop_reason, status, usable", [
    ("end_turn", "ok", True),
    ("stop_sequence", "ok", True),
    ("max_tokens", "truncated", False),
    ("model_context_window_exceeded", "truncated", False),
    ("refusal", "refused", False),
    ("tool_use", "tool_use", False),
    ("pause_turn", "paused", False),
])
def test_stop_reason_decides_status(api, stop_reason, status, usable):
    api.say("글이 있어도", stop_reason)
    result = llm.call("질문")
    assert (result.stop_reason, result.status, result.usable) == (stop_reason, status, usable)
    assert result.text == "글이 있어도"  # 쓸 수 없는 답이어도 받은 글은 버리지 않는다


def test_new_stop_reason_is_unknown_and_not_usable(api):
    """처음 보는 종료 이유를 정상으로 여기지 않는다."""
    api.say("글", "brand_new_reason")
    result = llm.call("질문")
    assert result.status == "unknown" and not result.usable


@pytest.mark.parametrize("content", [[], [THINKING], [text("")], [text(" \n ")]])
def test_empty_answer_is_not_usable(api, content):
    """끝까지 답했다고 해도 보여 줄 글이 없으면 쓰지 않는다."""
    api.say(content=content)
    result = llm.call("질문")
    assert result.status == "ok" and not result.usable


# ── 토큰과 비용 ────────────────────────────────────────────────
def test_cost_uses_price_table_and_counts_thinking_once(api, monkeypatch):
    monkeypatch.setitem(config.PRICES, "test-model", {"input": 3.0, "output": 15.0, "cache_read": 0.1})
    api.say("답", usage={"input_tokens": 1000, "output_tokens": 200, "output_tokens_details": {"thinking_tokens": 150}})
    result = llm.call("질문", model="test-model")
    assert (result.input_tokens, result.output_tokens, result.thinking_tokens) == (1000, 200, 150)
    assert result.cost_usd == pytest.approx(0.006)  # (1000 × 3 + 200 × 15) ÷ 100만. 사고 토큰은 출력에 이미 들어 있다
    assert result.cost_krw == pytest.approx(0.006 * config.USD_TO_KRW)


def test_unknown_thinking_tokens_are_none_not_zero(api):
    api.say("답", usage={"input_tokens": 10, "output_tokens": 5})
    assert llm.call("질문").thinking_tokens is None


def test_cost_usd_can_be_checked_by_hand(monkeypatch):
    monkeypatch.setitem(config.PRICES, "test-model", {"input": 0.1, "output": 0.5, "cache_read": 0.1})
    assert llm.cost_usd("test-model", 1000, 200) == pytest.approx(0.0002)


def test_result_has_request_id_and_time(api):
    result = llm.call("질문")
    assert result.request_id == "req_fake" and result.model == config.MODEL and result.elapsed >= 0


def test_result_cannot_be_changed(api):
    with pytest.raises(dataclasses.FrozenInstanceError):
        llm.call("질문").text = "고친 답"


# ── 보낸 요청 ──────────────────────────────────────────────────
def test_string_becomes_one_user_message(api):
    llm.call("안녕")
    sent = api.requests[0]
    assert sent["messages"] == [{"role": "user", "content": "안녕"}]
    assert (sent["model"], sent["max_tokens"]) == (config.MODEL, config.MAX_TOKENS)
    assert "system" not in sent and not sent.get("stream")


def test_messages_system_and_params_are_sent_as_given(api):
    messages = [{"role": "user", "content": "하나"}, {"role": "assistant", "content": "둘"},
                {"role": "user", "content": "셋"}]
    llm.call(messages, system="너는 상담원이다", max_tokens=100, output_config={"effort": "low"})
    sent = api.requests[0]
    assert (sent["messages"], sent["system"], sent["max_tokens"]) == (messages, "너는 상담원이다", 100)
    assert sent["output_config"] == {"effort": "low"} and "purpose" not in sent


# ── 보내기 전에 막는다 ──────────────────────────────────────────
@pytest.mark.parametrize("options", [
    {"stream": True},
    {"extra_body": {"max_tokens": 99999}},
    {"model": "claude-없는-모델"},
    {"max_tokens": 0},
    {"max_tokens": config.MAX_TOKENS_LIMIT + 1},
], ids=["stream", "extra_body", "단가 없는 모델", "max_tokens 0", "max_tokens 한도 초과"])
def test_wrong_request_is_stopped_before_sending(api, options):
    with pytest.raises(ValueError):
        llm.call("질문", **options)
    assert api.requests == []


LIMIT_PROGRAM = """
import os, pathlib
import anthropic, config, llm
config.LOG_PATH = pathlib.Path(os.environ["LAB_ACCEPTANCE_TMP"]) / "limit.jsonl"
config.MAX_CALLS_PER_RUN = 2
for _ in range(3):
    try:
        llm.call("질문")
        print("답")
    except llm.CallLimitError:
        print("한도")
    except anthropic.BadRequestError:
        print("400")
"""


def test_call_limit_stops_before_sending(api, run_python):
    done = run_python(LIMIT_PROGRAM)
    assert done.stdout.split() == ["답", "답", "한도"], done.stderr
    assert len(api.requests) == 2


def test_failed_calls_count_toward_limit(api, run_python):
    """실패한 호출을 세지 않으면, 실패를 되풀이하는 버그가 한도에 걸리지 않는다."""
    api.fail(400, "invalid_request_error")
    done = run_python(LIMIT_PROGRAM)
    assert done.stdout.split() == ["400", "답", "한도"], done.stderr
    assert len(api.requests) == 2


# ── API 오류는 그대로 던진다 ─────────────────────────────────────
def test_api_error_is_raised_as_is(api):
    api.fail(400, "invalid_request_error")
    with pytest.raises(anthropic.BadRequestError):
        llm.call("질문")


def test_connection_error_is_raised_as_is(api):
    api.drop(times=10)
    with pytest.raises(anthropic.APIConnectionError):
        llm.call("질문")
