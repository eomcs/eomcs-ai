"""3장 인수 테스트: 스트리밍으로 부르기(약속 파일 3-3)."""
import _thread
import asyncio
import signal
import threading
import time

import anthropic
import pytest

import config
import llm

COLUMNS_UNKNOWN = ("usable", "status", "stop_reason", "output_tokens", "cost_usd")  # 끝까지 받지 못하면 모르는 것


def collect(items) -> tuple[list[str], list]:
    """(글 조각, 그 밖에 내놓은 것)"""
    pieces, others = [], []
    for item in items:
        (pieces if isinstance(item, str) else others).append(item)
    return pieces, others


def broken(items, error) -> tuple[list[str], BaseException]:
    """error가 날 때까지 받은 조각과 그 예외. CallResult를 내놓으면 끊긴 답을 성공으로 만든 것이다."""
    pieces = []
    with pytest.raises(error) as caught:
        for item in items:
            assert isinstance(item, str), "끝까지 받지 못했는데 CallResult를 내놓았다"
            pieces.append(item)
    return pieces, caught.value


@pytest.fixture
def interrupt():
    """interrupt(초)를 부르면 그만큼 뒤에 Ctrl+C를 누른 것과 같은 일이 일어난다."""
    old, timers = signal.signal(signal.SIGINT, signal.default_int_handler), []

    def later(seconds: float) -> None:
        timers.append(threading.Timer(seconds, _thread.interrupt_main))
        timers[-1].start()

    yield later
    for timer in timers:
        timer.cancel()
    signal.signal(signal.SIGINT, old)


# ── 끝까지 받은 답 ─────────────────────────────────────────────
def test_pieces_then_one_result(api):
    api.stream("환불은 ", "14일 안에 ", "됩니다.", thinking=0)
    pieces, others = collect(llm.stream("반품 기한은?", system="규칙", purpose="시험"))
    assert api.requests[0]["stream"] is True
    assert api.requests[0]["messages"] == [{"role": "user", "content": "반품 기한은?"}]
    assert api.requests[0]["system"] == "규칙" and "purpose" not in api.requests[0]
    assert len(pieces) > 1 and "".join(pieces) == "환불은 14일 안에 됩니다."
    assert len(others) == 1 and isinstance(others[0], llm.CallResult)
    result = others[0]
    assert (result.text, result.status, result.usable) == ("환불은 14일 안에 됩니다.", "ok", True)
    assert (result.input_tokens, result.output_tokens) == (1000, 200)
    assert result.cost_usd == pytest.approx(llm.cost_usd(config.MODEL, 1000, 200))
    assert (result.model, result.request_id, result.retries) == (config.MODEL, "req_fake", 0)
    assert [block.type for block in result.message.content] == ["thinking", "text"]  # 대화 기록에 넣을 블록


def test_pieces_come_as_they_arrive(api):
    """다 받아 놓고 나눠 내놓으면 고객은 여전히 빈 화면을 본다."""
    api.stream(*"하나둘셋넷다섯여섯", gap=0.1)
    start = time.perf_counter()
    items = llm.stream("질문")
    next(items)
    first = time.perf_counter() - start
    collect(items)
    total = time.perf_counter() - start
    assert first < total / 2, f"첫 조각 {first:.2f}초, 전체 {total:.2f}초"


def test_first_text_is_the_first_answer_letter_not_thinking(api):
    api.stream("답", "입니다.", thinking=0.4)
    _, [result] = collect(llm.stream("질문"))
    assert 0.4 <= result.first_text <= result.elapsed


def test_first_text_is_none_without_answer_text(api, log):
    api.stream(stop_reason="refusal")
    pieces, [result] = collect(llm.stream("질문"))
    assert "".join(pieces) == "" and result.status == "refused" and result.first_text is None
    api.say("한 번에 온 답")
    assert llm.call("질문").first_text is None  # 스트리밍으로 받지 않았으면 모른다
    assert [line["first_text"] for line in log()] == [None, None]


@pytest.mark.parametrize("stop_reason, status", [("max_tokens", "truncated"), ("refusal", "refused")])
def test_stop_reason_comes_after_the_text(api, stop_reason, status):
    api.stream("환불이 ", "가능합니다.", stop_reason=stop_reason)
    pieces, [result] = collect(llm.stream("질문"))
    assert "".join(pieces) == "환불이 가능합니다."
    assert (result.status, result.usable) == (status, False)


def test_success_is_logged_like_call(api, log):
    api.say("한 번에")
    llm.call("질문", purpose="call")
    api.stream("나눠", "서")
    collect(llm.stream("질문", purpose="stream", output_config={"effort": "low"}))
    called, streamed = log()
    assert called.keys() == streamed.keys()
    assert (streamed["ok"], streamed["purpose"], streamed["text"]) == (True, "stream", "나눠서")
    assert streamed["params"] == {"output_config": {"effort": "low"}} and streamed["retries"] == 0
    assert (streamed["input_tokens"], streamed["output_tokens"]) == (1000, 200) and streamed["cost_usd"] > 0
    assert 0 <= streamed["first_text"] <= streamed["elapsed"]


def test_model_is_read_when_called(api, monkeypatch):
    monkeypatch.setattr(config, "MODEL", config.FALLBACK_MODEL)
    _, [result] = collect(llm.stream("질문"))
    assert api.requests[0]["model"] == result.model == config.FALLBACK_MODEL


# ── 보내기 전에 막는 것 ─────────────────────────────────────────
@pytest.mark.parametrize("options", [
    {"model": "claude-없는-모델"}, {"model": ""}, {"max_tokens": 0}, {"max_tokens": 10_000_000},
    {"extra_body": {"max_tokens": 10}}, {"stream": True},
], ids=str)
def test_same_checks_before_sending(api, log, options):
    with pytest.raises(ValueError):
        collect(llm.stream("질문", **options))
    assert api.requests == [] and log() == []


def test_call_limit_applies_to_streams(api, monkeypatch):
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 0)
    with pytest.raises(llm.CallLimitError):
        collect(llm.stream("질문"))
    assert api.requests == []


# ── 열리기 전의 실패와 열린 뒤의 실패 ─────────────────────────────
def test_sdk_retries_before_the_stream_opens(api, log):
    api.fail(529, "overloaded_error", times=config.MAX_RETRIES)
    api.stream("늦었지만 ", "답합니다.")
    pieces, [result] = collect(llm.stream("질문"))
    assert "".join(pieces) == "늦었지만 답합니다."
    assert result.retries == config.MAX_RETRIES == len(api.requests) - 1
    assert len(log()) == 1


def test_error_before_opening_is_raised_and_logged(api, log):
    api.fail(400, "invalid_request_error")
    pieces, error = broken(llm.stream("질문"), anthropic.BadRequestError)
    line = log()[0]
    assert pieces == [] and (line["ok"], line["status_code"], line["text"], line["cost_usd"]) == (False, 400, None, None)


def test_error_event_after_opening_is_not_retried(api, log):
    """200을 받은 뒤의 오류다. 이미 글을 내놓았으므로 아무도 다시 보내지 않는다."""
    api.stream("단순 변심 ", "반품은", error="overloaded_error")
    pieces, error = broken(llm.stream("질문"), anthropic.APIStatusError)
    assert "".join(pieces) == "단순 변심 반품은"
    assert (error.status_code, error.type) == (200, "overloaded_error")
    assert len(api.requests) == 1
    [line] = log()
    assert (line["ok"], line["text"], line["status_code"]) == (False, "단순 변심 반품은", 200)
    assert (line["input_tokens"], line["request_id"], line["retries"]) == (1000, "req_fake", 0)  # 여기까지는 안다
    assert line["first_text"] is not None and line["error_type"] == "APIStatusError"
    assert [line[name] for name in COLUMNS_UNKNOWN] == [None] * 5  # 모르는 것은 0이 아니라 null이다


def test_connection_lost_after_opening(api, log):
    api.stream("단순 변심 ", "반품은", cut=True)
    pieces, _ = broken(llm.stream("질문"), anthropic.APIConnectionError)
    assert "".join(pieces) == "단순 변심 반품은" and len(api.requests) == 1
    assert log()[0]["text"] == "단순 변심 반품은" and log()[0]["cost_usd"] is None


def test_stream_without_message_stop_is_a_failure(api, log):
    """글과 종료 이유까지 왔어도 끝을 알리지 않았다. SDK는 이것을 오류로 알려 주지 않는다."""
    api.stream("환불은 ", "14일 안에 됩니다.", no_stop=True)
    pieces, _ = broken(llm.stream("질문"), anthropic.APIConnectionError)
    assert "".join(pieces) == "환불은 14일 안에 됩니다."
    [line] = log()
    assert (line["ok"], line["text"]) == (False, "환불은 14일 안에 됩니다.")
    assert [line[name] for name in COLUMNS_UNKNOWN] == [None] * 5


def test_cut_before_the_first_event_knows_no_input_tokens(api, log):
    """HTTP 200은 받았지만 message_start가 오지 않았다. 입력 토큰도 모른다."""
    api.stream("답", only_headers=True)
    pieces, _ = broken(llm.stream("질문"), anthropic.APIConnectionError)
    [line] = log()
    assert pieces == [] and len(api.requests) == 1  # 열린 뒤이므로 다시 보내지 않는다
    assert (line["ok"], line["text"], line["first_text"], line["input_tokens"]) == (False, None, None, None)
    assert [line[name] for name in COLUMNS_UNKNOWN] == [None] * 5


def test_partial_text_is_not_logged_when_text_is_off(api, log, monkeypatch):
    monkeypatch.setattr(config, "LOG_TEXT", False)
    api.stream("비밀번호는 ", "가나다라", error="api_error")
    broken(llm.stream("제 비밀번호는 가나다라예요"), anthropic.APIStatusError)
    assert "가나다라" not in log.raw() and log()[0]["text"] is None


# ── 멈춤 ──────────────────────────────────────────────────────
def test_close_hangs_up_and_logs(api, log):
    """받은 조각을 화면에 찍는 중에 멈췄다. 연결을 닫아야 서버가 아무도 읽지 않을 답을 만들지 않는다."""
    api.stream(*["조각 "] * 200, gap=0.02)
    items = llm.stream("질문")
    shown = next(items) + next(items)
    items.close()
    assert api.hung_up.wait(5), "멈췄는데 연결을 닫지 않았다"
    [line] = log()
    assert (line["ok"], line["text"], line["error_type"]) == (False, shown, "GeneratorExit")
    assert (line["input_tokens"], line["output_tokens"], line["cost_usd"]) == (1000, None, None)


def test_ctrl_c_while_waiting_hangs_up_and_logs(api, log, interrupt):
    """다음 조각을 기다리는 중에 멈췄다."""
    api.stream(*["조각 "] * 200, gap=0.02)
    interrupt(0.4)
    pieces, _ = broken(llm.stream("질문"), KeyboardInterrupt)
    assert 0 < len(pieces) < 200
    assert api.hung_up.wait(5), "멈췄는데 연결을 닫지 않았다"
    assert log()[-1]["error_type"] in ("KeyboardInterrupt", "GeneratorExit") and log()[-1]["cost_usd"] is None


# ── 비동기 ────────────────────────────────────────────────────
async def acollect(client, question: str) -> tuple[list[str], list]:
    pieces, others = [], []
    async for item in llm.astream(client, question):
        (pieces if isinstance(item, str) else others).append(item)
    return pieces, others


def test_astream_serves_two_customers_at_once(api, log):
    for _ in range(2):
        api.stream(*"하나둘셋넷", gap=0.1)

    async def go():
        async with llm.make_async_client() as client:
            return await asyncio.gather(acollect(client, "가"), acollect(client, "나"))

    start = time.perf_counter()
    answers = asyncio.run(go())
    total = time.perf_counter() - start
    for pieces, [result] in answers:
        assert len(pieces) > 1 and "".join(pieces) == result.text == "하나둘셋넷"
        assert 0 <= result.first_text <= result.elapsed and result.request_id == "req_fake"
    assert total < sum(result.elapsed for _, [result] in answers) * 0.8, "두 답을 차례로 받았다"
    assert [line["ok"] for line in log()] == [True, True]


@pytest.mark.parametrize("how, error", [({"error": "overloaded_error"}, anthropic.APIStatusError),
                                        ({"cut": True}, anthropic.APIConnectionError),
                                        ({"no_stop": True}, anthropic.APIConnectionError)],
                         ids=["오류 이벤트", "끊김", "message_stop 없음"])
def test_astream_fails_like_stream(api, log, how, error):
    api.stream("받은 ", "데까지", **how)

    async def go():
        async with llm.make_async_client() as client:
            await acollect(client, "질문")

    with pytest.raises(error):
        asyncio.run(go())
    assert len(api.requests) == 1
    assert (log()[0]["text"], log()[0]["input_tokens"], log()[0]["cost_usd"]) == ("받은 데까지", 1000, None)


def test_astream_deadline_hangs_up_and_logs(api, log):
    api.stream(*["조각 "] * 200, gap=0.02)

    async def go():
        async with llm.make_async_client() as client:
            async with asyncio.timeout(0.4):
                await acollect(client, "질문")

    with pytest.raises(TimeoutError):
        asyncio.run(go())
    assert api.hung_up.wait(5)
    [line] = log()
    assert line["error_type"] in ("CancelledError", "GeneratorExit") and line["text"].startswith("조각")
    assert (line["input_tokens"], line["cost_usd"]) == (1000, None)


def test_astream_checks_and_counts_like_stream(api, log, monkeypatch):
    """보내기 전의 검사, 기본 모델, SDK의 재시도 횟수, 기록의 칸이 동기 쪽과 같다."""
    async def go(**options):
        async with llm.make_async_client() as client:
            return [item async for item in llm.astream(client, "질문", **options)]

    for options in ({"model": ""}, {"max_tokens": 0}, {"stream": True}):
        with pytest.raises(ValueError):
            asyncio.run(go(**options))
    assert api.requests == [] and log() == []
    monkeypatch.setattr(config, "MODEL", config.FALLBACK_MODEL)
    api.fail(529, "overloaded_error")
    api.stream("답", thinking=0.2)
    result = asyncio.run(go(purpose="시험"))[-1]
    collect(llm.stream("질문"))
    line, synchronous = log()
    assert (result.model, result.retries, line["retries"]) == (config.FALLBACK_MODEL, 1, 1)
    assert 0.2 <= result.first_text == line["first_text"] and line["purpose"] == "시험"
    assert line.keys() == synchronous.keys()
