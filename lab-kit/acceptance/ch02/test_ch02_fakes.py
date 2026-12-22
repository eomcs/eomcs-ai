"""2장 인수 테스트: 학습자가 만든 가짜 API(약속 파일 2-4).

가짜가 틀리면 그 가짜로 만든 학습자의 테스트가 모두 함께 틀린다. 그래서 가짜가 진짜 SDK와 맞물려
교재의 가짜 서버로 본 것과 같은 예외·같은 요청 수를 내는지 시험한다. 학습자의 가짜는 네트워크에 나가지 않으므로
교재의 가짜 서버(api)는 요청을 하나도 받지 않아야 한다.
"""
import asyncio
import json
import time

import anthropic
import pytest

import config
import fakes
import llm


def body(request) -> dict:
    return json.loads(request.content)


def test_ok_reply_goes_through_the_real_sdk(api, log):
    fake = fakes.FakeAPI(fakes.ok("안녕하세요"))
    result = llm.call("인사", client=fake.client())
    assert (result.text, result.status, result.usable) == ("안녕하세요", "ok", True)
    assert len(fake.requests) == 1 and body(fake.requests[0])["messages"] == [{"role": "user", "content": "인사"}]
    assert api.requests == []  # 네트워크(교재의 가짜 서버)로 나가지 않았다
    assert len(log()) == 1     # 기록은 우리 call()이 그대로 남긴다


@pytest.mark.parametrize("text, stop_reason, status", [
    ("환불이 가능합", "max_tokens", "truncated"),
    ("", "refusal", "refused"),
    ("", "end_turn", "ok"),
])
def test_ok_can_make_unusable_answers(text, stop_reason, status):
    result = llm.call("질문", client=fakes.FakeAPI(fakes.ok(text, stop_reason)).client())
    assert (result.status, result.usable) == (status, False)
    if not text:
        assert result.message.content == []  # 글이 비면 블록이 없다


@pytest.mark.parametrize("reply, error, sent", [
    (fakes.error(400, "invalid_request_error"), anthropic.BadRequestError, 1),
    (fakes.error(401, "authentication_error"), anthropic.AuthenticationError, 1),
    (fakes.RATE_LIMITED, anthropic.RateLimitError, None),
    (fakes.SPEND_LIMIT, anthropic.EnforcedSpendLimitReachedError, None),
    (fakes.OVERLOADED, anthropic.OverloadedError, None),
    (fakes.TIMEOUT, anthropic.APITimeoutError, None),
    (fakes.DISCONNECTED, anthropic.APIConnectionError, None),
], ids=["400", "401", "429", "월 지출 상한", "529", "시간 초과", "연결 실패"])
def test_failures_raise_what_the_real_api_would(api, reply, error, sent):
    """None은 "SDK가 다시 시도한다". 요청 수가 MAX_RETRIES + 1이어야 한다."""
    fake = fakes.FakeAPI(reply)
    with pytest.raises(error) as caught:
        llm.call("질문", client=fake.client())
    assert len(fake.requests) == (config.MAX_RETRIES + 1 if sent is None else sent)
    if error is anthropic.APIConnectionError:
        assert not isinstance(caught.value, anthropic.APITimeoutError)  # 연결 실패와 시간 초과는 다르다
    assert api.requests == []


@pytest.mark.parametrize("reply, error, wait", [
    (fakes.RATE_LIMITED, anthropic.RateLimitError, "1"),
    (fakes.OVERLOADED, anthropic.OverloadedError, "1"),
    (fakes.SPEND_LIMIT, anthropic.EnforcedSpendLimitReachedError, None),
    (fakes.error(429, "rate_limit_error", code="enforced_spend_limit_reached", wait_ms=None),
     anthropic.EnforcedSpendLimitReachedError, None),
    (fakes.error(429, "rate_limit_error", wait_ms=3_600_000), anthropic.RateLimitError, "3600000"),
], ids=["429", "529", "월 지출 상한", "wait_ms=None", "한 시간"])
def test_error_codes_and_waits_are_sent(reply, error, wait):
    """오류 코드와 retry-after-ms 헤더를 약속대로 보낸다. 월 지출 상한과 wait_ms=None에는 헤더가 없다.
    재시도를 끄고 받은 응답의 헤더를 보므로, 한 시간을 기다리라는 응답도 실제로 기다리지 않는다.
    재시도가 정말 꺼졌는지 보내기 전에 확인한다. 꺼지지 않았다면 SDK가 정말로 한 시간을 잔다."""
    fake = fakes.FakeAPI(reply)
    client = fake.client(max_retries=0)
    assert client.max_retries == 0, "헤더 검사 전에 가짜 클라이언트의 재시도를 꺼야 한다(max_retries=0이 다른 값으로 바뀌었다)"
    with pytest.raises(error) as caught:
        llm.call("질문", client=client)
    assert caught.value.response.headers.get("retry-after-ms") == wait


def test_replies_come_in_order_and_the_last_one_repeats():
    fake = fakes.FakeAPI(fakes.ok("첫째"), fakes.ok("둘째"))
    client = fake.client()
    assert [llm.call("질문", client=client).text for _ in range(3)] == ["첫째", "둘째", "둘째"]


def test_sdk_retries_against_the_fake():
    fake = fakes.FakeAPI(fakes.OVERLOADED, fakes.OVERLOADED, fakes.ok("살아났다"))
    result = llm.call("질문", client=fake.client())
    assert (result.text, result.retries, len(fake.requests)) == ("살아났다", 2, 3)


def test_retries_are_quick():
    """오류 응답은 1밀리초 뒤에 다시 오라고 알린다. 테스트가 SDK의 기본 대기(0.5초, 1초…)만큼 쉬지 않는다."""
    fake = fakes.FakeAPI(fakes.OVERLOADED, fakes.OVERLOADED, fakes.ok())
    start = time.perf_counter()
    llm.call("질문", client=fake.client())
    assert time.perf_counter() - start < 0.5


def test_clients_carry_our_settings(monkeypatch):
    monkeypatch.setattr(config, "MAX_RETRIES", 3)
    fake = fakes.FakeAPI(fakes.ok())
    assert fake.client().max_retries == 3 and fake.async_client().max_retries == 3
    assert fake.client(max_retries=0).max_retries == 0
    assert fake.client().timeout.read == config.TIMEOUT_SECONDS


def test_async_client_and_delay(api):
    fake = fakes.FakeAPI(fakes.ok("비동기 답"), delay=0.2)

    async def ask():
        async with fake.async_client() as client:
            start = time.perf_counter()
            result = await llm.acall(client, "질문")
            return result, time.perf_counter() - start

    result, elapsed = asyncio.run(ask())
    assert result.text == "비동기 답" and len(fake.requests) == 1
    assert elapsed >= 0.2  # 답하기 전에 기다렸다
    assert api.requests == []


def test_fake_clients_need_no_real_key(api, monkeypatch):
    """작업 폴더에는 키가 없다. 가짜 클라이언트는 가짜 키를 직접 넘겨 인증 환경 변수나 .env 없이도 답을 받는다.
    다른 인수 테스트는 공통 준비 코드가 환경 변수에 가짜 키를 넣어 주므로, 여기서는 그 키를 지우고 본다."""
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    fake = fakes.FakeAPI(fakes.ok("키 없이 받은 답"))
    assert llm.call("질문", client=fake.client()).text == "키 없이 받은 답"

    async def ask():
        async with fake.async_client() as client:
            return await llm.acall(client, "질문")

    assert asyncio.run(ask()).text == "키 없이 받은 답"
    assert len(fake.requests) == 2 and api.requests == []
