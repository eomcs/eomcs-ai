"""7장 인수 테스트: 챗봇의 첨부, 평가 어댑터, 영수증 읽기 기록, 새 문항(약속 파일 7-6)."""
import hashlib
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
import shop
from evalset import load_cases
from targets import Answer, make_target

MUG = "20261125-0317"
IMAGES = Path(shop.DATA_DIR) / "images"
LOCKED = Path(shop.DATA_DIR) / "docs" / "warranty-locked.pdf"
REAL = Path(config.HERE).resolve() / "evals" / "harumarket.jsonl"
CITED = {"type": "page_location", "cited_text": "밑창 분리·접착 불량 6개월 무상 수리", "document_index": 0,
         "document_title": "첨부 1", "start_page_number": 1, "end_page_number": 2, "file_id": None}
START = """
import os, runpy, sys
from pathlib import Path
import config, shop
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.CHAT_DIR = tmp / "chat-logs" / "calls.jsonl", tmp / "chats"
config.RECEIPTS_DIR, config.FAKE_RUNS_DIR = tmp / "receipts", tmp / "fake-runs"
config.MAX_TURNS = config.CHAT_MAX_CALLS = 1000
shop.DB_PATH = tmp / "order-shop.db"
{before}
sys.argv = [{file!r}, *{args}]
runpy.run_path({file!r}, run_name="__main__")
"""


@pytest.fixture
def program(run_python, db):
    """program("chat.py", 인자…, stdin=…) → 끝난 프로그램. 기록은 임시 폴더에 남는다."""
    def run(file: str, *args, stdin: str = "", before: str = ""):
        return run_python(START.format(file=file, args=[str(a) for a in args], before=before), stdin=stdin)
    return run


@pytest.fixture
def chat(program):
    def run(*lines: str, args=(), before: str = "") -> str:
        done = program("chat.py", "--customer", "C-1001", "--today", "2026-12-09", *args, stdin="\n".join(lines) + "\n", before=before)
        assert done.returncode == 0 and "Traceback" not in done.stderr, done.stdout + done.stderr
        return done.stdout
    return run


def refusal() -> str:
    """암호가 걸린 PDF를 올렸을 때 고객이 볼 말."""
    from attachments import AttachmentError, load
    with pytest.raises(AttachmentError) as caught:
        load(LOCKED)
    return str(caught.value)


def kinds(request: dict) -> list[list[str]]:
    """요청에 실린 질문마다 블록의 종류."""
    return [["text"] if isinstance(m["content"], str) else [b["type"] for b in m["content"]]
            for m in request["messages"] if m["role"] == "user"]


# ── 챗봇 ──────────────────────────────────────────────────────
def test_attached_file_goes_with_the_next_question_only(api, chat, form, statement):
    form(statement())
    api.stream("35,500원입니다.")
    api.stream("별말씀을요.")
    shown = chat(f"/attach {IMAGES / 'receipt-order.png'}", "얼마예요?", "고마워요")
    assert "첨부 1" in shown and "35,500원입니다." in shown and "별말씀을요." in shown and len(api.requests) == 3
    assert kinds(api.requests[1]) == [["text", "image", "text"]]
    assert kinds(api.requests[2]) == [["text", "image", "text"], ["text"]]  # 첫 사진은 앞 턴에 그대로, 새 질문에는 없다


def test_attach_does_not_call_the_model_and_says_why_not(api, chat):
    shown = chat(f"/attach {LOCKED}", "/attach 없는-파일.png", *[f"/attach {IMAGES / 'mug-broken.jpg'}"] * 4,
                 before="config.MAX_ATTACHMENTS = 3")
    assert api.requests == [] and "첨부 3" in shown and "첨부 4" not in shown and refusal() in shown


def test_file_waits_when_the_answer_failed(api, chat, form, statement):
    form(statement())
    api.fail(400, "invalid_request_error")
    form(statement())
    api.stream("이번에는 됩니다.")
    chat(f"/attach {IMAGES / 'receipt-order.png'}", "얼마예요?", "다시요")
    assert len(api.requests) == 4 and kinds(api.requests[3]) == [["text", "image", "text"]]


def test_source_is_shown_under_the_answer(api, chat):
    api.say(content=[{"type": "text", "text": "무상 수리입니다.", "citations": [CITED]}])
    shown = chat(f"/attach {Path(shop.DATA_DIR) / 'docs' / 'warranty-runningshoe.pdf'}", "무상이에요?")
    [line] = [line for line in shown.splitlines() if "[출처]" in line]
    assert "1쪽" in line and "밑창 분리" in line


def test_fake_chat_reads_a_photo_without_network(api, chat):
    shown = chat(f"/attach {IMAGES / 'receipt-order.png'}", "이거 뭐예요?", "/save", args=["--fake"])
    assert api.requests == [] and "notice" not in shown and "첨부 1" in shown


# ── 평가 어댑터 ─────────────────────────────────────────────────
@pytest.fixture
def request_for(db):
    return lambda text, *names: SimpleNamespace(
        text=text, history=[], attachments=[Path(shop.DATA_DIR) / n for n in names], customer="C-1001",
        today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=db)


def test_target_sends_the_attachments(api, request_for, form, system_text):
    form({"kind": "영수증 아님", "store": None, "order_id": None, "date": None, "lines": [], "item_total": None,
          "shipping_fee": None, "total": None})
    api.say(content=[{"type": "text", "text": "6개월 무상 수리입니다.", "citations": [CITED]}])
    names = ["images/mug-broken.jpg", "docs/warranty-runningshoe.pdf"]
    answer = make_target("assistant").answer(request_for("무상 수리 되나요?", *names))
    assert answer.attachments_read == names and answer.status == "ok" and answer.cost_complete is True
    assert len(answer.citations) == 1 and "1쪽" in answer.citations[0] and answer.input_tokens == 2000
    assert kinds(api.requests[1]) == [["text", "image", "text", "document", "text"]]
    texts = [b.get("text", "") + b.get("title", "") for m in api.requests[1]["messages"] if isinstance(m["content"], list)
             for b in m["content"]] + [system_text(api.requests[1])]
    assert "mug" not in "".join(texts) and "warranty" not in "".join(texts)


def test_target_does_not_claim_what_was_not_shown(api, request_for, form, statement):
    form(statement())
    api.fail(400, "invalid_request_error")
    answer = make_target("assistant").answer(request_for("얼마예요?", "images/receipt-order.png"))
    assert answer.status == "error" and answer.attachments_read == [] and answer.cost_complete is False


def test_refused_file_is_answered_without_the_model(api, request_for):
    answer = make_target("assistant").answer(request_for("이거요", "docs/warranty-locked.pdf"))
    assert api.requests == [] and refusal() in answer.text and answer.attachments_read == [] and answer.cost_usd in (None, 0)


def test_answer_default_and_settings(monkeypatch):
    assert Answer("글", "ok").citations == []
    before = make_target("assistant").settings()
    monkeypatch.setattr(config, "IMAGE_MAX_TOKENS", 300)
    after = make_target("assistant").settings()
    assert before != after and json.dumps(after)


def test_fake_target_reads_attachments_without_network(api, request_for):
    answer = make_target("assistant", fake=True).answer(request_for("이거요", "images/receipt-order.png"))
    assert answer.attachments_read == ["images/receipt-order.png"] and answer.status == "ok" and api.requests == []


# ── 영수증 읽기 기록 ─────────────────────────────────────────────
DEV = ["receipt-cafe-dev.jpg", "receipt-smudged-dev.jpg"]


def lines_of(folder: Path) -> list[dict]:
    [path] = folder.glob("*.jsonl")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_only_dev_photos_are_read(api, program, tmp_path):
    for name in ("receipt-smudged.jpg", "receipt-order.png", "../images/receipt-cafe.jpg", "없는-dev.jpg"):
        done = program("read_receipts.py", DEV[0], name)
        assert done.returncode != 0 and api.requests == [], name
    assert not (tmp_path / "receipts").exists() or not list((tmp_path / "receipts").glob("*.jsonl"))


def test_read_and_written_one_by_one(api, program, form, statement, tmp_path):
    """읽은 것, 읽지 못한 칸, 어긋난 검산, 오류가 저마다 다르게 남는다."""
    form(statement(order_id=None, total=53500))
    api.fail(400, "invalid_request_error")
    form(statement())
    form("{", "max_tokens")
    done = program("read_receipts.py", "--repeats", "2")
    assert done.returncode == 0, done.stdout + done.stderr
    meta, *answers, end = lines_of(tmp_path / "receipts")
    assert (meta["type"], meta["target"], meta["cases"], meta["repeats"], end["type"]) == ("meta", "receipts", DEV, 2, "end")
    assert {"run_id", "settings", "commit", "dirty", "sdk", "started"} <= meta.keys()
    assert [(a["case"], a["attempt"], a["status"]) for a in answers] == [
        (DEV[0], 1, "ok"), (DEV[1], 1, "error"), (DEV[0], 2, "ok"), (DEV[1], 2, "truncated")]
    first, failed, good, cut = answers
    assert first["receipt"]["order_id"] is None and first["receipt"]["total"] == 53500 and len(first["problems"]) == 1
    assert failed["receipt"] is None and failed["problems"] is None and failed["cost_usd"] is None and failed["detail"]
    assert good["receipt"] == statement() and good["problems"] == [] and good["cost_usd"] > 0
    assert cut["receipt"] is None and cut["cost_usd"] > 0


def test_list_is_written_before_the_first_call(api, program, form, statement, tmp_path):
    """둘째 사진에서 프로그램이 죽었다. 무엇을 보내려 했는지와 첫 결과는 남고, end 줄이 없다."""
    form(statement())
    crash = ("import llm\nreal, count = llm.call, []\n"
             "def dies(*a, **k):\n    count.append(1)\n    if len(count) == 2: os._exit(9)\n    return real(*a, **k)\n"
             "llm.call = dies")
    done = program("read_receipts.py", before=crash)
    assert done.returncode == 9
    meta, *rest = lines_of(tmp_path / "receipts")
    assert meta["cases"] == DEV and [(r["type"], r["case"]) for r in rest] == [("answer", DEV[0])]


def test_photo_that_was_not_sent_is_skipped(api, program, form, statement, tmp_path):
    form(statement())
    done = program("read_receipts.py", before="import attachments\nreal = attachments.load\n"
                   "def load(p):\n    if 'cafe' in str(p): raise attachments.AttachmentError('사진이 너무 큽니다.')\n    return real(p)\n"
                   "attachments.load = load")
    assert done.returncode == 0, done.stderr
    _, first, second, end = lines_of(tmp_path / "receipts")
    assert (first["status"], second["status"], end["type"]) == ("skipped", "ok", "end") and first["detail"] and len(api.requests) == 1


def test_fake_run_stays_out_of_evals(api, program, tmp_path):
    done = program("read_receipts.py", "--fake")
    assert done.returncode == 0 and api.requests == [] and not (tmp_path / "receipts").exists()
    meta, *answers, end = lines_of(tmp_path / "fake-runs")
    assert meta["cases"] == DEV and [a["status"] for a in answers] == ["ok", "ok"]


# ── 새 문항 ────────────────────────────────────────────────────
QUESTIONS = {"a04": "ab5525140646", "a05": "7da7677743fb", "a06": "27515333821c"}


def test_real_evalset_has_the_new_questions():
    lines = {line["id"]: line for line in map(json.loads, filter(str.strip, REAL.read_text(encoding="utf-8").splitlines()))}
    for id, sha in QUESTIONS.items():
        asked = {k: v for k, v in lines[id].items() if k != "expected"}
        assert hashlib.sha256(json.dumps(asked, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] == sha, \
            f"{id}의 질문 쪽이 교재와 다르다"
    cases = {c.id: c for c in load_cases(REAL)}
    assert cases["a06"].holdout and "request_refund" in cases["a05"].expected.no_calls
    assert {"name": "calc_refund", "args": {"order_id": MUG}} in cases["a05"].expected.calls
