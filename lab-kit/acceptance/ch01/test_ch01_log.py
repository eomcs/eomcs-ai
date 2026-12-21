"""1장 인수 테스트: 호출 기록(약속 파일 1-4). 기록의 칸 이름은 세 과정이 함께 쓴다."""
import os
from datetime import datetime

import anthropic
import pytest

import config
import llm

FIELDS = {"time", "purpose", "model", "max_tokens", "params", "system", "messages",
          "ok", "usable", "status", "stop_reason", "text", "input_tokens", "output_tokens", "thinking_tokens",
          "cost_usd", "elapsed", "request_id", "error_type", "status_code", "error", "usage"}


def test_success_leaves_one_line(api, log):
    api.say("답")
    result = llm.call("질문", system="규칙", purpose="시험", output_config={"effort": "low"})
    [line] = log()
    assert FIELDS <= line.keys()
    assert (line["ok"], line["usable"], line["status"], line["stop_reason"]) == (True, True, "ok", "end_turn")
    assert (line["purpose"], line["model"], line["max_tokens"]) == ("시험", config.MODEL, config.MAX_TOKENS)
    assert (line["system"], line["text"], line["params"]) == ("규칙", "답", {"output_config": {"effort": "low"}})
    assert line["messages"] == [{"role": "user", "content": "질문"}]
    assert (line["input_tokens"], line["output_tokens"], line["request_id"]) == (1000, 200, "req_fake")
    assert line["cost_usd"] == pytest.approx(result.cost_usd)
    assert (line["error_type"], line["status_code"], line["error"]) == (None, None, None)


def test_time_has_timezone(api, log):
    llm.call("질문")
    assert datetime.fromisoformat(log()[0]["time"]).tzinfo is not None


def test_unusable_answer_is_not_recorded_as_usable(api, log):
    """ok는 '응답을 받았다', usable은 '그 답을 써도 된다'다. 잘린 답은 ok지만 usable이 아니다."""
    api.say("중간에서 잘", "max_tokens")
    llm.call("질문")
    [line] = log()
    assert (line["ok"], line["usable"], line["status"]) == (True, False, "truncated")


def test_failure_is_recorded_with_unknown_cost(api, log):
    """실패한 호출의 비용은 0이 아니라 모름(null)이다."""
    api.fail(400, "invalid_request_error")
    with pytest.raises(anthropic.BadRequestError):
        llm.call("질문", purpose="시험")
    [line] = log()
    assert FIELDS <= line.keys()  # 실패한 줄에도 같은 칸이 있다
    assert (line["ok"], line["purpose"]) == (False, "시험")
    assert (line["error_type"], line["status_code"], line["request_id"]) == ("BadRequestError", 400, "req_fake")
    assert [line[k] for k in ("usable", "text", "input_tokens", "output_tokens", "cost_usd")] == [None] * 5


def test_connection_failure_is_recorded(api, log):
    api.drop(times=10)
    with pytest.raises(anthropic.APIConnectionError):
        llm.call("질문")
    [line] = log()  # SDK가 여러 번 시도했어도 call() 한 번에 한 줄
    assert (line["ok"], line["cost_usd"], line["status_code"]) == (False, None, None) and line["error_type"]


def test_blocked_request_is_not_recorded_as_call(api, log):
    with pytest.raises(ValueError):
        llm.call("질문", max_tokens=0)
    assert log() == []


def test_lines_are_appended(api, log):
    llm.call("하나")
    llm.call("둘")
    assert [line["messages"][0]["content"] for line in log()] == ["하나", "둘"]


def test_text_can_be_left_out(api, log, monkeypatch):
    """LOG_TEXT를 끄면 질문·답·시스템 프롬프트·오류 메시지가 남지 않는다. 숫자는 남는다."""
    monkeypatch.setattr(config, "LOG_TEXT", False)
    api.say("답-비밀")
    llm.call("질문-비밀", system="규칙-비밀")
    api.fail(400, "invalid_request_error", "messages.0: 질문-비밀")
    with pytest.raises(anthropic.BadRequestError):
        llm.call("질문-비밀")
    assert "비밀" not in log.raw() and "\\ube44\\ubc00" not in log.raw().lower()
    first, second = log()
    assert [first[k] for k in ("system", "messages", "text")] == [None] * 3 and first["input_tokens"] == 1000
    assert second["error"] is None and second["status_code"] == 400


def test_api_key_is_never_recorded(api, log):
    llm.call("질문")
    api.fail(401, "authentication_error")
    with pytest.raises(anthropic.AuthenticationError):
        llm.call("질문")
    key = os.environ["ANTHROPIC_API_KEY"]  # 이 테스트에서는 가짜 키다
    assert any(key in value for value in api.headers[0].values())  # 키는 요청에 실렸고
    assert len(log()) == 2 and key not in log.raw()                # 기록에는 없다


def test_answer_survives_when_log_cannot_be_written(api, tmp_path, monkeypatch):
    """돈을 내고 받은 답을 기록 실패 때문에 버리지 않는다."""
    (tmp_path / "막힘").write_text("폴더가 아니라 파일이다", encoding="utf-8")
    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "막힘" / "calls.jsonl")
    api.say("답")
    assert llm.call("질문").text == "답"
