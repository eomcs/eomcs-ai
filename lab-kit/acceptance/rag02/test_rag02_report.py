"""RAG 2장 인수 테스트: 답 실행 기록에서 지표와 근거 충실도를 세고, 확인용을 보이지 않는다(약속 파일 12-7)."""
import json

import pytest

from rag.report import report

SECRET = "보라색 장화를 겨울에 바꾸면 얼마를 내나요?"     # 확인용 문항의 질문
WRONG = "장화 교환은 무료라고 되어 있습니다"              # 확인용 문항의 답


@pytest.fixture
def mixed(v2, question, pieces, retrieval, write_run):
    """개발용 넷과 확인용 하나가 섞인 작은 기록. 확인용의 답은 인용의 위치는 맞고 주장이 틀렸다."""
    cases = v2(question("x01", [["D2 제8조 ②"]]), question("x02", [["D2 제8조 ③"], ["D2 제10조 ③"]]),
               question("x03", status="근거 없음", behavior="모름", must=[]), question("x04", status="검색 불필요"),
               question("h01", [["D2 제11조 ②"]], text=SECRET, holdout=True))
    found = lambda *names, **changes: retrieval(pieces(*names), **changes)
    return write_run(cases, {
        ("x01", 1): {"retrieval": found("D4 제1조", "D2 제8조", "D1 제1조", "D2 제10조")},
        ("x02", 1): {"retrieval": found("D2 제8조", "D4 제1조", "D1 제1조", "D2 제10조")},
        ("x03", 1): {"retrieval": found("D1 제2조"), "text": "확인할 수 없습니다."},
        ("x04", 1): {"retrieval": found("D1 제2조")},
        ("h01", 1): {"retrieval": found("D2 제11조", citations=[{"doc": "D2", "where": "제11조", "in_context": True}]), "text": WRONG}})


def test_development_numbers(mixed, row):
    text = report(mixed)
    assert row(text, "근거 있음") == ["2", "2", "1.00", "0.75", "0.50", "0.75", "1/2"]
    assert row(report(mixed, k=1), "근거 있음")[:4] == ["2", "2", "0.50", "0.25"]


def test_holdout_is_never_shown(mixed, row, judged):
    judged(mixed, {("h01", 1): ["아님"], ("x01", 1): ["뒷받침됨"]})
    dev, held = report(mixed), report(mixed, holdout=True)
    for text in (dev, held):
        assert not [word for word in ("h01", SECRET, "장화", WRONG, "제11조") if word in text]
    assert row(held, "근거 있음") == ["1", "1", "1.00", "1.00", "1.00", "1.00", "1/1"]
    assert "근거 충실도: 1/1" in dev and "근거 충실도: 0/1" in held and "x01" not in held


def test_right_citation_is_not_faithfulness(mixed):
    """인용한 조항을 정말 넣었어도, 사람이 읽지 않았으면 충실하다고 말하지 않는다."""
    assert "근거 충실도: 미측정" in report(mixed, holdout=True) and "근거 충실도: 미측정" in report(mixed)


def test_five_answers_make_one_third(v2, question, pieces, retrieval, write_run, judged):
    cases = v2(*(question(f"x0{n}", [["D2 제8조 ②"]]) for n in range(1, 6)))
    run = write_run(cases, {(id, 1): {"retrieval": retrieval(pieces("D2 제8조"))} for id in cases})
    judged(run, {("x01", 1): ["뒷받침됨", "아님"], ("x02", 1): ["뒷받침됨"], ("x03", 1): ["뒷받침됨", "모름"], ("x04", 1): []})
    assert "근거 충실도: 1/3 (모름 1 · 해당 없음 1 · 미채점 1)" in report(run)


def test_later_judgement_replaces_the_earlier(v2, question, pieces, retrieval, write_run, folders):
    run = write_run(v2(question("x01", [["D2 제8조 ②"]])), {("x01", 1): {"retrieval": retrieval(pieces("D2 제8조"))}})
    (folders / "faithful").mkdir()
    (folders / "faithful" / run.name).write_text("".join(json.dumps(
        {"case": "x01", "attempt": 1, "claims": [c], "by": "채점자", "reason": "", "time": ""}, ensure_ascii=False) + "\n"
        for c in ("아님", "뒷받침됨")), encoding="utf-8")
    assert "근거 충실도: 1/1" in report(run)


def test_not_recorded_is_not_a_miss(v2, question, pieces, retrieval, write_run, row):
    """자료가 없어 못 찾은 것(0)과, 실행하지 않아 기록이 없는 것(분모에서 뺌)과, 판이 달라 모르는 것은 다르다."""
    cases = v2(*(question(f"x0{n}", [["D2 제8조 ②"]]) for n in range(1, 5)))
    run = write_run(cases, {("x01", 1): {"retrieval": retrieval(pieces("D2 제8조"))}, ("x02", 1): {"retrieval": None},
                            ("x03", 1): {"retrieval": retrieval(pieces("D2 제8조", ver="000000"))},
                            ("x04", 1): {"retrieval": retrieval(pieces("D4 제1조"))}})
    text = report(run)
    assert row(text, "근거 있음")[:3] == ["2", "2", "0.50"] and "기록 없음" in text and "판이 다름" in text


def test_forbidden_document_is_counted(v2, question, pieces, retrieval, write_run):
    cases = v2(question("x01", status="근거 없음", forbidden=["D1@e4452c 제2조"], behavior="모름", must=[]))
    run = write_run(cases, {("x01", 1): {"retrieval": retrieval(pieces("D2 제1조", "D4 제1조", "D3 제1조", "D1 제2조"), used=3)}})
    [line] = [line for line in report(run).splitlines() if "금지 문서" in line]
    assert "후보 1/1" in line and "넣은 것 0/1" in line


def test_v1_run_has_no_units_to_count(mixed):
    lines = mixed.read_text(encoding="utf-8").splitlines()
    meta = json.loads(lines[0])
    del meta["evalset_version"]
    mixed.write_text("\n".join([json.dumps(meta, ensure_ascii=False), *lines[1:]]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        report(mixed)


START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.EVALSET_V2_PATH, config.RUNS_DIR, config.FAITHFUL_DIR = tmp / "cases-v2.jsonl", tmp / "runs", tmp / "faithful"
sys.argv = {argv!r}
runpy.run_module({module!r}, run_name="__main__")
"""


def test_person_reads_and_writes(mixed, run_python, folders):
    before = mixed.read_bytes()
    done = run_python(START.format(module="rag.faithful", argv=["rag.faithful", str(mixed), "--by", "채점자"]),
                      stdin="o\n\nox\n배송비 조항을 넣지 않았다\n")
    assert done.returncode == 0, done.stdout + done.stderr
    lines = [json.loads(line) for line in (folders / "faithful" / mixed.name).read_text(encoding="utf-8").splitlines()]
    assert [(r["case"], r["attempt"], r["claims"], r["by"], r["reason"]) for r in lines] == [
        ("x01", 1, ["뒷받침됨"], "채점자", ""), ("x02", 1, ["뒷받침됨", "아님"], "채점자", "배송비 조항을 넣지 않았다")]
    assert "14일째 되는 날까지" in done.stdout and "14일째까지입니다." in done.stdout    # 넣은 조각의 원문과 답
    assert SECRET not in done.stdout and "h01" not in done.stdout and mixed.read_bytes() == before


def test_holdout_reason_is_left_empty(mixed, run_python, folders):
    done = run_python(START.format(module="rag.faithful", argv=["rag.faithful", str(mixed), "--by", "별도 채점자", "--holdout"]), stdin="x\n")
    assert done.returncode == 0, done.stdout + done.stderr
    [line] = [json.loads(line) for line in (folders / "faithful" / mixed.name).read_text(encoding="utf-8").splitlines()]
    assert (line["case"], line["claims"], line["reason"]) == ("h01", ["아님"], "")


def test_command_shows_development_only(mixed, run_python):
    done = run_python(START.format(module="rag.report", argv=["rag.report", str(mixed)]))
    assert done.returncode == 0 and "근거 있음" in done.stdout, done.stderr
    assert SECRET not in done.stdout and WRONG not in done.stdout and "h01" not in done.stdout
