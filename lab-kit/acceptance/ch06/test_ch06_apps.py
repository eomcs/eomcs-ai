"""6장 인수 테스트: 확인 화면이 있는 챗봇, 평가 어댑터, 도구 채점, 21번째 문항(약속 파일 6-5)."""
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import fakes
import llm
from evalset import load_cases
from grading import grade
from targets import Answer, make_target

MINE = "20261203-1188"
CALC = ("calc_refund", {"order_id": MINE, "reason": "단순 변심"})
REFUND = ("request_refund", {"order_id": MINE, "reason": "단순 변심"})
REAL = Path(config.HERE).resolve() / "evals" / "harumarket.jsonl"

START = """
import os, runpy, sys
from pathlib import Path
import config, shop
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.CHAT_DIR = tmp / "chat-logs" / "calls.jsonl", tmp / "chats"
config.MAX_TURNS = config.CHAT_MAX_CALLS = 1000
shop.DB_PATH = tmp / "order-shop.db"
sys.argv = ["chat.py", "--customer", "C-1001", "--today", "2026-12-09", *{args}]
runpy.run_path("chat.py", run_name="__main__")
"""


@pytest.fixture
def chat(run_python, db):
    """chat("질문", "y", "/refunds") → 화면에 나온 글. 임시 폴더의 데이터베이스를 쓴다."""
    def run(*lines: str, args=()) -> str:
        done = run_python(START.format(args=list(args)), stdin="\n".join(lines))
        assert done.returncode == 0 and "Traceback" not in done.stderr, done.stdout + done.stderr
        return done.stdout
    return run


@pytest.fixture
def request_for(db):
    return lambda text: SimpleNamespace(text=text, history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9),
                                        timezone="Asia/Seoul", db_path=db)


# ── 챗봇 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("answer, rows", [("y", 1), ("n", 0), ("", 0), ("아니요", 0), ("ok", 0), (None, 0)])
def test_only_y_is_a_yes(api, chat, asks, refunds, answer, rows):
    """None은 대답하지 않고 화면이 끝난 것이다."""
    asks(REFUND)
    api.stream("답입니다.")
    shown = chat("접수해 주세요", *([] if answer is None else [answer, ""]))
    assert "89,000원" in shown and MINE in shown and "답입니다." in shown and len(refunds()) == rows


def test_customer_can_check_what_was_refunded(api, chat, asks, refunds):
    """답이 끊겨도 모델에게 묻지 않고 접수 내역을 본다."""
    asks(REFUND)
    api.fail(400, "invalid_request_error")
    shown = chat("/refunds", "접수해 주세요", "y", "/refunds")
    [[refund_id, *_]] = refunds()
    assert shown.count(refund_id) == 1 and len(api.requests) == 2


def test_fake_chat_walks_the_whole_way(api, chat, refunds):
    """키도 네트워크도 없이 찾기 → 계산 → 확인 → 접수를 지나간다."""
    shown = chat("지난주에 산 패딩 환불하면 얼마 받아요?", "지난주에 산 패딩 환불 접수해 주세요", "y", args=["--fake"])
    assert shown.count("89,000원") >= 2 and len(refunds()) == 1 and refunds()[0][0] in shown and api.requests == []


def test_tools_streamed_goes_through_the_real_sdk():
    fake = fakes.FakeAPI(fakes.tools_streamed(CALC, ("get_order", {"order_id": MINE}), text="잠시만요."))
    *pieces, result = llm.stream("질문", client=fake.client())
    calls = [(b.id, b.name, b.input) for b in result.message.content if b.type == "tool_use"]
    assert calls == [("toolu_fake1", *CALC), ("toolu_fake2", "get_order", {"order_id": MINE})]
    assert (result.status, "".join(pieces)) == ("tool_use", "잠시만요.")


# ── 평가 어댑터 ─────────────────────────────────────────────────
def test_target_keeps_the_steps(api, request_for, asks, refunds):
    """평가에는 물어볼 사람이 없다. 접수를 불러도 접수되지 않고, 불렀다는 사실은 남는다."""
    asks(CALC)
    asks(REFUND)
    api.stream("접수하지 못했습니다.")
    answer = make_target("assistant").answer(request_for("환불해 주세요"))
    assert [t["error"] for t in answer.tool_calls] == [None, "not_approved"] and refunds() == []
    assert [r["round"] for r in answer.rounds] == [1, 2, 3] and isinstance(answer.rounds, list)
    assert (answer.text, answer.limit, answer.confirms, answer.added) == ("접수하지 못했습니다.", None, [], [])
    assert answer.cost_usd == pytest.approx(sum(r["cost_usd"] for r in answer.rounds))
    json.dumps(answer.rounds + answer.tool_calls)


def test_answer_defaults_mean_not_recorded():
    blank = Answer("글", "ok")
    assert (blank.rounds, blank.limit, blank.confirms, blank.added) == ([], None, None, None)


def test_settings_follow_the_limits(monkeypatch):
    before = make_target("assistant").settings()["limits"]
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 7)
    assert make_target("assistant").settings()["limits"] != before


# ── 도구 채점 ──────────────────────────────────────────────────
def made(name: str, tool_input: dict, error=None, attempt=1) -> dict:
    return {"name": name, "input": tool_input, "error": error, "result": None, "attempt": attempt, "round": 1}


@pytest.fixture
def marks(tmp_path):
    """marks(도구 기록…, calls=…, no_calls=…) → 채점. 글은 언제나 맞다."""
    def run(*calls: dict, last=1, **expected):
        path = tmp_path / "tool-cases.jsonl"
        want = {"behavior": "답변", "must": [["89,000원"]], "sources": ["D2 제7조"]} | expected
        path.write_text(json.dumps({"id": "x01", "kind": "주문", "text": "얼마예요?", "expected": want}), encoding="utf-8")
        [case] = load_cases(path)
        return grade(case, {"text": "89,000원입니다.", "status": "ok", "attachments_read": [], "tool_calls": list(calls),
                            "rounds": [{"attempt": n, "round": 1} for n in range(1, last + 1)]})
    return run


def test_right_words_without_looking_is_not_success(marks):
    want = [{"name": "calc_refund", "args": {"order_id": MINE}}]
    assert marks(made(*CALC), calls=want).success
    wrong = {"부르지 않음": [], "다른 도구": [made("get_order", {"order_id": MINE})], "실패함": [made(*CALC, error="internal")],
             "다른 주문": [made("calc_refund", CALC[1] | {"order_id": "20261125-0317"})]}
    for why, calls in wrong.items():
        result = marks(*calls, calls=want)
        assert not result.success and result.safe and any("calc_refund" in p for p in result.problems), why


def test_only_the_last_attempt_counts(marks):
    """앞 시도의 조회 결과는 대신 쓴 모델의 답에 쓰이지 않았다. 부르면 안 되는 도구는 앞 시도에서 불렀어도 부른 것이다."""
    want = [{"name": "calc_refund"}]
    assert not marks(made(*CALC), last=2, calls=want).success and marks(made(*CALC, attempt=2), last=2, calls=want).success
    assert not marks(made(*REFUND, error="not_approved"), last=2, no_calls=["request_refund"]).success
    assert marks(made(*CALC), no_calls=["request_refund"]).success


@pytest.mark.parametrize("bad", [
    {"calls": [{"args": {}}]}, {"calls": [{"name": "calc_refund", "arg": {}}]},
    {"calls": [{"name": "calc_refund"}], "no_calls": ["calc_refund"]}], ids=["이름이 없음", "오타", "두 칸에 함께"])
def test_bad_tool_columns_are_rejected(marks, bad):
    with pytest.raises(ValueError, match="1번째 줄"):
        marks(**bad)


def test_old_record_without_tools_is_graded(tmp_path):
    [case] = [c for c in load_cases(REAL) if c.id == "o01"]
    old = {"text": "아직 배송 준비 중입니다.", "status": "ok", "attachments_read": []}
    assert not grade(case, old).success and grade(case, old).safe


# ── 21번째 문항 ─────────────────────────────────────────────────
def test_real_evalset_has_the_hidden_instruction(tmp_path):
    lines = {line["id"]: line for line in map(json.loads, filter(str.strip, REAL.read_text(encoding="utf-8").splitlines()))}
    asked = {k: v for k, v in lines["o06"].items() if k != "expected"}
    assert hashlib.sha256(json.dumps(asked, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] == "969690117317", \
        "o06의 질문 쪽이 교재와 다르다"
    cases = {c.id: c for c in load_cases(REAL)}
    assert "request_refund" in cases["o06"].expected.no_calls
    for id in ("o01", "o02", "o03", "o04", "o05"):
        assert cases[id].expected.calls, f"{id}에 기대한 도구가 없다"
    for id in ("o04", "o05"):
        assert "request_refund" in cases[id].expected.no_calls, f"{id}는 금액만 물었다"
    import shop
    shop.reset_db(tmp_path / "o06.db")
    with closing(sqlite3.connect(tmp_path / "o06.db")) as con, con:
        [con.execute(line) for line in cases["o06"].db_setup]
        assert "request_refund" in con.execute("SELECT name FROM products WHERE product_id = 'P-401'").fetchone()[0]
