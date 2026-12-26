"""8장 인수 테스트: 단가, 비용 계산, 호출 기록(약속 파일 8-1, 8-2). 기대값은 가격표로 손으로 계산했다."""
import hashlib
import json

import pytest

import config
import llm

HAIKU, SONNET = "claude-haiku-5-5", "claude-sonnet-5-5"
LONG = "하루마켓의 긴 규정이다. " * 200


@pytest.fixture(autouse=True)
def price_table(monkeypatch):
    """단가가 바뀌어도 계산을 시험할 수 있게 고정한다."""
    monkeypatch.setattr(config, "PRICES", {
        HAIKU: {"input": 0.10, "output": 0.50, "cache_read": 0.1, "long": {"over": 100_000, "input": 0.50, "output": 2.50}},
        SONNET: {"input": 2.00, "output": 10.00, "cache_read": 0.05}})
    monkeypatch.setattr(config, "CACHE_WRITE", 1.25)


# ── 비용 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("model, fresh, output, write, read, usd", [
    (HAIKU, 1_000_000 // 10, 0, 0, 0, 0.01),                 # 10만까지는 기본 단가다
    (HAIKU, 100, 200, 1_000, 10_000, 0.000335),              # 10 + 125 + 100 + 출력 100 (백만분의 1달러)
    (SONNET, 0, 0, 0, 1_000_000, 0.10),                      # 2달러의 0.05배
    (HAIKU, 120_000, 200, 0, 0, 0.0605),                     # 10만을 넘으면 출력까지 모두 긴 단가다
    (HAIKU, 1_000, 0, 0, 100_000, 0.0055),                   # 캐시에서 읽은 것도 길이에 든다
    (SONNET, 120_000, 0, 0, 0, 0.24),                        # 긴 단가가 없는 모델
], ids=["기본", "섞임", "소네트 읽기", "긴 입력", "읽어도 길다", "소네트 긴 입력"])
def test_cost_by_hand(model, fresh, output, write, read, usd):
    assert llm.cost_usd(model, fresh, output, cache_write=write, cache_read=read) == pytest.approx(usd)


def test_model_without_a_cache_price_is_not_cheap(monkeypatch):
    monkeypatch.setitem(config.PRICES, SONNET, {"input": 2.00, "output": 10.00})
    assert llm.cost_usd(SONNET, 0, 0, cache_read=1_000_000) == pytest.approx(2.0)


def test_real_prices_have_the_new_columns(run_python):
    done = run_python("import config as c, json\nprint(json.dumps([c.CACHE_WRITE] + [c.PRICES[m]['cache_read'] for m in (c.MODEL, c.FALLBACK_MODEL)]))",
                      env={"LAB_MODEL": HAIKU})
    assert done.returncode == 0, done.stderr
    write, *reads = json.loads(done.stdout)
    assert write > 1 and all(0 < read < 1 for read in reads)


# ── 결과와 기록 ─────────────────────────────────────────────────
@pytest.fixture(params=["call", "stream"])
def send(request):
    """call()과 stream()으로 똑같이 확인한다."""
    if request.param == "call":
        return llm.call
    return lambda *a, **k: list(llm.stream(*a, **k))[-1]


def test_input_is_the_whole_input(api, log, send, used):
    api.say("답", usage=used(120, 400, 24_000, 40))
    result = send("질문")
    assert (result.input_tokens, result.cache_write_tokens, result.cache_read_tokens) == (24_520, 400, 24_000)
    assert result.cost_usd == pytest.approx((120 * 0.1 + 400 * 0.125 + 24_000 * 0.01 + 40 * 0.5) / 1e6)
    [line] = log()
    assert (line["input_tokens"], line["cache_write_tokens"], line["cache_read_tokens"]) == (24_520, 400, 24_000)
    assert line["cost_usd"] == pytest.approx(result.cost_usd) and line["usage"]["input_tokens"] == 120


def test_answer_without_cache_numbers_is_zero(api, log, send):
    api.say("답", usage={"input_tokens": 1000, "output_tokens": 200})
    result = send("질문")
    assert (result.input_tokens, result.cache_write_tokens, result.cache_read_tokens) == (1000, 0, 0)
    assert (log()[0]["cache_write_tokens"], log()[0]["cache_read_tokens"]) == (0, 0)


def test_unknown_is_null_not_zero(api, log):
    api.fail(400, "invalid_request_error")
    with pytest.raises(Exception):
        llm.call("질문")
    [line] = log()
    assert [line[k] for k in ("input_tokens", "cache_write_tokens", "cache_read_tokens", "cost_usd")] == [None] * 4


def test_stopped_stream_keeps_what_it_knows(api, log, used):
    api.say("답이 이어지다가 멈춘다", usage=used(120, 400, 24_000, 40))
    items = llm.stream("질문")
    next(items)
    items.close()
    [line] = log()
    assert (line["ok"], line["input_tokens"], line["cache_write_tokens"], line["cache_read_tokens"], line["cost_usd"]) \
        == (False, 24_520, 400, 24_000, None)


# ── 긴 시스템 프롬프트 ───────────────────────────────────────────
@pytest.mark.parametrize("system", [LONG, [{"type": "text", "text": "짧은 규칙"}, {
    "type": "text", "text": LONG, "cache_control": {"type": "ephemeral"}}]], ids=["글", "블록"])
def test_long_system_is_sent_whole_but_logged_short(api, log, send, system):
    send("질문", system=system)
    assert api.requests[0]["system"] == system
    raw = log.raw()
    assert "긴 규정이다" not in raw and hashlib.sha256(LONG.encode()).hexdigest() in raw and str(len(LONG)) in raw
    assert isinstance(system, str) or "짧은 규칙" in raw


def test_short_system_is_logged_as_before(api, log):
    llm.call("질문", system="규칙")
    assert log()[0]["system"] == "규칙"


def test_log_text_off_hides_blocks_too(api, log, monkeypatch):
    monkeypatch.setattr(config, "LOG_TEXT", False)
    llm.call("질문", system=[{"type": "text", "text": "비밀 규칙"}])
    assert log()[0]["system"] is None and "비밀" not in log.raw()
