"""4장 인수 테스트: 지금의 도우미를 실행기에 끼우는 어댑터(약속 파일 4-4)."""
import json
from datetime import date
from types import SimpleNamespace

import pytest

import assistant
import config
import llm
from targets import TARGETS, make_target


@pytest.fixture
def ask(tmp_path):
    """ask("질문", …) → 지금의 도우미의 Answer"""
    def run(text: str = "반품은 며칠까지 되나요?", *, history=(), attachments=()):
        request = SimpleNamespace(text=text, history=[SimpleNamespace(customer=c, assistant=a) for c, a in history],
                                  attachments=list(attachments), customer="C-1001", today=date(2026, 12, 9),
                                  timezone="Asia/Seoul", db_path=tmp_path / "shop.db")
        return make_target("assistant").answer(request)
    return run


def spoken(request: dict) -> list[dict]:
    """고객과 도우미가 주고받은 메시지. 뒤의 장에서 앱이 붙이는 알림(system)은 뺀다."""
    return [m for m in request["messages"] if m["role"] != "system"]


# ── 고객이 쓰는 그대로 ───────────────────────────────────────────
def test_answer_is_what_the_customer_saw(api, ask):
    api.stream("14일째까지 ", "됩니다.")
    answer = ask()
    assert (answer.text, answer.status, answer.detail) == ("14일째까지 됩니다.", "ok", "")
    assert (answer.model, answer.input_tokens, answer.output_tokens) == (config.MODEL, 1000, 200)
    assert answer.cost_usd == pytest.approx(llm.cost_usd(config.MODEL, 1000, 200)) and answer.cost_complete is True
    assert 0 <= answer.first_text <= answer.elapsed and answer.attachments_read == []


def test_history_comes_first_and_answers_do_not_mix(api, ask):
    ask("그럼 그건 교환도 되나요?", history=[("컵이 깨졌어요.", "죄송합니다.")])
    ask("회비는 얼마예요?")
    first, second = api.requests
    said = spoken(first)
    assert [m["role"] for m in said] == ["user", "assistant", "user"]
    assert "컵이 깨졌어요." in json.dumps(said[0], ensure_ascii=False)
    assert "죄송합니다." in json.dumps(said[1], ensure_ascii=False)
    assert said[2]["content"] == "그럼 그건 교환도 되나요?"
    assert [m["content"] for m in spoken(second)] == ["회비는 얼마예요?"]  # 앞 문항의 대화가 섞이지 않았다
    assert first["system"] == second["system"] == assistant.SYSTEM


def test_unread_attachment_is_told_without_its_name(api, ask, tmp_path):
    """이름이 mug-broken.jpg인 것을 알려 주면 사진을 보지 않고도 '깨진 머그컵'이라고 답할 수 있다."""
    answer = ask("컵이 이상하게 왔어요.", attachments=[tmp_path / "mug-broken.jpg"])
    [request] = api.requests
    assert "mug-broken" not in json.dumps(request, ensure_ascii=False) and answer.attachments_read == []
    assert spoken(request)[-1]["content"] == "컵이 이상하게 왔어요."  # 고객의 글은 그대로다
    assert request["system"].startswith(assistant.SYSTEM) and len(request["system"]) > len(assistant.SYSTEM)


# ── 실패도 결과다 ───────────────────────────────────────────────
@pytest.mark.parametrize("pieces, stop_reason, status", [
    (["환불이 ", "가능"], "max_tokens", "truncated"), (["그건"], "refusal", "refused"), ([], "end_turn", "empty"),
    (["확인"], "pause_turn", "error")])
def test_unusable_answer_has_its_own_status(api, ask, pieces, stop_reason, status):
    api.stream(*pieces, stop_reason=stop_reason)
    answer = ask()
    assert answer.status == status and answer.detail and answer.cost_complete is True
    assert answer.text.startswith("".join(pieces)) and assistant.NOTICES["unusable"] in answer.text  # 끊긴 글과 안내 둘 다


def test_timeout_and_other_errors_are_told_apart(api, ask, monkeypatch):
    monkeypatch.setattr(config, "TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(config, "CONNECT_TIMEOUT_SECONDS", 0.2)
    monkeypatch.setattr(config, "MAX_RETRIES", 0)
    api.stream("늦은 답", thinking=1.0)  # 열린 뒤 1초 동안 아무것도 오지 않는다
    slow = ask()
    api.fail(401, "authentication_error")
    wrong = ask()
    assert (slow.status, wrong.status) == ("timeout", "error")
    for answer in (slow, wrong):
        assert answer.text and answer.detail and answer.model is None
        assert (answer.cost_usd, answer.input_tokens, answer.output_tokens, answer.cost_complete) == (None, None, None, False)


def test_broken_answer_keeps_what_was_seen(api, ask):
    api.stream("반품은 7일 ", "안에", error="overloaded_error")
    answer = ask()
    assert answer.status == "error" and answer.text.startswith("반품은 7일 안에") and answer.cost_usd is None


def test_fallback_cost_is_partly_unknown(api, ask):
    """대신 쓴 모델의 비용만 안다. 앞의 실패한 호출이 얼마였는지는 모른다."""
    api.fail(529, "overloaded_error", times=config.MAX_RETRIES + 1)
    api.stream("14일째까지입니다.")
    answer = ask()
    assert (answer.status, answer.model) == ("ok", config.FALLBACK_MODEL)
    assert answer.cost_usd == pytest.approx(llm.cost_usd(config.FALLBACK_MODEL, 1000, 200)) and answer.cost_complete is False


def test_bug_is_not_counted_as_an_error_answer(ask, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("버그")
        yield
    monkeypatch.setattr(assistant, "stream_reply", broken)
    with pytest.raises(KeyError):
        ask()


# ── 설정과 이름 ─────────────────────────────────────────────────
def test_settings_tell_what_was_sent(api, ask, monkeypatch):
    before = make_target("assistant").settings()
    ask()
    sent = api.requests[0]
    assert (before["model"], before["max_tokens"], before["output_config"]) == (
        sent["model"], sent["max_tokens"], sent.get("output_config"))
    assert (before["version"], before["fallback_model"], before["fake"]) == (assistant.VERSION, config.FALLBACK_MODEL, False)
    assert make_target("assistant").name == assistant.VERSION and json.dumps(before)
    monkeypatch.setattr(config, "MODEL", config.FALLBACK_MODEL)
    monkeypatch.setattr(assistant, "SYSTEM", assistant.SYSTEM + "\n- 한 줄 더.")
    after = make_target("assistant").settings()
    assert after["model"] != before["model"] and after["system_hash"] != before["system_hash"]
    assert "한 줄 더" not in json.dumps(after, ensure_ascii=False)  # 글 대신 지문을 남긴다


def test_fake_target_needs_no_key_or_network(api, monkeypatch, tmp_path):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    target = make_target("assistant", fake=True)
    request = SimpleNamespace(text="질문", history=[], attachments=[], customer=None, today=date(2026, 12, 9),
                              timezone="Asia/Seoul", db_path=tmp_path / "shop.db")
    assert target.answer(request).status == "ok" and target.settings()["fake"] is True and api.requests == []


def test_unknown_name_lists_the_known_ones():
    assert "assistant" in TARGETS
    with pytest.raises(SystemExit) as caught:
        make_target("그런-도우미는-없다")
    assert "assistant" in str(caught.value)
