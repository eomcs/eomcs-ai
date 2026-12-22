"""2장 인수 테스트: 시간 제한과 재시도를 정하는 한 곳, call(client=), acall(), 재시도 횟수의 기록,
모델을 생략했을 때 쓰는 모델(약속 파일 1-2, 2-1, 2-2).

비동기 함수는 테스트 안에서 asyncio.run()으로 부른다. 확인 도구는 비동기 테스트 도구 없이 인수 테스트를 돌린다.
"""
import asyncio

import anthropic
import pytest

import config
import llm


# ── 설정 ──────────────────────────────────────────────────────
def test_new_settings_are_in_config():
    assert config.TIMEOUT_SECONDS > 0 and 0 < config.CONNECT_TIMEOUT_SECONDS <= config.TIMEOUT_SECONDS
    assert isinstance(config.MAX_RETRIES, int) and config.MAX_RETRIES >= 0
    assert config.DEADLINE_SECONDS > 0
    assert config.FALLBACK_MODEL in config.PRICES  # 단가가 없으면 장애가 난 날에야 ValueError를 만난다


def test_common_practice_retries_twice():
    """공통 실습의 재시도는 2번이다(약속 2-1). 표 A의 요청 수와 다른 테스트의 기대값이 이 값을 전제로 한다.
    다른 테스트는 MAX_RETRIES를 바꿔 가며 시험하므로, 원래 값은 여기서 따로 본다."""
    assert config.MAX_RETRIES == 2


def _sender(way):
    """way가 "call"이면 llm.call, "acall"이면 비동기 클라이언트를 만들어 llm.acall을 부르는 함수."""
    if way == "call":
        return llm.call
    return lambda *args, **kwargs: asyncio.run(_acall(*args, **kwargs))


# ── 시간 제한과 재시도는 한 곳에서 ──────────────────────────────
@pytest.mark.parametrize("make", ["make_client", "make_async_client"])
def test_clients_take_timeout_and_retries_from_config(monkeypatch, make):
    """config의 값을 쓸 때마다 읽는다. 값을 다른 곳에 복사해 두지 않는다."""
    monkeypatch.setattr(config, "TIMEOUT_SECONDS", 17)
    monkeypatch.setattr(config, "CONNECT_TIMEOUT_SECONDS", 3)
    monkeypatch.setattr(config, "MAX_RETRIES", 4)
    client = getattr(llm, make)()
    assert client.max_retries == 4
    assert (client.timeout.read, client.timeout.connect) == (17, 3)


@pytest.mark.parametrize("make", ["make_client", "make_async_client"])
def test_options_override_the_settings(make):
    client = getattr(llm, make)(max_retries=0, timeout=90)
    assert client.max_retries == 0 and client.timeout == 90


def test_default_client_uses_the_same_settings():
    client = llm.get_client()
    assert client.max_retries == config.MAX_RETRIES
    assert (client.timeout.read, client.timeout.connect) == (config.TIMEOUT_SECONDS, config.CONNECT_TIMEOUT_SECONDS)


# ── 재시도는 SDK 한 층에서만 ────────────────────────────────────
def test_sdk_retry_is_recorded(api, log):
    api.fail(529, "overloaded_error")
    api.say("살아났다")
    result = llm.call("질문")
    assert (result.text, result.retries) == ("살아났다", 1)
    assert len(api.requests) == 2
    assert len(log()) == 1 and log()[0]["retries"] == 1  # 다시 시도해도 기록은 한 줄


@pytest.mark.parametrize("way", ["call", "acall"])
def test_retry_happens_only_in_the_sdk(api, log, way):
    """우리 코드가 한 번 더 감싸면 요청 수가 곱해진다. 실패한 줄의 retries는 SDK가 실제로 다시 시도한 횟수다."""
    api.fail(529, "overloaded_error", times=50)
    with pytest.raises(anthropic.OverloadedError):
        _sender(way)("질문")
    assert len(api.requests) == config.MAX_RETRIES + 1
    line = log()[-1]
    assert len(log()) == 1 and line["ok"] is False and line["cost_usd"] is None
    assert line["retries"] == config.MAX_RETRIES


@pytest.mark.parametrize("way", ["call", "acall"])
def test_retries_are_counted_not_copied_from_settings(api, log, way):
    """기록의 retries는 SDK가 실제로 다시 시도한 횟수다. 설정값을 옮겨 적지 않는다.
    서버가 다시 시도하지 말라고 하면(x-should-retry: false) 같은 529라도 SDK는 한 번만 보낸다.
    도우미와 문의 분류기는 acall()을 쓰므로 두 길을 모두 본다."""
    api.fail(529, "overloaded_error", times=5, headers={"x-should-retry": "false"})
    with pytest.raises(anthropic.OverloadedError):
        _sender(way)("질문")
    assert len(api.requests) == 1
    assert len(log()) == 1 and log()[0]["ok"] is False and log()[0]["retries"] == 0


def test_our_mistake_is_not_retried(api):
    api.fail(400, "invalid_request_error", times=5)
    with pytest.raises(anthropic.BadRequestError):
        llm.call("질문")
    assert len(api.requests) == 1


def test_successful_call_without_retry_records_zero(api, log):
    api.say("답")
    assert llm.call("질문").retries == 0 and log()[0]["retries"] == 0


def test_call_uses_the_given_client(api, log):
    """client를 넘기면 그 클라이언트로 보낸다. 재시도를 끈 클라이언트라면 한 번만 보내고, 기록의 retries는 0이다."""
    api.fail(529, "overloaded_error", times=5)
    with pytest.raises(anthropic.OverloadedError):
        llm.call("질문", client=llm.make_client(max_retries=0))
    assert len(api.requests) == 1
    assert len(log()) == 1 and log()[0]["retries"] == 0


# ── acall() ──────────────────────────────────────────────────
async def _acall(*args, **kwargs):
    async with llm.make_async_client() as client:
        return await llm.acall(client, *args, **kwargs)


def test_acall_sends_and_records_like_call(api, log):
    api.say("비동기 답")
    result = asyncio.run(_acall("질문", system="규칙", purpose="test-acall"))
    assert isinstance(result, llm.CallResult) and result.text == "비동기 답" and result.usable
    assert api.requests[0]["system"] == "규칙"
    assert api.requests[0]["messages"] == [{"role": "user", "content": "질문"}]
    assert (log()[0]["purpose"], log()[0]["ok"], log()[0]["retries"]) == ("test-acall", True, 0)


def test_acall_retries_in_the_sdk(api, log):
    api.fail(429, "rate_limit_error")
    api.say("답")
    assert asyncio.run(_acall("질문")).retries == 1
    assert len(api.requests) == 2 and len(log()) == 1
    assert log()[0]["retries"] == 1  # 반환값과 기록이 같은 횟수를 말한다


def test_acall_failure_is_recorded_and_raised_as_is(api, log):
    api.fail(400, "invalid_request_error")
    with pytest.raises(anthropic.BadRequestError):
        asyncio.run(_acall("질문"))
    line = log()[0]
    assert (line["ok"], line["error_type"], line["status_code"], line["cost_usd"]) == (
        False, "BadRequestError", 400, None)


def test_acall_checks_before_sending(api, log):
    """call()과 같은 검사를 거친다. 막힌 요청은 보내지도, 기록하지도 않는다."""
    with pytest.raises(ValueError):
        asyncio.run(_acall("질문", model="claude-단가-없는-모델"))
    with pytest.raises(ValueError):
        asyncio.run(_acall("질문", stream=True))
    assert api.requests == [] and log() == []


def test_acall_counts_toward_the_call_limit(api, monkeypatch):
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 0)
    with pytest.raises(llm.CallLimitError):
        asyncio.run(_acall("질문"))
    assert api.requests == []


def test_cancelled_acall_is_recorded_with_unknown_cost(api, log):
    """마감 시간에 걸려 끊은 호출도 남긴다. 서버는 이미 답을 만들고 있었을 수 있다."""
    api.hang(3)

    async def ask_with_deadline():
        async with llm.make_async_client() as client:
            async with asyncio.timeout(0.3):
                await llm.acall(client, "질문")

    with pytest.raises(TimeoutError):
        asyncio.run(ask_with_deadline())
    assert len(log()) == 1
    line = log()[0]
    assert line["ok"] is False and line["cost_usd"] is None and line["input_tokens"] is None


# ── 모델을 생략하면 부를 때의 config.MODEL ─────────────────────
@pytest.mark.parametrize("way", ["call", "acall"])
def test_omitted_model_is_read_when_called(api, monkeypatch, way):
    """model 인자를 생략했는지는 부를 때 판단한다. 기본 인자에 config.MODEL을 적으면 함수를 만들 때의 값으로 굳어,
    같은 프로그램 안에서 설정을 바꿔도 옛 모델로 보낸다."""
    send = _sender(way)
    first = config.MODEL
    other = next((m for m in config.PRICES if m != first), None)
    assert other is not None, "config.PRICES에 기본 모델 말고 단가가 있는 모델이 없다(약속 2-1의 FALLBACK_MODEL)"
    monkeypatch.setattr(config, "MODEL", other)
    assert send("질문").model == other          # 생략하면 바꾼 설정
    assert send("질문", model=None).model == other   # None을 적은 것은 생략과 같다
    assert send("질문", model=first).model == first  # 적으면 적은 모델
    assert [r["model"] for r in api.requests] == [other, other, first]


@pytest.mark.parametrize("way", ["call", "acall"])
def test_empty_model_is_not_the_default(api, log, way):
    """빈 문자열은 생략이 아니다. model or config.MODEL처럼 쓰면 잘못된 설정으로도 기본 모델에 돈을 쓴다.
    단가표에 없는 모델이므로 보내기 전에 막고, 보내지도 기록하지도 않는다."""
    with pytest.raises(ValueError):
        _sender(way)("질문", model="")
    assert api.requests == [] and log() == []
