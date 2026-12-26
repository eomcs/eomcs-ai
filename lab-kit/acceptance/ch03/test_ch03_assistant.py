"""3장 인수 테스트: 대화를 이어 가며 흘려 답하는 도우미 v2(약속 파일 3-6).

상태표의 줄마다 셋을 함께 본다: 고객이 보는 것, 대화 기록에 남는 것, 호출 기록에 남는 것.
"""
import _thread
import dataclasses
import json
import re
import signal
import threading
import time

import pytest

import assistant
import config
import llm
from conversation import Conversation
from failures import LIMIT, OURS, TEMPORARY, UNUSABLE

LEAKS = re.compile(r"Error|\b[45]\d\d\b|가짜 오류")  # 고객에게 보이면 안 되는 것


def tries() -> int:
    """SDK가 한 호출에 보내는 요청 수."""
    return config.MAX_RETRIES + 1


def ask(conversation: Conversation, question: str = "반품은 언제까지 돼요?", **options) -> tuple[list[str], assistant.Reply]:
    items = list(assistant.stream_reply(conversation, question, **options))
    assert isinstance(items[-1], assistant.Reply) and all(isinstance(item, str) for item in items[:-1])
    return items[:-1], items[-1]


def models_called(api) -> list[str]:
    return [request["model"] for request in api.requests]


@pytest.fixture
def talk() -> Conversation:
    """한 턴을 마친 대화."""
    conversation = Conversation(assistant.SYSTEM)
    conversation.add_turn("머그컵이 깨져서 왔어요.", [{"type": "text", "text": "속상하셨겠습니다."}])
    return conversation


def nothing_added(talk: Conversation) -> None:
    """실패한 턴은 질문도 답도 기록에 남지 않는다."""
    assert [m["role"] for m in talk.messages] == ["user", "assistant"], "실패한 턴이 대화 기록에 남았다"
    assert talk.messages[0]["content"] == "머그컵이 깨져서 왔어요."


# ── 이름 ──────────────────────────────────────────────────────
def test_version_and_reply_columns():
    assert int(assistant.VERSION.removeprefix("v")) >= 2
    names = [f.name for f in dataclasses.fields(assistant.Reply)]
    assert names[:6] == ["text", "source", "result", "failure", "first_text", "elapsed"]
    reply = assistant.Reply("글", "model")
    assert (reply.first_text, reply.elapsed) == (None, None)


# ── 끝까지 받은 답 ─────────────────────────────────────────────
def test_answer_is_streamed_and_remembered(api, log, talk, system_text):
    before = [dict(m) for m in talk.messages]
    api.stream("네, ", "교환도 ", "됩니다.", thinking=0)
    pieces, reply = ask(talk, "그럼 그건 교환도 되나요?")
    assert len(pieces) > 1 and "".join(pieces) == reply.text == "네, 교환도 됩니다."
    assert (reply.source, reply.failure) == ("model", None) and isinstance(reply.result, llm.CallResult)
    assert 0 <= reply.first_text <= reply.elapsed
    # 앞의 대화를 모두 다시 보냈다
    assert api.requests[0]["stream"] is True and system_text(api.requests[0]) == assistant.SYSTEM
    assert api.requests[0]["messages"] == [*before, {"role": "user", "content": "그럼 그건 교환도 되나요?"}]
    # 글만이 아니라 블록을 통째로 남겼다
    assert talk.turns == 2 and talk.messages[:2] == before
    assert [block["type"] for block in talk.messages[-1]["content"]] == ["thinking", "text"]
    assert log()[0]["purpose"] == f"assistant-{assistant.VERSION}"


def test_next_question_carries_the_blocks_back(api):
    """받은 사고 블록을 서명까지 그대로 돌려보낸다."""
    conversation = Conversation(assistant.SYSTEM)
    api.stream("첫 답", thinking=0)
    ask(conversation, "첫 질문")
    ask(conversation, "둘째 질문")
    sent = api.requests[1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert [block["type"] for block in sent[1]["content"]] == ["thinking", "text"]
    assert (sent[1]["content"][0]["thinking"], sent[1]["content"][0]["signature"]) == ("", "sig_fake")


def test_system_prompt_comes_from_the_conversation(api, system_text):
    ask(Conversation("이 대화의 규칙"))
    assert system_text(api.requests[0]) == "이 대화의 규칙"


def test_two_customers_do_not_mix(api):
    """한 고객의 답이 나오는 중에 다른 고객이 묻는다."""
    first, second = Conversation(assistant.SYSTEM), Conversation(assistant.SYSTEM)
    api.stream("가의 ", "답")
    api.stream("나의 ", "답")
    a = assistant.stream_reply(first, "가의 질문")
    shown_a = [next(a)]
    b = assistant.stream_reply(second, "나의 질문")
    shown_b = [next(b)]
    shown_a += list(a)
    shown_b += list(b)
    assert (shown_a[-1].text, shown_b[-1].text) == ("가의 답", "나의 답")
    assert [m["content"] for m in first.messages[::2]] == ["가의 질문"]
    assert [m["content"] for m in second.messages[::2]] == ["나의 질문"]
    assert api.requests[1]["messages"] == [{"role": "user", "content": "나의 질문"}]


# ── 스트림이 열리기 전의 실패 ────────────────────────────────────
def test_fallback_before_the_stream_opens(api, log, talk):
    """턴의 시간에는 기본 모델이 실패하는 데 든 시간도 들어간다."""
    api.fail(529, "overloaded_error", wait_ms=200, times=tries())
    api.stream("대신 ", "답합니다.")
    pieces, reply = ask(talk)
    assert ("".join(pieces), reply.text, reply.source, reply.failure) == ("대신 답합니다.", "대신 답합니다.", "fallback", None)
    assert models_called(api) == [config.MODEL] * tries() + [config.FALLBACK_MODEL]
    assert talk.turns == 2
    waited = 0.2 * config.MAX_RETRIES
    assert waited <= reply.first_text <= reply.elapsed and reply.result.first_text < reply.first_text
    assert [line["purpose"] for line in log()] == [f"assistant-{assistant.VERSION}", f"assistant-{assistant.VERSION}-fallback"]


@pytest.mark.parametrize("setup, kind, error, both", [
    (lambda api: api.fail(529, "overloaded_error", times=50), TEMPORARY, "OverloadedError", True),
    (lambda api: api.fail(429, "rate_limit_error", times=50), LIMIT, "RateLimitError", True),
    (lambda api: api.fail(400, "invalid_request_error", times=50), OURS, "BadRequestError", False),
    (lambda api: api.drop(times=50), TEMPORARY, "APIConnectionError", False),
], ids=["둘 다 529", "둘 다 429", "400", "연결 실패"])
def test_notice_when_the_stream_never_opens(api, talk, setup, kind, error, both):
    setup(api)
    pieces, reply = ask(talk)
    assert pieces == []
    assert (reply.text, reply.source, reply.failure) == (assistant.NOTICES[kind], "notice", f"{kind}: {error}")
    assert (config.FALLBACK_MODEL in models_called(api)) is both
    assert reply.first_text is None and reply.elapsed is not None
    nothing_added(talk)


# ── 스트림이 열린 뒤의 실패 ──────────────────────────────────────
@pytest.mark.parametrize("pieces", [("단순 변심 ", "반품은"), ()], ids=["글을 보인 뒤", "글을 보이기 전"])
@pytest.mark.parametrize("how, kind, error", [
    ({"error": "overloaded_error"}, TEMPORARY, "APIStatusError"),
    ({"error": "rate_limit_error"}, LIMIT, "APIStatusError"),
    ({"cut": True}, TEMPORARY, "APIConnectionError"),
    ({"no_stop": True}, TEMPORARY, "APIConnectionError"),
], ids=["붐빔", "한도", "끊김", "message_stop 없음"])
def test_failure_after_opening(api, log, talk, pieces, how, kind, error):
    """다시 보내지도, 다른 모델로 바꾸지도 않는다. 보인 글은 그대로이고 안내가 따라온다. 비용은 모른다."""
    api.stream(*pieces, **how)
    shown, reply = ask(talk)
    assert "".join(shown) == "".join(pieces)
    assert (reply.text, reply.source, reply.failure) == (assistant.NOTICES[kind], "notice", f"{kind}: {error}")
    assert reply.result is None and not LEAKS.search(reply.text)
    assert (reply.first_text is None) is (not pieces)
    assert len(api.requests) == 1
    [line] = log()
    assert (line["ok"], line["cost_usd"], line["text"]) == (False, None, "".join(pieces) or None)
    nothing_added(talk)


@pytest.mark.parametrize("pieces, stop_reason, status", [
    (("환불이 ", "가능합니다."), "max_tokens", "truncated"),
    (("환불이 ",), "refusal", "refused"),
    ((), "refusal", "refused"),
    ((), "end_turn", "ok"),
], ids=["잘림", "도중에 거부", "처음부터 거부", "빈 답"])
def test_unusable_answer(api, talk, pieces, stop_reason, status):
    """종료 이유는 글이 나간 뒤에 온다. 비용은 안다."""
    api.stream(*pieces, stop_reason=stop_reason)
    shown, reply = ask(talk)
    assert "".join(shown) == "".join(pieces)
    assert (reply.text, reply.source, reply.failure) == (assistant.NOTICES[UNUSABLE], "notice", f"unusable: {status}")
    assert reply.result.status == status and reply.result.cost_usd > 0
    assert len(api.requests) == 1
    nothing_added(talk)


def test_failed_question_is_not_sent_again(api, talk):
    """실패한 질문이 기록에 남으면 다음 요청에 사용자 메시지가 둘 이어진다. API는 오류를 내지 않아 알아채기 어렵다."""
    api.stream("반품은", cut=True)
    ask(talk, "실패할 질문")
    ask(talk, "다시 묻는 질문")
    sent = api.requests[1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant", "user"]
    assert "실패할 질문" not in json.dumps(sent, ensure_ascii=False)


# ── 고객이 멈춤 ────────────────────────────────────────────────
def test_stop_while_showing_keeps_what_was_shown(api, log, talk):
    """화면이 조각을 찍는 중에 멈췄다."""
    api.stream(*["조각 "] * 200, thinking=0, gap=0.02)
    items = assistant.stream_reply(talk, "길게 말해 주세요.")
    shown = next(items) + next(items)
    items.close()
    assert talk.messages[2:] == [{"role": "user", "content": "길게 말해 주세요."},
                                 {"role": "assistant", "content": [{"type": "text", "text": shown}]}]
    assert api.hung_up.wait(5), "멈췄는데 연결을 닫지 않았다"
    assert (log()[-1]["ok"], log()[-1]["cost_usd"]) == (False, None)


def test_ctrl_c_while_waiting_keeps_what_was_shown(api, talk):
    """다음 조각을 기다리는 중에 Ctrl+C를 눌렀다. 멈춤은 안내로 바꾸지 않고 화면에 전한다."""
    api.stream(*["조각 "] * 200, gap=0.02)
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    timer = threading.Timer(0.4, _thread.interrupt_main)
    timer.start()
    shown = []
    try:
        with pytest.raises(KeyboardInterrupt):
            items = assistant.stream_reply(talk, "길게 말해 주세요.")
            try:
                for item in items:
                    shown.append(item)
            finally:
                items.close()
    finally:
        timer.cancel()
        signal.signal(signal.SIGINT, old)
    assert shown and all(isinstance(item, str) for item in shown)
    assert talk.turns == 2 and talk.messages[-1]["content"][0]["text"].startswith("조각")
    assert abs(len(talk.messages[-1]["content"][0]["text"]) - len("".join(shown))) <= len("조각 ")
    assert api.hung_up.wait(5), "멈췄는데 연결을 닫지 않았다"


def test_stop_before_any_text_leaves_nothing(api, talk):
    """생각하는 동안 멈췄다. 보여 준 글이 없으니 남길 것도 없다."""
    api.stream("늦은 답", thinking=3)
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    timer = threading.Timer(0.3, _thread.interrupt_main)
    timer.start()
    start = time.perf_counter()
    try:
        with pytest.raises(KeyboardInterrupt):
            ask(talk)
    finally:
        timer.cancel()
        signal.signal(signal.SIGINT, old)
    assert time.perf_counter() - start < 10
    nothing_added(talk)


def test_next_question_after_a_stop(api, talk):
    api.stream("아주 ", "긴 ", "답")
    items = assistant.stream_reply(talk, "멈출 질문")
    shown = next(items)
    items.close()
    ask(talk, "그거 말고요.")
    sent = api.requests[1]["messages"]
    assert [m["role"] for m in sent] == ["user", "assistant"] * 2 + ["user"]
    assert sent[3]["content"] == [{"type": "text", "text": shown}]


# ── 드러낼 것 ──────────────────────────────────────────────────
def test_bug_is_not_hidden_behind_a_notice(api, talk, monkeypatch):
    monkeypatch.setattr(config, "MODEL", "claude-단가-없는-모델")
    with pytest.raises(ValueError):
        ask(talk)
    assert api.requests == []
    nothing_added(talk)


def test_call_limit_is_raised_when_nothing_was_sent(api, talk, monkeypatch):
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 0)
    with pytest.raises(llm.CallLimitError):
        ask(talk)
    assert api.requests == []
    nothing_added(talk)


def test_call_limit_on_the_fallback_becomes_the_first_failure(api, run_python):
    """기본 모델은 이미 보냈다가 실패했다. 고객에게는 그 실패로 안내한다."""
    api.fail(529, "overloaded_error", times=50)
    done = run_python("import os, pathlib, config; config.MAX_CALLS_PER_RUN = 1\n"
                      "config.LOG_PATH = pathlib.Path(os.environ['LAB_ACCEPTANCE_TMP']) / 'calls.jsonl'\n"
                      "import assistant, conversation\n"
                      "talk = conversation.Conversation('규칙')\n"
                      "[reply] = assistant.stream_reply(talk, '질문')\n"
                      "print(reply.source, reply.text == assistant.NOTICES['temporary'], talk.turns, reply.failure)")
    assert done.stdout.startswith("notice True 0 temporary: OverloadedError"), done.stdout + done.stderr
    assert set(models_called(api)) == {config.MODEL}


# ── 호출마다 알리기 ─────────────────────────────────────────────
@pytest.mark.parametrize("setup, heard", [
    (lambda api: api.stream("답"), ["ok"]),
    (lambda api: api.fail(529, "overloaded_error", times=tries()), [None, "ok"]),
    (lambda api: api.fail(529, "overloaded_error", times=50), [None, None]),
    (lambda api: api.fail(400, "invalid_request_error"), [None]),
    (lambda api: api.stream("답이 ", error="overloaded_error"), [None]),
    (lambda api: api.stream("답이 ", no_stop=True), [None]),
    (lambda api: api.stream("답이 ", stop_reason="max_tokens"), ["truncated"]),
], ids=["정상", "대신 답함", "둘 다 실패", "400", "도중 오류", "message_stop 없음", "잘림"])
def test_on_call_hears_every_call_once(api, log, talk, setup, heard):
    """호출 기록 한 줄에 한 번. 비용을 모르는 호출은 None으로 알린다."""
    setup(api)
    calls = []
    ask(talk, on_call=calls.append)
    assert [call and call.status for call in calls] == heard
    assert [call and call.cost_usd for call in calls] == [line["cost_usd"] for line in log()]


def test_on_call_hears_a_stopped_call(api, talk):
    """멈춘 턴에는 Reply가 없다. 화면이 그 호출을 알 길은 on_call뿐이다."""
    api.stream(*["조각 "] * 50, gap=0.01)
    calls = []
    items = assistant.stream_reply(talk, "질문", on_call=calls.append)
    next(items)
    items.close()
    assert calls == [None]


def test_on_call_is_silent_when_nothing_was_sent(api, talk, monkeypatch):
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 0)
    calls = []
    with pytest.raises(llm.CallLimitError):
        ask(talk, on_call=calls.append)
    assert calls == [] and api.requests == []
