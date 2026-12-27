"""근거를 단계마다 따라가기(약속 18-5). 기대값은 커리큘럼 8장의 표에서 옮겼다."""
import subprocess
import sys

import pytest

import config
from evalset import load_search
from rag.trace import cause, render, trace

A, B, FAR = "D2 제8조 ②", "D2 제8조 ③", "D2 제10조 ①"      # A와 B는 같은 조항, A와 FAR는 다른 조항


@pytest.fixture
def follow(library, spot):
    """follow([찾은 것], [넣은 것], [상한 때문에 뺀 것], 근거…) → 근거마다의 판정."""
    def run(found, given, dropped, *evidence, k=2):
        clause = lambda where: " ".join(where.split(" ")[:2])
        record = {"candidates": [spot(w, wide=clause(w), rank=n) for n, w in enumerate(found, 1)], "context": [spot(w) for w in given], "dropped": [spot(w) for w in dropped]}
        return trace([[library.fill(e)] for e in evidence], record, library, k)
    return run


def test_row_1_the_clause_brings_the_other_back(follow):
    assert follow([A], ["D2 제8조"], [], A, B) == ["있음", "복구"]


def test_row_2_pushed_down_and_cut_are_two_causes(follow):
    assert follow([A, FAR], [], ["D2 제8조"], A, FAR, k=1) == ["입력에서 빠짐", "순위에서 밀림"]


def test_row_3_cut_by_the_budget(follow):
    assert follow([A, FAR], ["D2 제8조"], ["D2 제10조"], A, FAR) == ["있음", "입력에서 빠짐"]


def test_row_4_the_whole_clause_was_cut(follow):
    assert follow([A], [], ["D2 제8조"], A, B) == ["입력에서 빠짐", "입력에서 빠짐"]      # B를 1단계 탓으로 돌리지 않는다


def test_first_stage_missed_it(follow):
    assert follow([A], ["D2 제8조"], [], A, FAR) == ["있음", "1단계에서 놓침"]


def test_a_neighbour_in_the_clause_counts_as_found(follow):
    """B가 든 조항의 A가 후보에 있었다. 골랐다면 B도 들어갔으므로 1단계가 놓친 것이 아니라 순위에서 밀린 것이다."""
    assert follow([FAR, A], ["D2 제10조"], [], FAR, B, k=1) == ["있음", "순위에서 밀림"]


def test_unknown_stays_unknown(library, spot):
    groups = [[library.fill(A)], [library.fill(FAR)]]
    old = {"candidates": [spot(A)], "context": [spot("D2 제8조")], "dropped": []}         # 넓힌 범위를 적지 않은 앞 장의 기록
    assert trace(groups, old, library, 3) == ["있음", "확인 못 함"]
    gone = spot(FAR, wide="D2 제10조") | {"span": None, "wide": None}
    assert trace(groups, {"candidates": [gone], "context": [gone], "dropped": []}, library, 3) == ["확인 못 함", "확인 못 함"]
    assert cause(True, None, False, None) == "확인 못 함" and cause(None, None, True, None) == "있음"


def test_new_order_decides_what_was_pushed_down(library, spot):
    """다시 매긴 순위가 있으면 앞의 k개는 그 차례에서 본다. 후보의 자리는 그대로다."""
    record = {"candidates": [spot(FAR, wide="D2 제10조", rank=1), spot(A, wide="D2 제8조", rank=2)], "reranked": [A, FAR], "context": [spot("D2 제8조")], "dropped": []}
    assert trace([[library.fill(A)], [library.fill(FAR)]], record, library, 1) == ["있음", "순위에서 밀림"]


def cases(holdout: bool) -> list:
    return [c for c in load_search() if c.holdout == holdout and c.docs.status == "근거 있음"]


def test_report_counts_evidence_and_answers_apart(write_run, spot, monkeypatch, folders):
    import json
    two = {"id": "s001", "text": "질문", "docs": {"status": "근거 있음", "required": [["D2@c2f261 제8조 ②"], ["D2@c2f261 제10조 ①"]]}, "wording": "원문", "made_by": "시험"}
    kept = {**two, "id": "s002", "holdout": True, "text": "가려 둔 질문"}
    (folders / "few.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in (two, kept)), encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", folders / "few.jsonl")
    text = render(write_run({"s001": {}, "s002": {}}, text_edition="raw"))
    [row] = [line for line in text.splitlines() if line.startswith("| 1단계에서 놓침")]
    assert [x.strip() for x in row.strip("|").split("|")] == ["1단계에서 놓침", "2", "1", "s001"]     # 빠진 근거는 두 건, 답은 하나
    assert "0/1" in text and "s002" not in text and "가려 둔 질문" not in text


def test_failed_search_is_unknown(write_run):
    [case] = cases(False)[:1]
    assert "| 확인 못 함 | 1 | 1 |" in render(write_run({case.id: {"error": "끊김"}})) or len(case.docs.required) > 1


def test_command():
    assert subprocess.run([sys.executable, "-m", "rag.trace", "--help"], capture_output=True, cwd=config.HERE).returncode == 0
