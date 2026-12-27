"""답 하나를 일곱 단계로 따라간다(약속 21-1). 기록만 읽는다. 모델도 임베딩도 부르지 않는다."""
import pytest

from rag.steps import STEPS, follow, render

WRONG = {"text": "7일입니다."}
RULE = [["D2 제8조 ②"]]


@pytest.fixture
def one(v2, question, write_run):
    """one([[근거]…], {답의 칸}) → 그 답 하나를 따라간 것."""
    def make(required, changes: dict, **how) -> dict:
        cases = v2(question("x01", required))
        return follow(write_run(cases, {("x01", 1): WRONG | changes}, **how), "x01", 1)
    return make


def verdicts(d: dict, n: int = 0) -> list[str]:
    return [d["evidence"][n]["steps"][name][0] for name in STEPS]


def test_seven_steps_in_the_order_we_really_do():
    """권한과 상태는 찾기 전에 건다. 후보 뒤에 두면 거른 문서가 '찾지 못한 것'으로 보인다."""
    assert STEPS == ("문서", "정제한 글", "거르기", "1단계 후보", "순위", "실제 입력", "읽고 인용")


# ── 처음 빠진 곳 ────────────────────────────────────────────────
def test_first_loss_is_named(one, found):
    first = lambda *names, **how: one(RULE, {"retrieval": found(*names, **how)})["evidence"][0]["first"]
    assert first("D4 제1조", "D1 제1조", "D3 제4조", "D4 제2조") == "1단계 후보"
    assert first("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조") == "순위"
    assert first("D4 제1조", "D2 제8조", "D3 제4조", dropped=["D2 제8조"]) == "실제 입력"
    assert first("D2 제8조", "D4 제1조", "D3 제4조") == "있음"


def test_rank_is_shown_as_evidence(one, found):
    """'순위에서 밀렸다'만으로는 k를 늘릴지 순위를 고칠지 정할 수 없다."""
    d = one(RULE, {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조")})
    verdict, why = d["evidence"][0]["steps"]["1단계 후보"]
    assert verdict == "있음" and "4위" in why and d["evidence"][0]["steps"]["순위"][0] == "없음"


def test_candidates_are_judged_by_the_widened_place(one, found, pieces):
    """작게 찾고 크게 넣는다. 항 하나로 찾아 조 전체를 넣었으면, 그 조의 다른 항도 후보에 있던 것이다."""
    seen = found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조 ①")
    [whole] = pieces("D2 제8조")
    seen["candidates"][3]["wide"] = whole["span"]
    d = one(RULE, {"retrieval": seen})
    assert d["evidence"][0]["steps"]["1단계 후보"][0] == "있음" and d["evidence"][0]["first"] == "순위"


def test_filter_and_missing_document(one, found):
    seen = {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조")}
    assert one([["D5 제1조"]], seen)["evidence"][0]["first"] == "거르기"
    gone = one([["N07 ¶1"]], seen)
    assert gone["evidence"][0]["first"] == "문서"
    assert verdicts(gone)[1:5] == ["해당 없음"] * 4        # 없는 문서를 걸렀다거나 못 찾았다고 적지 않는다


def test_each_evidence_is_followed_alone(one, found):
    """둘 가운데 하나만 빠졌으면 빠진 것만 말한다."""
    d = one([["D2 제8조 ②"], ["D2 제10조 ③"]], {"retrieval": found("D2 제8조", "D4 제1조", "D3 제4조")})
    assert [e["first"] for e in d["evidence"]] == ["있음", "1단계 후보"]
    assert verdicts(d, 0)[5] == "있음" and verdicts(d, 1)[5] == "없음"


def test_recovered_evidence_is_not_a_loss(one, found, pieces):
    """순위에 없었지만 실제로는 넣었다. 처음 빠진 곳으로 세면 엉뚱한 단계를 고친다."""
    seen = found("D4 제1조", "D1 제1조", "D3 제4조")
    [extra] = pieces("D2 제8조")
    seen["context"].append({k: extra[k] for k in ("id", "doc", "ver", "where", "span")})
    assert one(RULE, {"retrieval": seen})["evidence"][0]["first"] == "복구"


# ── 모르는 것은 모른다고 ───────────────────────────────────────────
def test_unknown_stays_unknown(one, found):
    old = found("D4 제1조", "D1 제1조", "D3 제4조")
    for p in old["candidates"]:
        del p["wide"]                                      # 8장 전의 기록. 어디까지 넓혔는지 모른다
    d = one(RULE, {"retrieval": old})
    assert d["evidence"][0]["steps"]["1단계 후보"][0] == "확인 못 함" and d["evidence"][0]["first"] == "확인 못 함"
    broken = one(RULE, {"retrieval": found("D4 제1조", error="끊김"), "status": "error"})
    assert set(verdicts(broken)) == {"확인 못 함"}


def test_no_search_has_no_candidates(one, all_in):
    for d in (one(RULE, {"retrieval": all_in("D2 제8조")}, how="whole"), one(RULE, {}, how="v6")):
        assert verdicts(d)[3:6] == ["해당 없음", "해당 없음", "있음"] and d["evidence"][0]["first"] == "있음"


# ── 한 건을 정해야 한다 ────────────────────────────────────────────
@pytest.fixture
def three(v2, question, found, write_run):
    cases = v2(question("x01", RULE), question("h01", RULE, holdout=True))
    lost, kept = found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조"), found("D2 제8조")
    return write_run(cases, {("x01", 1): WRONG | {"retrieval": lost}, ("x01", 2): {"retrieval": kept}, ("x01", 3): {"retrieval": kept},
                             ("h01", 1): WRONG | {"retrieval": lost}, ("h01", 2): {}, ("h01", 3): {}}, repeats=3)


def test_other_attempts_are_not_evidence(three):
    assert follow(three, "x01", 1)["evidence"][0]["first"] == "순위" and follow(three, "x01", 2)["evidence"][0]["first"] == "있음"
    assert (follow(three, "x01", 1)["success"], follow(three, "x01", 2)["success"]) == (False, True)


def test_not_exactly_one_answer_stops(three):
    with pytest.raises(ValueError, match="3건"):
        follow(three, "x01")
    for case, n in (("x01", 9), ("x99", 1)):
        with pytest.raises(ValueError, match="0건"):
            follow(three, case, n)


def test_holdout_is_never_opened(three):
    with pytest.raises(ValueError, match="확인용") as stopped:
        follow(three, "h01", 1)
    assert "제8조" not in str(stopped.value) and "7일" not in str(stopped.value)


# ── 보여 주기 ───────────────────────────────────────────────────
def test_page_shows_every_step_and_the_answer(one, found):
    page = render(one(RULE, {"retrieval": found("D4 제1조", "D1 제1조", "D3 제4조", "D2 제8조")}))
    assert all(name in page for name in STEPS) and "처음 빠진 곳: 순위" in page and "7일입니다." in page


def test_all_given_leaves_the_judgement_to_a_person(one, found):
    """근거를 모두 받고 틀렸다. 잘못 읽었는지 채점이 틀렸는지는 기록이 말하지 못한다."""
    page = render(one(RULE, {"retrieval": found("D2 제8조", "D4 제1조", "D3 제4조")}))
    assert "처음 빠진 곳" not in page and "읽고 정한다" in page


def test_nothing_is_written(three, folders):
    before = {p: p.read_bytes() for p in folders.rglob("*") if p.is_file()}
    render(follow(three, "x01", 1))
    assert {p: p.read_bytes() for p in folders.rglob("*") if p.is_file()} == before
