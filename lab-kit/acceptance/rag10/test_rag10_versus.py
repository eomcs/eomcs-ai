"""한 표에 놓기(약속 20-3): 무엇이 달랐는지부터 적고, 재지 않은 것과 해당 없는 것을 0으로 적지 않는다."""
import json

import pytest

from rag.versus import differences, versus
from score import load_run

WRONG = {"text": "7일입니다."}
SECRET = "보라색 장화를 겨울에 바꾸면 얼마를 내나요?"


@pytest.fixture
def cases(v2, question):
    return v2(question("x01", [["D2 제8조 ②"]]), question("x02", [["D2 제10조 ③"]]), question("x03", status="검색 불필요"), question("h01", [["D2 제8조 ②"]], holdout=True, text=SECRET))


@pytest.fixture
def pair(cases, found, all_in, write_run):
    """같은 문서를 통째로 넣은 실행과 찾아서 넣은 실행. x01은 나아지고 x02는 나빠졌다."""
    whole, near = all_in("D2 제8조", "D2 제10조", "D4 제1조"), found("D2 제8조", "D4 제1조", "D3 제4조")
    a = write_run(cases, {("x01", 1): WRONG | {"retrieval": whole}, ("x02", 1): {"retrieval": whole}, ("x03", 1): {"retrieval": whole}, ("h01", 1): {"retrieval": whole}}, how="whole")
    b = write_run(cases, {("x01", 1): {"retrieval": near}, ("x02", 1): WRONG | {"retrieval": near}, ("x03", 1): {"retrieval": near}, ("h01", 1): WRONG | {"retrieval": near}}, name="bbbb")
    return a, b


def meta(path) -> dict:
    return load_run(path).meta


def test_only_one_thing_differs(pair):
    assert differences(*map(meta, pair)) == ["넣는 방법"]
    text = versus(list(pair))
    assert "다른 것 1가지" in text and "말할 수 없다" not in text


def test_two_things_differ_and_the_table_says_so(cases, found, write_run):
    near = {("x01", 1): {"retrieval": found("D2 제8조")}}
    a, b = write_run(cases, near), write_run(cases, near, name="bbbb", docs=("D1", "D2", "D3", "D4", "N07"), system="s2")
    assert set(differences(meta(a), meta(b))) == {"볼 수 있는 문서", "지시"} and "말할 수 없다" in versus([a, b])


def test_hidden_documents_are_not_a_difference(cases, found, write_run):
    """색인의 문서가 달라도 이 고객이 볼 수 있는 것이 같으면 같은 자료다. D5는 판매자용이다."""
    near = {("x01", 1): {"retrieval": found("D2 제8조")}}
    a, b = write_run(cases, near), write_run(cases, near, name="bbbb", docs=("D1", "D2", "D3", "D4", "D6", "D8"))
    assert differences(meta(a), meta(b)) == []


def test_another_edition_is_another_document(cases, found, write_run):
    near = {("x01", 1): {"retrieval": found("D2 제8조")}}
    a, b = write_run(cases, near), write_run(cases, near, name="bbbb")
    changed = meta(b)
    changed["settings"]["retrieval"]["docs"]["D2"] = "000000"
    assert differences(meta(a), changed) == ["볼 수 있는 문서"]


def test_searching_differently_is_a_difference(cases, found, write_run):
    near = {("x01", 1): {"retrieval": found("D2 제8조")}}
    a, b = write_run(cases, near), write_run(cases, near, name="bbbb", steps=["hyde"])
    assert differences(meta(a), meta(b)) == ["찾는 방법"]


def test_v6_reads_the_same_books(cases, all_in, write_run):
    """v6과 rag-whole은 같은 규정집을 다른 자리에 넣는다."""
    a = write_run(cases, {("x01", 1): {}}, how="v6")
    b = write_run(cases, {("x01", 1): {"retrieval": all_in("D2 제8조")}}, how="whole", name="bbbb", system="s2")
    assert set(differences(meta(a), meta(b))) == {"넣는 방법", "지시"}
    gone = meta(a)
    gone["settings"]["handbook"]["sha"] = "000000000000"                      # 규정집이 그 뒤에 바뀌어 무엇을 넣었는지 모른다
    assert "볼 수 있는 문서" in differences(gone, meta(b))


def test_numbers(pair, cells):
    text = versus(list(pair))
    assert cells(text, "전체 성공") == ["2/3 (67%)", "2/3 (67%)"] and cells(text, "규정 성공") == ["2/3", "2/3"]
    assert cells(text, "넣은 것에 근거가 모두") == ["2/2", "1/2"] and "aaaa" in text and "bbbb" in text


def test_not_applicable_is_not_zero(pair, cells):
    text = versus(list(pair))
    for name in ("모두@k", "검색이 필요 없는데 찾은 답", "근거가 있는데 찾지 않은 답"):
        assert cells(text, name)[0] == "해당 없음", name
    assert cells(text, "검색이 필요 없는데 찾은 답")[1] == "1/1" and cells(text, "근거가 있는데 찾지 않은 답")[1] == "0/2"
    for name in ("답 하나의 값", "첫 글자", "전체 시간", "근거 충실도"):
        assert cells(text, name) == ["미측정", "미측정"], name


def test_measured_values_are_shown(cases, found, write_run, cells):
    timed = {"cost_usd": 0.001, "cost_complete": True, "first_text": 1.5, "elapsed": 2.5}
    a = write_run(cases, {("x01", 1): {"retrieval": found("D2 제8조")} | timed})
    text = versus([a, a])
    assert "1.4" in cells(text, "답 하나의 값")[0] and "1.5" in cells(text, "첫 글자")[0] and "2.5" in cells(text, "전체 시간")[0]


def test_faithfulness_counts_people_only(pair, folders, cells):
    (folders / "faithful").mkdir()
    (folders / "faithful" / pair[1].name).write_text(json.dumps({"case": "x01", "attempt": 1, "claims": ["뒷받침됨"], "by": "나", "reason": "", "time": ""}, ensure_ascii=False) + "\n", encoding="utf-8")
    got = cells(versus(list(pair)), "근거 충실도")
    assert got[0] == "미측정" and got[1].startswith("1/1") and "미채점 1" in got[1]


def test_worse_is_always_written(pair):
    text = versus(list(pair))
    [better], [worse] = ([line for line in text.splitlines() if line.startswith(f"- {name} 문항")] for name in ("나아진", "나빠진"))
    assert "x01 0/1→1/1" in better and "x02 1/1→0/1" in worse
    same = versus([pair[0], pair[0]])
    assert len([line for line in same.splitlines() if "문항 0개" in line and "없음" in line]) == 2


def test_only_what_both_answered(cases, found, write_run, cells):
    near = found("D2 제8조")
    a = write_run(cases, {("x01", 1): {"retrieval": near}, ("x02", 1): {"retrieval": near}})
    b = write_run(cases, {("x01", 1): {"retrieval": near}}, name="bbbb")
    text = versus([a, b])
    assert cells(text, "전체 성공") == ["1/1 (100%)", "1/1 (100%)"] and "x02" in text


def test_other_edition_of_the_questions_is_refused(pair):
    lines = pair[1].read_text(encoding="utf-8").splitlines()
    head = json.loads(lines[0]) | {"evalset_hash": "000000000000"}
    pair[1].write_text("\n".join([json.dumps(head, ensure_ascii=False), *lines[1:]]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        versus(list(pair))


def test_holdout_shows_totals_only(pair, cells):
    dev, held = versus(list(pair)), versus(list(pair), holdout=True)
    assert cells(held, "전체 성공") == ["1/1 (100%)", "0/1 (0%)"] and "코드 채점" in held and cells(held, "근거 충실도") == ["미측정", "미측정"]
    assert not [w for w in ("h01", SECRET, "장화", "나빠진", "규정 성공") if w in held] and "h01" not in dev and SECRET not in dev


def test_no_verdict_is_written(pair):
    assert not [w for w in ("낫다", "우수", "향상", "개선", "추천", "승자") if w in versus(list(pair)) + versus(list(pair), holdout=True)]
