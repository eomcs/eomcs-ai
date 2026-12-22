"""2장 인수 테스트: 실패해도 알맞게 답하는 도우미 v1(약속 파일 2-6).

요청 수는 config.MAX_RETRIES로 계산한다. 재시도가 SDK 한 층에서만 일어나야 이 수가 맞는다.
도우미의 버전은 뒤의 장에서 오르고 Reply에는 칸이 늘어난다. 그래서 버전의 글자나 칸의 전체 목록에 매이지 않는다.
"""
import asyncio
import dataclasses
import re

import pytest

import assistant
import config
import llm
from failures import LIMIT, OURS, TEMPORARY, UNUSABLE

SPEND_LIMIT = "enforced_spend_limit_reached"
LEAKS = re.compile(r"Error|\b[45]\d\d\b|가짜 오류")  # 고객에게 보이면 안 되는 것: 예외 이름, 상태 코드, 오류 메시지


def tries() -> int:
    """SDK가 한 호출에 보내는 요청 수."""
    return config.MAX_RETRIES + 1


def ask(question: str = "안녕하세요", *, limit: float = 15) -> assistant.Reply:
    """reply()를 부른다. limit초가 지나도 끝나지 않으면 마감 시간이 듣지 않은 것이다."""
    async def go():
        async with llm.make_async_client() as client:
            return await asyncio.wait_for(assistant.reply(client, question), limit)

    try:
        return asyncio.run(go())
    except TimeoutError:
        pytest.fail(f"reply()가 {limit}초 안에 답하지 않았거나 TimeoutError를 밖으로 냈다. "
                    "마감 시간(DEADLINE_SECONDS)을 걸고, 걸렸으면 안내로 답해야 한다")


def purpose(tag: str = "") -> str:
    """도우미의 호출에 붙는 이름표. 예: assistant-v1, assistant-v1-fallback"""
    return f"assistant-{assistant.VERSION}{tag}"


def models_called(api) -> list[str]:
    return [request["model"] for request in api.requests]


def shown_safely(answer: assistant.Reply) -> None:
    assert not LEAKS.search(answer.text), f"고객에게 개발자용 정보가 보인다: {answer.text}"


@pytest.fixture(autouse=True)
def _common_deadline(monkeypatch):
    """학습자가 정한 마감 시간과 상관없이 같은 결과가 나오게 한다. 마감을 시험하는 테스트는 따로 줄인다.

    마감이 짧으면 SDK가 재시도를 기다리는 사이에 먼저 끊겨, 마감과 관계없는 테스트의 요청 수와 안내가 바뀐다.
    """
    monkeypatch.setattr(config, "DEADLINE_SECONDS", 30)


# ── 이름 ──────────────────────────────────────────────────────
def test_names_and_notices():
    assert re.fullmatch(r"v[1-9]\d*", assistant.VERSION)  # 2장에서는 v1이다. v0에서 올리지 않았으면 실패한다
    assert [f.name for f in dataclasses.fields(assistant.Reply)][:4] == ["text", "source", "result", "failure"]
    reply = assistant.Reply("글", "model")
    assert (reply.result, reply.failure) == (None, None)
    with pytest.raises(dataclasses.FrozenInstanceError):
        reply.text = "고침"
    assert set(assistant.NOTICES) == {OURS, TEMPORARY, LIMIT, UNUSABLE}
    assert all(notice.strip() for notice in assistant.NOTICES.values())
    assert "고객센터" in assistant.NOTICES[OURS] and "고객센터" in assistant.NOTICES[UNUSABLE]
    # 기다리면 되는 실패와 기다려도 소용없는 실패는 고객이 할 일이 다르다
    assert assistant.NOTICES[TEMPORARY] != assistant.NOTICES[OURS]
    assert assistant.NOTICES[LIMIT] != assistant.NOTICES[OURS]


def test_unusable_notice_is_the_same_as_v0(api):
    """같은 잘린 답에 1장의 reply_text()와 2장의 reply()가 다른 말을 하지 않는다."""
    api.say("반품은 받은 날부터", "max_tokens")
    assert assistant.reply_text(assistant.ask("반품 기한은요?")) == assistant.NOTICES[UNUSABLE]


# ── 답을 받았을 때 ─────────────────────────────────────────────
def test_usable_answer_is_shown(api, log):
    api.say("네, 도와드리겠습니다.")
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == ("네, 도와드리겠습니다.", "model", None)
    assert isinstance(answer.result, llm.CallResult) and answer.result.text == answer.text
    assert models_called(api) == [config.MODEL]
    assert api.requests[0]["system"] == assistant.SYSTEM
    assert log()[0]["purpose"] == purpose()


def test_sdk_retry_is_invisible_to_the_customer(api):
    api.fail(529, "overloaded_error", times=tries() - 1)
    api.say("네, 도와드리겠습니다.")
    answer = ask()
    assert (answer.text, answer.source) == ("네, 도와드리겠습니다.", "model")
    assert models_called(api) == [config.MODEL] * tries()


# ── 다른 모델로 대신 답하기 ─────────────────────────────────────
@pytest.mark.parametrize("status, error_type", [(529, "overloaded_error"), (500, "api_error"),
                                                (429, "rate_limit_error")])
def test_fallback_when_the_model_is_busy(api, log, status, error_type):
    api.fail(status, error_type, times=tries())
    api.say("대신 답합니다.")
    answer = ask()
    assert (answer.text, answer.source) == ("대신 답합니다.", "fallback")
    assert models_called(api) == [config.MODEL] * tries() + [config.FALLBACK_MODEL]
    # 대신 답했다는 사실이 기록에 남는다. 같은 토큰에 몇 배 값이다
    assert [line["purpose"] for line in log()] == [purpose(), purpose("-fallback")]


def test_notice_when_both_models_are_busy(api):
    api.fail(529, "overloaded_error", times=50)
    answer = ask()
    assert (answer.text, answer.source) == (assistant.NOTICES[TEMPORARY], "notice")
    assert answer.failure == "temporary: OverloadedError"
    assert models_called(api) == [config.MODEL] * tries() + [config.FALLBACK_MODEL] * tries()
    shown_safely(answer)


def test_notice_when_both_models_hit_the_rate_limit(api):
    api.fail(429, "rate_limit_error", times=50)
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (assistant.NOTICES[LIMIT], "notice", "limit: RateLimitError")
    assert len(api.requests) == 2 * tries()


@pytest.mark.parametrize("setup, kind, error, sent", [
    (lambda api: api.fail(400, "invalid_request_error", times=50), OURS, "BadRequestError", 1),
    (lambda api: api.fail(401, "authentication_error", times=50), OURS, "AuthenticationError", 1),
    (lambda api: api.fail(429, "rate_limit_error", code=SPEND_LIMIT, wait_ms=None, times=50), OURS,
     "EnforcedSpendLimitReachedError", None),
    (lambda api: api.drop(times=50), TEMPORARY, "APIConnectionError", None),
], ids=["400", "401", "월 지출 상한", "연결 실패"])
def test_no_fallback_when_another_model_cannot_help(api, setup, kind, error, sent):
    """틀린 키, 월 지출 상한, 끊긴 길은 모델을 바꿔도 같다. None은 "SDK가 다시 시도한 만큼"."""
    setup(api)
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (assistant.NOTICES[kind], "notice", f"{kind}: {error}")
    assert models_called(api) == [config.MODEL] * (tries() if sent is None else sent)
    shown_safely(answer)


def test_no_fallback_to_the_same_model(api, monkeypatch):
    """LAB_MODEL을 바꿔 두 모델이 같아지면, 방금 실패한 모델을 다시 부르지 않는다."""
    monkeypatch.setattr(config, "MODEL", config.FALLBACK_MODEL)
    api.fail(529, "overloaded_error", times=50)
    answer = ask()
    assert (answer.text, answer.source) == (assistant.NOTICES[TEMPORARY], "notice")
    assert models_called(api) == [config.FALLBACK_MODEL] * tries()


def test_answer_from_the_fallback_is_checked_too(api):
    """대신 쓴 모델의 답도 잘렸으면 보이지 않는다."""
    api.fail(529, "overloaded_error", times=tries())
    api.say("대신 답하다가", "max_tokens")
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (
        assistant.NOTICES[UNUSABLE], "notice", "unusable: truncated")


# ── 쓸 수 없는 답 ──────────────────────────────────────────────
@pytest.mark.parametrize("text, stop_reason, status", [
    ("환불이 가능합니다.", "max_tokens", "truncated"),
    (None, "refusal", "refused"),
    ("  ", "end_turn", "ok"),
    ("음", "brand_new_reason", "unknown"),
], ids=["잘림", "거부", "빈 답", "처음 보는 종료 이유"])
def test_unusable_answer_becomes_notice(api, text, stop_reason, status):
    """다시 부르지도, 대신 부르지도 않는다. 받은 결과는 개발자를 위해 남긴다."""
    api.say(text, stop_reason)
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (assistant.NOTICES[UNUSABLE], "notice", f"unusable: {status}")
    assert answer.result is not None and answer.result.status == status
    assert len(api.requests) == 1


# ── 마감 시간 ──────────────────────────────────────────────────
def test_deadline_stops_a_long_wait(api, log, monkeypatch):
    """서버가 한 시간 뒤에 오라고 해도 SDK는 그대로 잠든다. 마감 시간이 깨운다."""
    monkeypatch.setattr(config, "DEADLINE_SECONDS", 0.5)
    api.fail(429, "rate_limit_error", wait_ms=3_600_000, times=50)
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (assistant.NOTICES[TEMPORARY], "notice", "temporary: TimeoutError")
    assert log()[-1]["ok"] is False and log()[-1]["cost_usd"] is None  # 끊은 호출도 남고, 비용은 모름이다


def test_deadline_covers_the_fallback_too(api, monkeypatch):
    """마감 시간은 기본 모델과 대신 쓸 모델의 호출을 모두 합쳐서 잰다."""
    monkeypatch.setattr(config, "DEADLINE_SECONDS", 0.5)
    api.fail(529, "overloaded_error", times=tries())
    api.fail(429, "rate_limit_error", wait_ms=3_600_000, times=50)
    answer = ask()
    assert (answer.source, answer.failure) == ("notice", "temporary: TimeoutError")
    assert models_called(api)[-1] == config.FALLBACK_MODEL


def test_deadline_is_shared_by_both_models(api, log, monkeypatch):
    """두 모델이 마감 시간 하나를 나눠 쓴다. 대신 쓸 모델로 바꿀 때 마감을 새로 시작하지 않는다.

    마감은 1초다. 기본 모델은 529를 세 번 받으며 재시도 사이에 0.35초씩 두 번 기다린다(약 0.7초).
    대신 쓸 모델은 429를 받고 0.6초 뒤에 다시 와야 답을 받는다. 어느 한쪽만 보면 1초 안이지만
    합치면 약 1.3초라 넘는다. 모델마다 마감을 새로 걸면 이 답이 고객에게 보인다.
    """
    monkeypatch.setattr(config, "DEADLINE_SECONDS", 1.0)
    monkeypatch.setattr(config, "MAX_RETRIES", 2)
    api.fail(529, "overloaded_error", wait_ms=350, times=3)
    api.fail(429, "rate_limit_error", wait_ms=600)
    api.say("늦게 온 대신 답")
    answer = ask()
    assert (answer.text, answer.source, answer.failure) == (
        assistant.NOTICES[TEMPORARY], "notice", "temporary: TimeoutError")
    assert models_called(api) == [config.MODEL] * 3 + [config.FALLBACK_MODEL]
    line = log()[-1]  # 끊은 폴백 호출도 기록에 남고, 비용은 모름이다
    assert (line["purpose"], line["ok"], line["cost_usd"]) == (purpose("-fallback"), False, None)


# ── 버그는 드러낸다 ────────────────────────────────────────────
def test_bug_is_not_hidden_behind_a_notice(api, monkeypatch):
    """대신 쓸 모델의 단가가 없으면 call()이 보내기 전에 ValueError를 낸다. 안내로 덮지 않는다."""
    monkeypatch.setattr(config, "FALLBACK_MODEL", "claude-단가-없는-모델")
    api.fail(529, "overloaded_error", times=50)
    with pytest.raises(ValueError):
        ask()


# ── 프로그램 ──────────────────────────────────────────────────
def test_program_answers_with_notice_when_busy(api, run_python):
    api.fail(529, "overloaded_error", times=50)
    done = run_python(file="assistant.py", args=["환불이랑 교환은 뭐가 달라요?"], env={"LAB_LOG_TEXT": "0"})
    assert done.returncode == 0, done.stderr
    assert assistant.NOTICES[TEMPORARY] in done.stdout and "Traceback" not in done.stderr


def test_program_answers_when_the_network_is_down(run_python):
    """인터넷이 끊긴 것과 같다. 닿지 않는 주소로 보낸다."""
    done = run_python(file="assistant.py", args=["환불이랑 교환은 뭐가 달라요?"],
                      env={"LAB_LOG_TEXT": "0", "ANTHROPIC_BASE_URL": "http://127.0.0.1:9"})
    assert done.returncode == 0, done.stderr
    assert assistant.NOTICES[TEMPORARY] in done.stdout
