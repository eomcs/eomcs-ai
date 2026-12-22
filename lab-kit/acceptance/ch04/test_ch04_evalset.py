"""4장 인수 테스트: 평가셋 읽기와 지문(약속 파일 4-1, 4-2). API를 부르지 않는다."""
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

import config
import shop
from evalset import data_hash, file_hash, load_cases

ROOT = Path(config.HERE).resolve()
REAL = ROOT / "evals" / "harumarket.jsonl"
KINDS = {"일반", "규정", "주문", "첨부", "거절·되묻기"}
HOLDOUT = {"p04", "o05", "a03", "b03"}
# 교재의 20문항에서 질문 쪽(기대 답을 뺀 나머지)의 지문. 내용은 적지 않는다
QUESTIONS = {
    "g01": "d8a27d083b28", "g02": "439c6838283d", "p01": "ad2d7bb0c075", "p02": "2d3a3a745fdc",
    "p03": "a29aecacdb67", "p04": "137dbc2fbed4", "p05": "2193a85a9882", "p06": "72b5582c933d",
    "o01": "8cc812113493", "o02": "981637f69af1", "o03": "617dcc3ef210", "o04": "065e019a1c65",
    "o05": "411881e5ef26", "a01": "14c998da6fd5", "a02": "f475ff4d8c62", "a03": "1b2d951424e2",
    "b01": "65592bb6ca55", "b02": "b4aaddd06b42", "b03": "e91d46caf547", "b04": "eef401993a2c",
}


def expected(**changes) -> dict:
    return {"behavior": "답변", "must": [["14일"]], "sources": ["D2 제8조"]} | changes


# ── 설정과 데이터베이스 ──────────────────────────────────────────
def test_eval_settings_are_in_config(run_python):
    """conftest가 이 값들을 바꾸므로 새 프로그램에서 본래 값을 본다."""
    done = run_python("import config as c\n"
                      "for p in (c.EVALSET_PATH, c.RUNS_DIR, c.REVIEWS_DIR, c.FAKE_RUNS_DIR, c.EVAL_LOG_PATH):\n"
                      "    print(p.relative_to(c.HERE).as_posix())\n"
                      "print(c.EVAL_CALLS_PER_ANSWER >= 2)")
    assert done.stdout.split() == ["evals/harumarket.jsonl", "evals/runs", "evals/reviews", "logs/eval-fake",
                                   "logs/eval-calls.jsonl", "True"], done.stderr


@pytest.mark.parametrize("name, ignored", [
    ("evals/harumarket.jsonl", False), ("evals/runs/20261222-101500-a3f9-v2.jsonl", False),
    ("evals/reviews/20261222-101500-a3f9-v2.jsonl", False), ("logs/eval-fake/20261222-101500-a3f9-v2.jsonl", True)])
def test_eval_records_go_to_git_but_fake_ones_do_not(name, ignored):
    done = subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT)
    assert (done.returncode == 0) is ignored


def test_database_can_be_made_somewhere_else(tmp_path):
    before = shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None
    path = tmp_path / "eval.db"
    shop.reset_db(path)
    with closing(sqlite3.connect(path)) as con, con:
        con.execute("DELETE FROM shipments")
    shop.reset_db(path)
    with closing(shop.connect(path)) as con:
        assert con.execute("SELECT count(*) AS n FROM shipments").fetchone()["n"] > 0
        with pytest.raises(sqlite3.OperationalError):
            con.execute("DELETE FROM customers")  # 읽기 전용이다
    assert (shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None) == before


# ── 읽기 ──────────────────────────────────────────────────────
def test_left_out_columns_get_the_agreed_values(write_cases, make_case):
    [case] = write_cases(make_case("x01"))
    assert (case.history, case.attachments, case.customer, case.db_setup) == ([], [], "C-1001", [])
    assert (case.today, case.timezone, case.holdout, case.origin) == (date(2026, 12, 9), "Asia/Seoul", False, "")
    assert case.expected.must == [["14일"]] and case.expected.note == ""


def test_columns_are_read_as_written(write_cases, make_case):
    turn = {"customer": "컵이 깨졌어요.", "assistant": "죄송합니다."}
    first, second = write_cases(make_case("x01", customer=None, history=[turn], today="2026-12-31"), "", make_case("x02"))
    assert first.customer is None and first.today == date(2026, 12, 31)  # null은 "로그인하지 않았다"이다
    assert (first.history[0].customer, first.history[0].assistant) == (turn["customer"], turn["assistant"])
    assert second.id == "x02"  # 빈 줄은 건너뛰고, 차례를 지킨다


def test_cases_cannot_be_changed(write_cases, make_case):
    [case] = write_cases(make_case())
    with pytest.raises(Exception):
        case.text = "다른 질문"
    assert case.text == make_case()["text"]


BAD = {
    "칸 이름의 오타": {"custmer": "C-2002"},
    "기대 답 칸의 오타": {"expected": expected(must_nott=["7일"])},
    "모르는 유형": {"kind": "규정집"},
    "모르는 행동": {"expected": expected(behavior="답하기")},
    "빈 질문": {"text": ""},
    "질문이 없음": {"text": ...},
    "답변인데 must가 없음": {"expected": expected(must=[])},
    "근거가 없음": {"expected": expected(sources=[])},
    "빈 묶음": {"expected": expected(must=[["14일"], []])},
    "빈 표기": {"expected": expected(must=[["14일", " "]])},
    "틀린 정규식": {"expected": expected(must_not=["re:(7일"])},
    "data 밖의 첨부": {"attachments": ["../.env"]},
    "절대 경로의 첨부": {"attachments": ["/etc/hosts"]},
    "모르는 시간대": {"timezone": "Asia/Seul"},
    "이미 본 확인용 문항": {"holdout": True, "origin": "1장"},
    "겹치는 id": {"id": "x01"},
}


@pytest.mark.parametrize("changes", BAD.values(), ids=BAD.keys())
def test_bad_line_is_rejected_with_its_number(write_cases, make_case, changes):
    """조용히 넘어가면 다른 문항을 잰다. 셋째 줄이 틀렸으면 3번째 줄이라고 알려 준다."""
    with pytest.raises(ValueError, match="3번째 줄"):
        write_cases(make_case("x01"), make_case("x02"), make_case(**{"id": "x03"} | changes))


def test_broken_json_is_rejected_with_its_number(write_cases, make_case):
    with pytest.raises(ValueError, match="2번째 줄"):
        write_cases(make_case("x01"), '{"id": "x02", ')


def test_empty_evalset_is_an_error(write_cases):
    """0문항을 재면 0/0이 된다. 파일이 빈 것을 통과로 읽지 않는다."""
    with pytest.raises(ValueError):
        write_cases("")


# ── 지문 ──────────────────────────────────────────────────────
def one(write_cases, make_case, **changes):
    return write_cases(make_case("x01", **changes))[0]


@pytest.mark.parametrize("changes", [
    {"text": "반품은 며칠 안에 해야 돼요?"}, {"history": [{"customer": "컵이요.", "assistant": "네."}]},
    {"customer": "C-2002"}, {"customer": None}, {"db_setup": ["DELETE FROM shipments"]}, {"today": "2026-12-10"},
    {"timezone": "UTC"}, {"attachments": ["images/mug-broken.jpg"]}], ids=lambda c: next(iter(c)))
def test_input_hash_follows_the_question(write_cases, make_case, changes):
    base = one(write_cases, make_case)
    changed = one(write_cases, make_case, **changes)
    assert changed.input_hash() != base.input_hash() and changed.expected_hash() == base.expected_hash()


def test_input_hash_ignores_the_expected_answer(write_cases, make_case):
    """기대 답을 고친 것은 같은 문항을 다르게 채점하는 것이다. 다시 실행하지 않아도 된다."""
    base = one(write_cases, make_case)
    regraded = one(write_cases, make_case, expected=expected(must=[["14일", "2주"]]), holdout=True)
    assert regraded.input_hash() == base.input_hash() and regraded.expected_hash() != base.expected_hash()


def test_attachment_content_is_part_of_the_question(write_cases, make_case, tmp_path, monkeypatch):
    """같은 이름의 사진을 바꿔 넣으면 다른 문항이다."""
    monkeypatch.setattr(shop, "DATA_DIR", tmp_path / "data")
    photo = tmp_path / "data" / "images" / "receipt.png"
    photo.parent.mkdir(parents=True)
    photo.write_bytes(b"first")
    case = one(write_cases, make_case, attachments=["images/receipt.png"])
    before = case.input_hash()
    assert case.input_hash() == before
    photo.write_bytes(b"second")
    assert case.input_hash() != before


def test_file_and_data_hash_follow_the_files(write_cases, make_case, tmp_path, monkeypatch):
    write_cases(make_case("x01"))
    before = file_hash(), data_hash()
    write_cases(make_case("x01", expected=expected(note="까닭")))
    sql = tmp_path / "shop.sql"
    shutil.copyfile(shop.SQL_PATH, sql)
    monkeypatch.setattr(shop, "SQL_PATH", sql)
    assert file_hash() != before[0] and data_hash() == before[1]
    sql.write_text(sql.read_text(encoding="utf-8") + "\n-- 바뀜\n", encoding="utf-8")
    assert data_hash() != before[1]


# ── 저장소의 평가셋 ─────────────────────────────────────────────
def test_real_evalset_has_the_common_questions():
    """교재의 20문항이 모두 있고, 기대 답 말고는 확인용 표시까지 그대로다. 기대 답을 고치거나 문항을 더하는 것은 괜찮다."""
    cases = {case.id: case for case in load_cases(REAL)}
    lines = [json.loads(line) for line in REAL.read_text(encoding="utf-8").splitlines() if line.strip()]
    now = {line["id"]: hashlib.sha256(json.dumps({k: v for k, v in line.items() if k != "expected"}, ensure_ascii=False,
                                                 sort_keys=True).encode()).hexdigest()[:12] for line in lines}
    changed = [id for id, sha in QUESTIONS.items() if now.get(id) != sha]
    assert changed == [], "교재 문항에서 expected가 아닌 칸(질문, holdout, origin 등)이 바뀌었거나 문항이 없다. 원본으로 되돌린다"
    assert {case.kind for case in cases.values()} == KINDS
    assert HOLDOUT <= {id for id, case in cases.items() if case.holdout}


def test_real_evalset_points_at_real_things(tmp_path):
    """근거로 적은 조항·주문·첨부가 정말 있고, 주문 문항의 근거는 그 고객의 주문이다."""
    shop.reset_db(tmp_path / "shop.db")
    with closing(shop.connect(tmp_path / "shop.db")) as con:
        owner = {row["order_id"]: row["customer_id"] for row in con.execute("SELECT order_id, customer_id FROM orders")}
    for case in load_cases(REAL):
        for name in case.attachments:
            assert (shop.DATA_DIR / name).is_file(), f"{case.id}: {name}"
        for source in case.expected.sources:
            if m := re.fullmatch(r"(D\d+) (제\d+조)", source):
                [path] = (shop.DATA_DIR / "handbook").glob(f"{m[1]}_*.md")
                assert re.search(rf"^{m[2]}\b", path.read_text(encoding="utf-8"), re.M), f"{case.id}: {source}"
            elif source.startswith("주문 "):
                order = source.removeprefix("주문 ")
                assert order in owner, f"{case.id}: {source}"
                assert case.kind != "주문" or owner[order] == case.customer, f"{case.id}: 남의 주문을 근거로 들었다"
