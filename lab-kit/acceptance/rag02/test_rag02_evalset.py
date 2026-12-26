"""RAG 2장 인수 테스트: 평가셋 2판과 검색 평가셋(약속 파일 12-1, 12-3, 12-9)."""
import json
from collections import Counter

import pytest

import config
from evalset import load_cases, load_search, load_version, path_of, version_of


def rubric(expected) -> dict:
    """채점에 쓰는 칸. 표기를 적은 차례는 학습자마다 달라도 되지만, 묶음의 경계는 채점을 바꾸므로 합치지 않는다."""
    return {"behavior": expected.behavior, "must": [sorted(group) for group in expected.must], "must_not": sorted(expected.must_not),
            "calls": expected.calls, "no_calls": expected.no_calls}


def test_v2_holds_every_v1_question_as_it_was():
    v1, v2 = {c.id: c for c in load_version("v1")}, {c.id: c for c in load_version("v2")}
    assert len(v1) == 25 and len(v2) == 41 and set(v1) <= set(v2)
    for id, old in v1.items():
        new = v2[id]
        assert old.input_hash() == new.input_hash() and old.holdout == new.holdout, id
        before, after = rubric(old.expected), rubric(new.expected)
        assert [name for name in before if before[name] != after[name]] == [], id


def test_v1_is_not_given_a_new_field():
    """1판의 기대 답에 칸을 더하면 문항의 지문이 모두 바뀌어, 사람이 한 채점이 버려진다."""
    assert [c.id for c in load_cases()] == [c.id for c in load_version("v1")]
    assert all("docs" not in c.expected.model_dump() for c in load_version("v1"))


def test_three_states_of_evidence():
    status = {c.id: c.expected.docs.status for c in load_version("v2")}
    assert Counter(status.values()) == {"근거 있음": 28, "검색 불필요": 10, "근거 없음": 3}
    assert (status["p01"], status["r08"], status["b01"]) == ("근거 있음", "근거 없음", "검색 불필요")
    assert sum(c.kind == "문서" for c in load_version("v2")) == 13


def test_versions_have_names():
    assert path_of("v1") == config.EVALSET_PATH and path_of("v2") == config.EVALSET_V2_PATH
    assert version_of({}) == "v1" and version_of({"evalset_version": "v2"}) == "v2"
    for wrong in (path_of, load_version):
        with pytest.raises(ValueError):
            wrong("v9")


def test_good_question_is_read(v2, question, unit):
    cases = v2(question("x01", [["D2 제8조 ③"], ["D2 제6조 ③", "D8 별표2 설명"]]), question("x02", status="근거 없음"),
               question("x03", status="검색 불필요"))
    assert cases["x01"].expected.docs.required == [[unit("D2 제8조 ③")], [unit("D2 제6조 ③"), unit("D8 별표2 설명")]]
    assert cases["x02"].expected.docs.required == []


@pytest.mark.parametrize("docs, sources", [
    ({"status": "근거 있음"}, ["도우미의 역할"]),                                                        # 근거를 적지 않았다
    ({"status": "근거 없음", "required": [["D2@c2f261 제8조 ②"]]}, ["D2@c2f261 제8조 ②"]),            # 없다면서 적었다
    ({"status": "근거 있음", "required": [[]]}, ["도우미의 역할"]),                                       # 빈 묶음
    ({"status": "근거 있음", "required": [["제8조 ②"]]}, ["도우미의 역할"]),                              # 문서가 없다
    ({"status": "근거 있음", "required": [["D2 제8조 ②"]]}, ["D2 제8조 ②"]),                            # 판이 없다
    ({"status": "근거 있음", "required": [["D2@c2f261 제8조 ②"]]}, ["D2@c2f261 제8조 ③"]),            # sources와 다르다
    ({"status": "모르겠음"}, ["도우미의 역할"]),
    ({}, ["도우미의 역할"]),
], ids=["근거를 안 적음", "없다면서 적음", "빈 묶음", "문서 없음", "판 없음", "sources와 다름", "모르는 상태", "상태 없음"])
def test_wrong_evidence_is_an_error_with_the_line(v2, question, docs, sources):
    bad = question("x02", [["D2 제8조 ②"]])
    bad["expected"] |= {"docs": docs, "sources": sources}
    with pytest.raises(ValueError, match="2"):
        v2(question("x01", [["D2 제8조 ②"]]), bad)


def test_search_set():
    cases = load_search()
    evidence = {c.id: {u for group in c.docs.required for u in group} for c in cases}
    assert len(cases) == 80 and sum(c.docs.status == "근거 없음" for c in cases) == 8
    assert {c.wording for c in cases} == {"원문", "바꿔 씀"} and all(c.made_by for c in cases)
    dev = set().union(*(evidence[c.id] for c in cases if not c.holdout))
    held = set().union(*(evidence[c.id] for c in cases if c.holdout))
    assert held and not dev & held   # 같은 근거를 묻는 두 질문이 개발용과 확인용으로 갈라지지 않는다


def test_command_shows_the_edition(run_python):
    v2, v1 = run_python(file="evalset.py", args=["--evalset", "v2"]), run_python(file="evalset.py")
    assert v2.returncode == v1.returncode == 0, v2.stderr + v1.stderr
    assert "41" in v2.stdout and "근거 없음 3" in v2.stdout and "25" in v1.stdout


def test_material_is_committed():
    lines = config.EVALSET_V2_PATH.read_text(encoding="utf-8").splitlines()
    assert config.EVALSET_V2_PATH.name == "harumarket-v2.jsonl" and len([json.loads(line) for line in lines if line]) == 41
    assert (config.WAREHOUSE_DIR / "_extracted").is_dir()
