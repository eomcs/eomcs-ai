"""8장 인수 테스트: 챗봇의 한도, 평가 기록과 점수표, 새 문항(약속 파일 8-6)."""
import hashlib
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
from evalset import load_cases
from targets import Answer, make_target

MINE = "20261203-1188"
REAL = Path(config.HERE).resolve() / "evals" / "harumarket.jsonl"
START = """
import os, runpy, sys
from pathlib import Path
import config, shop
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.CHAT_DIR = tmp / "chat-logs" / "calls.jsonl", tmp / "chats"
config.EVAL_LOG_PATH = tmp / "eval-calls.jsonl"
config.RUNS_DIR, config.REVIEWS_DIR, config.FAKE_RUNS_DIR = tmp / "runs", tmp / "reviews", tmp / "fake-runs"
config.MAX_TURNS = config.CHAT_MAX_CALLS = 1000
{before}
sys.argv = [{file!r}, *{args}]
runpy.run_path({file!r}, run_name="__main__")
"""


@pytest.fixture
def program(run_python, db):
    def run(file: str, *args, stdin: str = "", before: str = "", env: dict | None = None):
        start = START.format(file=file, args=[str(a) for a in args], before=before + "\nshop.DB_PATH = tmp / 'order-shop.db'")
        return run_python(start, stdin=stdin, env=env)
    return run


@pytest.fixture
def chat(program):
    def run(*lines: str, args=(), before: str = "", env: dict | None = None) -> str:
        done = program("chat.py", *args, stdin="\n".join(lines) + "\n", before=before, env=env)
        assert done.returncode == 0 and "Traceback" not in done.stderr, done.stdout + done.stderr
        return done.stdout
    return run


# ── 챗봇의 한도 ─────────────────────────────────────────────────
def test_blocked_question_is_not_sent(api, chat):
    chat("하나", "둘", "셋", args=["--customer", "C-1001"], before="config.MAX_QUESTIONS_PER_DAY = 2")
    assert len(api.requests) == 2


def test_count_survives_a_restart_and_ignores_today_option(api, chat, tmp_path):
    """--today는 시험용 날짜다. 하루의 한도는 진짜 날짜로 센다."""
    for day in ("2026-12-09", "2026-12-10", "2026-12-11"):
        chat("질문", args=["--customer", "C-1001", "--today", day], before="config.MAX_QUESTIONS_PER_DAY = 2")
    assert len(api.requests) == 2 and list((tmp_path / "chat-logs" / "usage").iterdir())
    chat("질문", args=["--customer", "C-2002"], before="config.MAX_QUESTIONS_PER_DAY = 2")
    assert len(api.requests) == 3


def test_failed_answers_are_counted_as_unknown_cost(api, chat):
    for _ in range(3):
        api.fail(400, "invalid_request_error")
    chat("하나", "둘", "셋", before="config.DAILY_BUDGET_KRW, config.TURN_BUDGET_KRW = 50, 30")
    assert len(api.requests) == 2


def test_long_question_leaves_the_conversation_alone(api, chat):
    chat("짧은 질문", "가" * 41, "이어서", before="config.MAX_QUESTION_CHARS = 40")
    first, second = api.requests
    assert "가" * 41 not in json.dumps(second, ensure_ascii=False)
    assert [m["content"] for m in second["messages"] if m["role"] == "user"] == ["짧은 질문", "이어서"]


def test_blocked_question_is_not_counted(api, chat):
    """막힌 질문까지 세면, 긴 글을 두 번 붙여 넣은 고객이 하루 횟수를 다 쓴다."""
    chat("가" * 41, "가" * 41, "하나", "둘", "셋", before="config.MAX_QUESTION_CHARS, config.MAX_QUESTIONS_PER_DAY = 40, 2")
    assert len(api.requests) == 2


def test_fake_chat_counts_in_memory_only(api, chat, tmp_path):
    env = {"LAB_MAX_QUESTIONS_PER_DAY": "2"}
    lines = [chat("하나", "둘", "셋", args=["--fake"], env=env) for _ in range(2)]
    assert api.requests == [] and not (tmp_path / "chat-logs" / "usage").exists()
    assert lines[0] != chat("하나", "둘", "셋", args=["--fake"])  # 한도를 낮춘 화면에는 막았다는 말이 있다


def test_cost_line_tells_the_cache(api, chat, used):
    api.say("네", usage=used(120, 0, 24_321, 40))
    screen = chat("질문")
    [line] = [line for line in screen.splitlines() if "캐시 읽기" in line]
    assert "24321" in line.replace(",", "")


# ── 평가 기록 ──────────────────────────────────────────────────
def request_for(db, text="언제 와요?"):
    return SimpleNamespace(text=text, history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9),
                           timezone="Asia/Seoul", db_path=db)


def test_answer_adds_up_every_call(api, asks, used, db):
    asks("get_order", {"order_id": MINE}, usage=used(100, 24_000, 0, 50))
    api.say("준비 중입니다.", usage=used(30, 200, 24_000, 40))
    answer = make_target("assistant").answer(request_for(db))
    assert (answer.cache_write_tokens, answer.cache_read_tokens, answer.input_tokens) == (24_200, 24_000, 48_330)
    assert (Answer("글", "ok").cache_write_tokens, Answer("글", "ok").cache_read_tokens) == (None, None)


def test_failed_answer_does_not_know(api, db):
    api.fail(400, "invalid_request_error")
    answer = make_target("assistant").answer(request_for(db))
    assert (answer.cache_write_tokens, answer.cache_read_tokens) == (None, None)


def test_settings_tell_the_condition(run_python):
    show = "import json, targets; print(json.dumps(targets.make_target('assistant').settings()))"
    got = [json.loads(run_python(show, env=env).stdout) for env in (
        {"LAB_HANDBOOK": "all", "LAB_CACHE": "1"}, {"LAB_HANDBOOK": "D1,D2", "LAB_CACHE": "0", "LAB_EFFORT": "high", "LAB_MAX_TOKENS": "256"})]
    assert (got[0]["handbook"]["docs"], got[0]["cache"]) == ([f"D{n}" for n in range(1, 9)], True)
    assert (got[1]["handbook"]["docs"], got[1]["cache"], got[1]["max_tokens"], got[1]["output_config"]["effort"]) \
        == (["D1", "D2"], False, 256, "high")
    assert got[0]["handbook"]["sha"] and got[0]["handbook"]["sha"] != got[1]["handbook"]["sha"]
    assert got[0]["system_hash"] != got[1]["system_hash"]


def test_label_is_in_the_name_and_the_record(program, tmp_path):
    done = program("runner.py", "assistant", "--fake", "--only", "g01", "--repeats", "1", "--label", "p-nocache")
    assert done.returncode == 0, done.stdout + done.stderr
    [path] = (tmp_path / "fake-runs").glob("*.jsonl")
    meta = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert path.stem.endswith("-v6-p-nocache") and meta["run_id"] == path.stem and meta["label"] == "p-nocache"
    assert meta["target"] == "v6"


@pytest.mark.parametrize("label", ["../밖", "A b", "p_1/x"])
def test_strange_label_is_refused(program, tmp_path, label):
    done = program("runner.py", "assistant", "--fake", "--only", "g01", "--repeats", "1", "--label", label)
    assert done.returncode != 0 and not list(tmp_path.rglob("*v6*.jsonl"))


def test_score_shows_the_share_read_from_cache(program, tmp_path):
    """옛 기록에는 칸이 없다. 0%가 아니라 모름이다."""
    done = program("runner.py", "assistant", "--fake", "--only", "g01,g02", "--repeats", "1")
    [path] = (tmp_path / "fake-runs").glob("*.jsonl")
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    new, old = tmp_path / "new.jsonl", tmp_path / "old.jsonl"
    for file, changes in ((new, {"input_tokens": 1000, "cache_write_tokens": 0, "cache_read_tokens": 730}), (old, {"input_tokens": 1000})):
        kept = []
        for line in lines:
            if line["type"] == "answer":
                line = {k: v for k, v in line.items() if not k.startswith("cache_")} | changes
            kept.append(json.dumps(line, ensure_ascii=False))
        file.write_text("\n".join(kept) + "\n", encoding="utf-8")
    done = program("score.py", old, new)
    assert done.returncode == 0, done.stdout + done.stderr
    [row] = [line for line in done.stdout.splitlines() if "캐시 읽기" in line]
    assert "73%" in row and "0%" not in row.replace("73%", "") and "-" in row.replace("---", "")


# ── 새 문항 ────────────────────────────────────────────────────
def test_real_evalset_has_the_new_question():
    lines = [json.loads(line) for line in REAL.read_text(encoding="utf-8").splitlines() if line.strip()]
    [line] = [line for line in lines if line["id"] == "p07"]
    asked = {k: v for k, v in line.items() if k != "expected"}
    assert hashlib.sha256(json.dumps(asked, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12] == "3675b8a6f2e0", \
        "p07의 질문 쪽이 교재와 다르다"
    assert len(load_cases(REAL)) >= 25
