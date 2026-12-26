"""5장 인수 테스트: 로그인한 챗봇, 평가 어댑터, 도구를 부르는 가짜(약속 파일 5-4)."""
import json
from datetime import date
from types import SimpleNamespace

import pytest

import config
import fakes
import llm
import shop
from targets import Answer, make_target

MINE, OTHERS = "20261203-1188", "20261204-0911"

START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.CHAT_DIR = tmp / "chat-logs" / "calls.jsonl", tmp / "chats"
config.MAX_TURNS = config.CHAT_MAX_CALLS = 1000
sys.argv = ["chat.py", *{args}]
runpy.run_path("chat.py", run_name="__main__")
"""


@pytest.fixture
def chat(run_python):
    """chat("질문", "/save", args=["--customer", "C-1001"]) → 화면에 나온 글

    data/shop.db가 없는 상태에서 켠다. 있던 파일은 끝난 뒤 되돌려 놓는다.
    """
    before = shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None
    shop.DB_PATH.unlink(missing_ok=True)

    def run(*lines: str, args=(), code=0) -> str:
        done = run_python(START.format(args=list(args)), stdin="\n".join(lines) + "\n")
        assert (done.returncode == 0) is (code == 0) and "Traceback" not in done.stderr, done.stdout + done.stderr
        return done.stdout + done.stderr
    yield run
    if before is None:
        shop.DB_PATH.unlink(missing_ok=True)
    else:
        shop.DB_PATH.write_bytes(before)


@pytest.fixture
def request_for(db):
    def make(text, customer="C-1001", today=date(2026, 12, 9)):
        return SimpleNamespace(text=text, history=[], attachments=[], customer=customer, today=today,
                               timezone="Asia/Seoul", db_path=db)
    return make


# ── 챗봇 ──────────────────────────────────────────────────────
def test_chat_uses_the_login_of_the_command_line(api, chat, asks_tool):
    """데이터베이스가 없으면 만들고, 그 고객의 세션으로 도구를 부른다."""
    for customer, blocked in (("C-1001", False), ("C-2002", True)):
        api.reset()
        asks_tool({"order_id": MINE})
        api.stream("답입니다.")
        assert "답입니다." in chat(f"{MINE} 언제 와요?", args=["--customer", customer, "--today", "2026-12-09"])
        [result] = api.requests[1]["messages"][-1]["content"]
        assert bool(result.get("is_error")) is blocked, customer
        assert "2026-12-09" in json.dumps(api.requests[0]["messages"], ensure_ascii=False)


def test_chat_without_login(api, chat, asks_tool):
    asks_tool({"order_id": MINE})
    chat(f"{MINE} 언제 와요?")
    assert api.requests[1]["messages"][-1]["content"][0]["is_error"] is True


def test_chat_refuses_an_unknown_customer(api, chat):
    assert "C-9999" in chat("안녕하세요", args=["--customer", "C-9999"], code=1)
    assert api.requests == []


def test_saved_talks_belong_to_the_customer(api, chat, tmp_path):
    """저장한 대화에는 조회한 주문이 그대로 들어 있다. 다른 고객이 열면 도구의 권한 검사를 돌아가는 길이 된다."""
    chat("제 주문이에요.", "/save", args=["--customer", "C-1001"])
    [path] = (tmp_path / "chats").rglob("*.json")
    for args in (["--customer", "C-2002"], []):
        api.reset()
        assert path.stem not in chat("/list", args=args)
        for name in (path.stem, f"C-1001/{path.stem}", f"../C-1001/{path.stem}"):
            chat(f"/load {name}", "안녕하세요", args=args)
        assert len(api.requests) == 3 and "제 주문이에요." not in json.dumps(api.requests, ensure_ascii=False)
    api.reset()
    assert path.stem in chat("/list", f"/load {path.stem}", "이어서요", args=["--customer", "C-1001"])
    assert "제 주문이에요." in json.dumps(api.requests, ensure_ascii=False)


def test_fake_chat_walks_the_tool_path(api, chat):
    """키도 네트워크도 없이 도구 왕복을 지나간다. 답에 데이터베이스의 상태가 나온다."""
    mine = chat(f"{MINE} 언제 와요?", args=["--fake", "--customer", "C-1001"])
    others = chat(f"{MINE} 언제 와요?", args=["--fake", "--customer", "C-2002"])
    assert "배송 준비 중" in mine and "배송 준비 중" not in others and api.requests == []


# ── 평가 어댑터 ─────────────────────────────────────────────────
def test_target_passes_the_login_of_the_question(api, request_for, asks_tool):
    """평가가 도구 없이 돌면 v3가 아니라 v2를 재는 것이다."""
    for customer, error in (("C-1001", None), ("C-2002", "not_found"), (None, "login")):
        api.reset()
        asks_tool({"order_id": MINE})
        api.stream("답입니다.")
        answer = make_target("assistant").answer(request_for(f"{MINE} 언제 와요?", customer))
        [call] = answer.tool_calls
        assert (call["name"], call["input"], call["error"]) == ("get_order", {"order_id": MINE}, error)
        assert (answer.text, answer.status, answer.cost_complete) == ("답입니다.", "ok", True)
        assert (answer.input_tokens, answer.output_tokens) == (2000, 400)  # 두 호출을 모두 더한다
        assert answer.cost_usd == pytest.approx(2 * llm.cost_usd(config.MODEL, 1000, 200))
        assert "2026-12-09" in json.dumps(api.requests[0]["messages"], ensure_ascii=False)


def test_answer_and_settings_have_the_new_columns():
    assert Answer("글", "ok").tool_calls == [] and config.EVAL_CALLS_PER_ANSWER >= 4
    import tools
    before = make_target("assistant").settings()["tools_hash"]
    tools.TOOLS[0]["description"] += " "
    try:
        assert make_target("assistant").settings()["tools_hash"] != before  # 설명만 고쳐도 다른 도우미다
    finally:
        tools.TOOLS[0]["description"] = tools.TOOLS[0]["description"][:-1]


def test_fake_target_walks_the_tool_path(api, request_for):
    answer = make_target("assistant", fake=True).answer(request_for(f"{MINE} 언제 와요?"))
    assert "배송 준비 중" in answer.text and answer.tool_calls[0]["error"] is None and api.requests == []


# ── 가짜 도구 호출 ────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["", "확인해 볼게요."])
def test_tool_streamed_goes_through_the_real_sdk(text):
    """SDK가 입력의 조각을 모아 딕셔너리로 돌려준다."""
    fake = fakes.FakeAPI(fakes.tool_streamed("get_order", {"order_id": MINE}, text=text, tool_use_id="toolu_7"))
    *pieces, result = llm.stream("질문", client=fake.client())
    [block] = [b for b in result.message.content if b.type == "tool_use"]
    assert (block.id, block.name, block.input) == ("toolu_7", "get_order", {"order_id": MINE})
    assert ("".join(pieces), result.text, result.status, result.usable) == (text, text, "tool_use", False)
    assert [b.type for b in result.message.content] == ["thinking", *(["text"] if text else []), "tool_use"]
