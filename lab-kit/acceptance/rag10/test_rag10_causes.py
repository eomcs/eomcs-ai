"""틀린 답의 대표 원인(약속 20-4): 기록으로 가를 수 있는 것만 코드가 정하고, 합은 틀린 답의 수와 같다."""
import json

import pytest

import config
from rag.causes import CAUSES, causes, mark, render

WRONG = {"text": "7일입니다."}
SECRET = "보라색 장화를 겨울에 바꾸면 얼마를 내나요?"


@pytest.fixture
def one(v2, question, write_run):
    """one([[근거]…], {답의 칸}) → 그 답 하나의 대표 원인."""
    def make(required, changes: dict, **how) -> str:
        cases = v2(question("x01", required))
        [row] = causes(write_run(cases, {("x01", 1): WRONG | changes}, **how))[1]
        assert row["by"] == "코드"
        return row["cause"]
    return make


def test_each_stage_by_the_record(one, found):
    need = [["D2 제8조 ②"]]
    assert one(need, {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조", "D4 제2조")}) == "1단계 검색"
    assert one(need, {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조")}) == "순위"
    assert one(need, {"retrieval": found("D4 제1조", "D2 제8조", "D3 제4조", dropped=["D2 제8조"])}) == "토큰 상한"
    assert one(need, {"retrieval": found("D2 제8조", "D4 제1조", "D3 제4조")}) == "읽어야 한다"


def test_no_document_and_not_allowed_are_different(one, found):
    """자료가 없는 것은 문서를 쓰는 사람의 일이고, 거른 것은 권한이 한 일이다."""
    seen = {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조")}
    assert one([["D8 별표2 P-0383"]], seen, docs=("D1", "D2", "D3", "D4")) == "문서에 없다"
    assert one([["D5 제1조"]], seen) == "필터"
    assert one([["N07 ¶1"]], seen, docs=("D1", "D2", "N07"), docs_scope="handbook") == "문서에 없다"        # 견주려고 뺀 것도 없는 것이다
    assert one([["N07 ¶1"]], seen, docs=("D1", "D2", "N07")) == "1단계 검색"


def test_unfinished_and_skipped(one, found, all_in):
    need = [["D2 제8조 ②"]]
    assert one(need, {"status": "timeout", "retrieval": found("D4 제1조")}) == "끝나지 않은 답"
    assert one(need, {"retrieval": found(skipped=True)}) == "검색을 건너뜀"
    assert one(need, {"retrieval": all_in("D2 제8조")}, how="whole") == "읽어야 한다"                       # 통째로 넣은 것은 건너뛴 것이 아니다


def test_whole_document_in_the_prompt(one):
    """v6에는 찾은 기록이 없다. 그래도 규정집에 있던 것과 없던 것은 가를 수 있다."""
    assert one([["D2 제8조 ②"]], {}, how="v6") == "읽어야 한다" and one([["N07 ¶1"]], {}, how="v6") == "문서에 없다"


def test_the_first_loss_speaks_for_the_answer(one, found):
    """둘이 빠졌으면 처리하는 차례에서 앞의 것이다. 적은 차례도, 수가 많은 쪽도 아니다."""
    seen = {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조")}
    assert one([["D2 제8조 ②"], ["D2 제10조 ③"]], seen) == "1단계 검색" == one([["D2 제10조 ③"], ["D2 제8조 ②"]], seen)
    assert one([["D2 제8조 ②"], ["D2 제8조 ③"], ["D5 제1조"]], seen) == "필터"


def test_given_in_the_end_is_not_lost(one, found):
    """순위에는 없었지만 결국 넣은 근거에서 원인을 찾지 않는다."""
    r = found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조")
    r["context"] = r["context"][:2] + found("D2 제8조", used=1)["context"]
    assert one([["D2 제8조 ②"]], {"retrieval": r}) == "읽어야 한다"


def test_unknown_stays_unknown(one, found):
    r = found("D4 제1조", "D1 제1조", "D3 제4조")
    old = r | {"candidates": [{k: v for k, v in p.items() if k != "wide"} for p in r["candidates"]]}       # 넓힌 범위를 적지 않은 옛 기록
    assert one([["D2 제8조 ②"]], {"retrieval": old}) == "확인 못 함"
    assert one([["D2 제8조 ②"]], {"retrieval": r | {"error": "연결하지 못했다", "context": [], "candidates": []}}) == "확인 못 함"


@pytest.fixture
def mixed(v2, question, found, write_run):
    """틀린 답 다섯, 맞은 답 하나, 우연히 맞은 답 하나, 확인용 하나."""
    cases = v2(question("x01", [["D2 제8조 ②"]]), question("x02", [["D2 제8조 ②"], ["D2 제10조 ③"]]), question("x03", status="검색 불필요"),
               question("h01", [["D2 제8조 ②"]], holdout=True, text=SECRET))
    far, near = found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조"), found("D2 제8조", "D4 제1조", "D3 제4조")
    return write_run(cases, {("x01", 1): WRONG | {"retrieval": far}, ("x01", 2): {"retrieval": far}, ("x02", 1): WRONG | {"retrieval": far}, ("x02", 2): WRONG | {"retrieval": near},
                             ("x03", 1): WRONG | {"retrieval": near}, ("x03", 2): {"retrieval": near}, ("h01", 1): WRONG | {"retrieval": far}, ("h01", 2): WRONG | {"retrieval": far}}, repeats=2)


def test_the_causes_add_up(mixed, cells):
    _, wrong, doubt, total = causes(mixed)
    assert [(r["case"], r["attempt"], r["cause"]) for r in wrong] == [("x01", 1, "순위"), ("x02", 1, "1단계 검색"), ("x03", 1, "읽어야 한다"), ("x02", 2, "1단계 검색")] or \
        sorted((r["case"], r["attempt"], r["cause"]) for r in wrong) == [("x01", 1, "순위"), ("x02", 1, "1단계 검색"), ("x02", 2, "1단계 검색"), ("x03", 1, "읽어야 한다")]
    text = render(mixed)
    assert total == 6 and cells(text, "합")[0] == "4" if text.count("| **합**") == 1 else "| **합** | **4** |" in text
    assert [x for r in wrong for x in r["lost"] if x].count("순위") == 2 and "| 순위 | 2 |" in text        # 답은 하나로, 근거는 따로 센다


def test_lucky_answers_are_pointed_out(mixed):
    """필요한 글을 받지 못했는데 맞다고 센 답이다. 틀린 답에는 넣지 않는다."""
    _, wrong, doubt, _ = causes(mixed)
    assert [(r["case"], r["attempt"]) for r in doubt] == [("x01", 2)] and "의심" in render(mixed)


def test_holdout_stays_closed(mixed):
    text = render(mixed)
    assert not [w for w in ("h01", SECRET, "장화") if w in text]
    with pytest.raises(ValueError):
        mark(mixed, "h01", "채점", "까닭", "나")


def test_a_person_decides_the_rest(mixed):
    assert "읽을 답이 남았다" in render(mixed)
    assert mark(mixed, "x03", "넣었지만 잘못 읽음", "14일을 7일로 읽었다", "나") == [1]
    assert mark(mixed, "x03", "채점", "7일이라는 말은 다른 글을 옮긴 것이다", "나") == [1]                 # 다시 정하면 나중 것
    assert mark(mixed, "x01", "채점", "우연히 14가 들어 있다", "나", attempt=2) == [2]
    [row] = [r for r in causes(mixed)[1] if r["case"] == "x03"]
    assert (row["cause"], row["by"], row["code"]) == ("채점", "사람", "읽어야 한다")
    text = render(mixed)
    assert "코드 채점 2/6" in text and "고친 셈 2/6" in text                                              # 잘못 틀린 것 하나를 더하고 우연히 맞은 것 하나를 뺐다
    lines = (config.CAUSES_DIR / f"{mixed.stem}.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3 and {"case", "attempt", "cause", "why", "by"} <= json.loads(lines[0]).keys()


def test_marks_need_a_reason_and_a_known_name(mixed):
    for case, cause, why, by in (("x03", "채점", " ", "나"), ("x03", "느낌", "까닭", "나"), ("x03", "채점", "까닭", ""), ("x09", "채점", "까닭", "나")):
        with pytest.raises(ValueError):
            mark(mixed, case, cause, why, by)
    with pytest.raises(ValueError):
        mark(mixed, "x01", "순위", "성공으로 센 답에는 쓸 수 없다", "나", attempt=2)
    assert not config.CAUSES_DIR.exists() or not list(config.CAUSES_DIR.iterdir())


def test_twelve_names():
    assert set(CAUSES) == {"문서에 없다", "문서 준비", "청킹", "1단계 검색", "순위", "필터", "토큰 상한", "검색을 건너뜀", "넣었지만 잘못 읽음", "채점", "끝나지 않은 답", "확인 못 함"}


def test_record_is_not_touched(mixed):
    before = mixed.read_bytes()
    render(mixed), mark(mixed, "x03", "채점", "까닭", "나")
    assert mixed.read_bytes() == before
