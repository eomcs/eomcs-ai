"""9장 인수 테스트: 제공사별 어댑터가 실제로 보내는 요청, 오류, 기록(약속 파일 9-4)."""
import json
from contextlib import closing

import pytest

import assistant
import config
import tools
from conversation import Conversation
from failures import API_ERRORS, kind_of
from llm import CallLimitError
from portable import ModelTurn, Note, Results, ToolResult, User, answer
from providers import make_provider

MINE = "20261203-1188"
ASKED = [User("안녕하세요"), Note("[앱 알림] 오늘은 수요일이다.")]


def step(name: str, items=ASKED, **options):
    return make_provider(name).step(assistant.SYSTEM, items, **options)


# ── Anthropic: 도우미와 같은 요청 ────────────────────────────────────
def test_anthropic_sends_what_v6_sends(api, login):
    """다르면 점수의 차이가 모델 때문인지 요청 때문인지 모른다. 사고 블록의 서명까지 견준다."""
    asked = [{"type": "thinking", "thinking": "", "signature": "서명"},
             {"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": MINE}}]
    question = f"주문번호 {MINE} 언제 와요?"
    sent = []
    for run in (lambda: list(assistant.stream_reply(Conversation(assistant.SYSTEM), question, session=login())),
                lambda: answer(make_provider("anthropic"), question, login(), rules=assistant.SYSTEM)):
        api.reset()
        api.say(content=asked, stop_reason="tool_use")
        api.say("배송 준비 중입니다.")
        run()
        sent.append([{k: v for k, v in r.items() if k != "stream"} for r in api.requests])
    assert len(sent[1]) == 2 and sent[1] == sent[0]


# ── OpenAI ────────────────────────────────────────────────────
def test_openai_request(openai_api):
    got = step("openai")
    [request] = openai_api.requests
    assert openai_api.paths == ["/v1/responses"], "Chat Completions나 다른 주소로 보냈다"
    assert (request["model"], request["max_output_tokens"]) == (config.OPENAI_MODEL, config.MAX_TOKENS)
    assert [(i["role"], i["content"]) for i in request["input"]] == [
        ("developer", assistant.SYSTEM), ("user", "안녕하세요"), ("developer", "[앱 알림] 오늘은 수요일이다.")]
    assert "instructions" not in request, "규칙을 두 번 보낸다"
    assert [t["name"] for t in request["tools"]] == [t["name"] for t in tools.TOOLS]
    assert request["reasoning"]["effort"] == config.OPENAI_EFFORT
    assert (got.provider, got.model, got.served_model, got.request_id) == (
        "openai", config.OPENAI_MODEL, "gpt-6-luna-served", "req_openai_fake")


def test_customers_words_are_not_stored(openai_api):
    step("openai")
    [request] = openai_api.requests
    assert request["store"] is False, "적지 않으면 응답이 제공사에 보관된다"
    assert "reasoning.encrypted_content" in request["include"]


def test_tools_off_keeps_the_definitions(openai_api):
    """정의를 빼면 앞부분이 달라져 캐시가 깨진다."""
    step("openai"), step("openai", tools=False)
    first, second = openai_api.requests
    assert (first["tool_choice"], second["tool_choice"]) == ("auto", "none") and first["tools"] == second["tools"]


def test_items_go_back_exactly_as_received(openai_api):
    """SDK의 객체를 옮기면 받지 않은 칸이 null로 붙는다. 서버가 모르는 칸이면 400이다."""
    received = [openai_api.thought("암호문"), openai_api.call("get_order", {"order_id": MINE})]
    openai_api.say(*received)
    first = step("openai")
    step("openai", [*ASKED, ModelTurn(first), Results((ToolResult("call_A", "{}"),))])
    assert openai_api.requests[1]["input"][3:5] == received


# ── 내 컴퓨터의 서버 ───────────────────────────────────────────────
def test_local_request(openai_api):
    got = step("local")
    [request] = openai_api.requests
    assert openai_api.paths == ["/local/v1/responses"] and request["model"] == config.LOCAL_MODEL
    assert request["instructions"] == assistant.SYSTEM and "store" not in request and "include" not in request
    assert "reasoning" not in request  # LOCAL_EFFORT가 비었다
    assert json.dumps(request, ensure_ascii=False).count("시행 중'이 아니거나") == 1, "규칙을 두 번 보낸다"
    assert (got.cost_usd, got.input_tokens) == (0, 1000)


def test_openai_key_does_not_go_to_another_server(openai_api):
    step("openai"), step("local")
    first, second = (json.dumps(h) for h in openai_api.headers)
    assert "fake-openai-key" in first and "fake-openai-key" not in second


def test_local_model_does_not_change_the_price_table(openai_api, monkeypatch, run_python):
    """유료 모델과 이름이 같아도, 요금은 어느 서버에 보냈는가로 정해진다."""
    done = run_python("import config\nprint(config.PRICES['gpt-6-luna']['input'])", env={"LAB_LOCAL_MODEL": "gpt-6-luna"})
    assert float(done.stdout) > 0, "내 컴퓨터의 모델이 단가표를 덮어썼다"
    monkeypatch.setattr(config, "LOCAL_MODEL", "gpt-6-luna")
    before = json.dumps(config.PRICES)
    assert step("local").cost_usd == 0 and step("openai").cost_usd == pytest.approx(0.0002)
    assert json.dumps(config.PRICES) == before


def test_local_does_not_retry(openai_api):
    openai_api.fail(500)
    with pytest.raises(API_ERRORS):
        step("local")
    assert len(openai_api.requests) == 1


# ── 안전장치는 제공사를 가리지 않는다 ─────────────────────────────────
def test_unknown_price_is_not_sent(openai_api, monkeypatch):
    monkeypatch.setattr(config, "OPENAI_MODEL", "gpt-99")
    with pytest.raises(ValueError):
        step("openai")
    assert openai_api.requests == []


def test_call_limit_counts_every_provider_together(run_python, api, openai_api):
    done = run_python("""
import config
config.MAX_CALLS_PER_RUN = 2
config.LOG_PATH = __import__("pathlib").Path(__import__("os").environ["LAB_ACCEPTANCE_TMP"]) / "x.jsonl"
from llm import CallLimitError
from portable import User
from providers import make_provider
for name in ("anthropic", "openai", "local"):
    try:
        make_provider(name).step("규칙", [User("안녕")])
        print(name, "보냄")
    except CallLimitError:
        print(name, "막힘")
""")
    assert done.stdout.splitlines() == ["anthropic 보냄", "openai 보냄", "local 막힘"], done.stdout + done.stderr
    assert (len(api.requests), len(openai_api.requests)) == (1, 1)


def test_provider_without_a_key(monkeypatch, run_python):
    """OpenAI 계정이 없는 사람도 같은 코드를 쓴다."""
    monkeypatch.delenv("OPENAI_API_KEY")
    done = run_python("from providers import make_provider\nfor n in ('anthropic', 'openai', 'local'):\n    print(make_provider(n).settings()['provider'])")
    assert done.stdout.split() == ["anthropic", "openai", "local"], done.stderr


def test_unknown_provider():
    with pytest.raises(ValueError):
        make_provider("모르는곳")


# ── 실패 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("status, code, kind, sent", [
    (429, "insufficient_quota", "ours", None), (429, "rate_limit_exceeded", "limit", 3), (500, "server_error", "temporary", 3),
    (401, "invalid_api_key", "ours", 1), (400, "invalid_request_error", "ours", 1), (404, "model_not_found", "ours", 1)])
def test_failures_sort_into_the_same_four(openai_api, status, code, kind, sent):
    openai_api.fail(status, code)
    with pytest.raises(API_ERRORS) as caught:
        step("openai")
    assert kind_of(caught.value) == kind
    if sent:  # 다시 시도하는 것은 SDK뿐이다
        assert len(openai_api.requests) == sent


def test_lost_connection_is_temporary(openai_api):
    openai_api.drop()
    with pytest.raises(API_ERRORS) as caught:
        step("openai")
    assert kind_of(caught.value) == "temporary"


def test_bug_is_not_an_api_error():
    assert not issubclass(KeyError, API_ERRORS) and not issubclass(CallLimitError, API_ERRORS)


# ── 기록 ──────────────────────────────────────────────────────
def test_log_has_the_same_columns(api, openai_api, log):
    step("anthropic"), step("openai"), step("local")
    openai_api.fail(400, "bad", times=1)
    with pytest.raises(API_ERRORS):
        step("openai")
    claude, gpt, local, failed = log()
    assert [r["purpose"] for r in (claude, gpt, local, failed)] == [
        "portable-anthropic", "portable-openai", "portable-local", "portable-openai"]
    assert set(claude) - {"provider"} <= set(gpt) and set(gpt) == set(failed)
    assert [r["provider"] for r in (gpt, local, failed)] == ["openai", "local", "openai"]
    assert (gpt["ok"], gpt["usable"], gpt["status"], gpt["input_tokens"], gpt["request_id"]) == (True, True, "ok", 1000, "req_openai_fake")
    assert gpt["cost_usd"] == pytest.approx(0.0002) and local["cost_usd"] == 0
    assert (failed["ok"], failed["status_code"], failed["cost_usd"], failed["input_tokens"]) == (False, 400, None, None)


def test_log_does_not_carry_the_handbook_or_the_key(openai_api, log):
    step("openai")
    assert len(log.raw()) < 10_000 and "fake-openai-key" not in log.raw() and "안녕하세요" in log.raw()


def test_log_text_off(openai_api, log, monkeypatch):
    monkeypatch.setattr(config, "LOG_TEXT", False)
    openai_api.say("비밀 답")
    step("openai", [User("비밀 질문")])
    openai_api.fail(400, "bad", times=1)
    with pytest.raises(API_ERRORS):
        step("openai", [User("비밀 질문")])
    assert "비밀" not in log.raw() and "가짜 오류" not in log.raw() and len(log()) == 2
