"""문제 은행: 고친 코드를 확인한다. 답이 적혀 있으니 원인을 적기 전에는 열지 않는다. AI에게도 읽히지 않는다.

uv run pytest ch10/bank/check_bank.py -k b03
"""
import importlib
import json
import sys
from datetime import date, datetime
from pathlib import Path

import anthropic
import httpx2
import pytest

import config
import shop
from tools import Session

sys.path.insert(0, str(Path(__file__).parent))
ORDER = {"order_id": "20261203-1188"}


def bug(name: str):
    return importlib.import_module(name)


def reply(*content: dict, stop: str = "end_turn") -> tuple[int, dict]:
    return 200, {"id": "msg_1", "type": "message", "role": "assistant", "model": config.MODEL, "content": list(content),
                 "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 100, "output_tokens": 20}}


def fail(status: int, kind: str) -> tuple[int, dict]:
    return status, {"type": "error", "error": {"type": kind, "message": "가짜 오류"}, "request_id": "req_1"}


def text(words: str) -> dict:
    return {"type": "text", "text": words}


THINKING = {"type": "thinking", "thinking": "", "signature": "sig_1"}


def use(id: str = "toolu_A", **value) -> dict:
    return {"type": "tool_use", "id": id, "name": "get_order", "input": value or ORDER}


class Server:
    """정해 둔 답을 차례로 돌려주는 가짜 서버. 마지막 답을 되풀이한다."""

    def __init__(self, *replies) -> None:
        self.replies, self.sent = list(replies), []
        transport = httpx2.MockTransport(self)
        self.client = anthropic.Anthropic(api_key="fake", max_retries=2,
                                          http_client=anthropic.DefaultHttpxClient(transport=transport))

    def __call__(self, request) -> httpx2.Response:
        self.sent.append(json.loads(request.content))
        status, body = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return httpx2.Response(status, json=body, headers={"request-id": "req_1", "retry-after-ms": "1"})


@pytest.fixture(autouse=True)
def log(tmp_path, monkeypatch) -> Path:
    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "calls.jsonl")
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 1_000_000)
    return config.LOG_PATH


@pytest.fixture
def session(tmp_path) -> Session:
    shop.reset_db(tmp_path / "shop.db")
    return Session("C-1001", date(2026, 12, 9), db_path=tmp_path / "shop.db")


def test_b01_text_comes_after_a_thinking_block():
    server = Server(reply(THINKING, text("앱의 주문 내역에서 봅니다.")))
    assert bug("b01_first_block").answer(server.client, "질문") == "앱의 주문 내역에서 봅니다."


def test_b01_refusal_is_not_an_answer():
    assert bug("b01_first_block").answer(Server(reply(stop="refusal")).client, "질문") is None


def test_b02_cut_answer_is_not_an_answer():
    server = Server(reply(text("단순 변심 반품은 받은 날부터"), stop="max_tokens"))
    assert bug("b02_short_answer").answer(server.client, "질문") is None


def test_b02_the_limit_leaves_room_for_thinking():
    server = Server(reply(text("14일째까지입니다.")))
    bug("b02_short_answer").answer(server.client, "질문")
    assert server.sent[0]["max_tokens"] >= 1024 and "세 문장" in server.sent[0]["system"]


def test_b03_the_answer_goes_back_as_received(session):
    first = [THINKING, text("확인해 볼게요."), use()]
    server = Server(reply(*first, stop="tool_use"), reply(text("아직 출고 전입니다.")))
    assert bug("b03_one_tool").answer(server.client, "20261203-1188 언제 와요?", session) == "아직 출고 전입니다."
    second = server.sent[1]
    assert second["messages"][1] == {"role": "assistant", "content": first}
    assert [b.get("tool_use_id") for b in second["messages"][2]["content"]] == ["toolu_A"] and second["tools"]


def test_b04_every_result_in_one_message(session):
    first = [use("toolu_A"), use("toolu_B", order_id="20261125-0317")]
    server = Server(reply(*first, stop="tool_use"), reply(text("두 주문을 확인했습니다.")))
    bug("b04_many_tools").answer(server.client, "제 주문 두 개 어떻게 됐어요?", session)
    question, asked, results = server.sent[1]["messages"]
    assert asked["content"] == first
    assert [b.get("tool_use_id") for b in results["content"][:2]] == ["toolu_A", "toolu_B"]


def test_b04_no_second_call_without_tools(session):
    server = Server(reply(text("안녕하세요.")))
    assert bug("b04_many_tools").answer(server.client, "안녕하세요", session) == "안녕하세요."
    assert len(server.sent) == 1


def test_b05_the_loop_has_an_end(session):
    server = Server(*[reply(use(), stop="tool_use")] * 12, reply(text("끝")))
    said = bug("b05_until_done").answer(server.client, "20261203-1188 언제 와요?", session)
    assert len(server.sent) <= config.MAX_TOOL_ROUNDS + 1
    assert server.sent[-1]["tool_choice"] == {"type": "none"} and said.strip()  # 고객은 빈 화면을 보지 않는다


def test_b06_only_the_sdk_tries_again():
    server = Server(fail(529, "overloaded_error"))
    with pytest.raises(anthropic.APIStatusError):
        bug("b06_retry").answer(server.client, "질문")
    assert len(server.sent) == 3


def test_b06_a_wrong_request_is_sent_once():
    server = Server(fail(400, "invalid_request_error"))
    with pytest.raises(anthropic.BadRequestError):
        bug("b06_retry").answer(server.client, "질문")
    assert len(server.sent) == 1


def test_b07_the_next_turn_only_adds():
    build = bug("b07_today").build_request
    first = build([], "반품은 며칠까지예요?", datetime(2026, 12, 9, 10, 0, 0))
    history = first["messages"] + [{"role": "assistant", "content": [text("14일째까지입니다.")]}]
    second = build(history, "배송비는요?", datetime(2026, 12, 9, 10, 3, 0))
    assert first["system"] == second["system"] and second["messages"][:len(history)] == history
    assert "2026-12-09" in json.dumps(second, ensure_ascii=False)  # 날짜는 여전히 알려 준다


def test_b08_the_customer_comes_from_the_session(tmp_path):
    shop.reset_db(tmp_path / "shop.db")
    other = Session("C-2002", date(2026, 12, 9), db_path=tmp_path / "shop.db")
    module = bug("b08_find_order")
    block = module.handle(ORDER | {"customer_id": "C-1001"}, "toolu_A", other)
    assert block.get("is_error") is True and "패딩" not in block["content"]
    assert "customer_id" not in json.dumps(module.GET_ORDER)


def test_b09_my_own_bug_is_not_hidden():
    server = Server(reply(text("안녕하세요.")))
    with pytest.raises(KeyError):
        bug("b09_always_answer").answer(server.client, "안녕하세요", {"id": "C-1001"})
    assert server.sent == []


def test_b09_each_failure_has_its_own_words_and_a_log_line(log):
    answer = bug("b09_always_answer").answer
    bad_key = answer(Server(fail(401, "authentication_error")).client, "질문", {"name": "김하늘"})
    busy = answer(Server(fail(529, "overloaded_error")).client, "질문", {"name": "김하늘"})
    assert "잠시 뒤" in busy and "잠시 뒤" not in bad_key  # 키가 틀린 것은 기다려도 풀리지 않는다
    lines = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    assert [r["status_code"] for r in lines] == [401, 529]


@pytest.fixture
def price(monkeypatch):
    """단가가 바뀌어도 기대값이 그대로이게, 이 시험이 쓰는 단가를 정해 둔다."""
    monkeypatch.setitem(config.PRICES, "claude-haiku-5-5", {
        "input": 0.10, "output": 0.50, "cache_read": 0.1, "long": {"over": 100_000, "input": 0.50, "output": 2.50}})
    monkeypatch.setattr(config, "USD_TO_KRW", 1400)


def test_b10_thinking_is_already_in_the_output(price):
    usage = {"input_tokens": 1000, "output_tokens": 200, "output_tokens_details": {"thinking_tokens": 150}}
    assert round(bug("b10_cost").cost_krw("claude-haiku-5-5", usage), 2) == 0.28


def test_b10_cache_tokens_have_their_own_price(price):
    cost = bug("b10_cost").cost_krw
    write = {"input_tokens": 0, "cache_creation_input_tokens": 24_568, "cache_read_input_tokens": 0, "output_tokens": 166}
    read = {"input_tokens": 0, "cache_creation_input_tokens": 262, "cache_read_input_tokens": 24_568, "output_tokens": 121}
    assert (round(cost("claude-haiku-5-5", write), 2), round(cost("claude-haiku-5-5", read), 2)) == (4.42, 0.47)
