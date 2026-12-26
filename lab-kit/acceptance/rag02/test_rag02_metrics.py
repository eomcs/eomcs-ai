"""RAG 2장 인수 테스트: 순위 지표와 근거 충실도를 세는 규칙(약속 파일 12-4). 값은 모두 손으로 계산했다."""
import pytest

from rag.metrics import average, faithfulness, rank_metrics, verdict

HALF = 1 / 2


@pytest.mark.parametrize("required, hits, k, expected", [
    ([["A"]], [["A"], []], 2, (1, 1, 1, 1)),
    ([["A"]], [[], ["A"], []], 1, (0, 0, 0, HALF)),                      # MRR은 k에서 끊지 않는다
    ([["A"], ["B"]], [["A"], ["A"]], 2, (1, HALF, 0, 1)),               # 같은 근거는 한 번이다
    ([["A"], ["B"]], [["A"], ["B"]], 2, (1, 1, 1, 1)),
    ([["A", "A2"]], [["A"], ["A2"]], 2, (1, 1, 1, 1)),                  # 대신할 수 있는 근거를 둘 다 찾아도 한 번이다
    ([["A"], ["B", "B2"]], [["B"], ["B2"], []], 3, (1, HALF, 0, 1)),    # 대신하는 근거가 다른 묶음을 채우지 않는다
    ([["A"], ["B"]], [["A", "B"], []], 2, (1, 1, 1, 1)),                 # 조각 하나가 둘을 담았다
    ([["A"]], [[], [], []], 3, (0, 0, 0, 0)),
    ([["A"]], [], 3, (0, 0, 0, 0)),
    ([["A"], ["B"], ["C"]], [[], ["C"], ["B"], ["A"]], 3, (1, 2 / 3, 0, HALF)),
    ([["A"]], [["A"]], 5, (1, 1, 1, 1)),                                 # 찾은 것이 k보다 적다
])
def test_one_question(required, hits, k, expected):
    got = rank_metrics(required, hits, k)
    assert (got["hit"], got["recall"], got["all"], got["mrr"]) == pytest.approx(expected)


def test_hit_alone_cannot_tell_them_apart():
    twice, both = rank_metrics([["A"], ["B"]], [["A"], ["A"]], 2), rank_metrics([["A"], ["B"]], [["A"], ["B"]], 2)
    assert twice["hit"] == both["hit"] and twice["mrr"] == both["mrr"]
    assert twice["recall"] < both["recall"] and twice["all"] < both["all"]


def test_question_without_evidence_cannot_be_counted():
    with pytest.raises(ValueError):
        rank_metrics([], [["A"]], 3)


def test_average_leaves_out_what_was_not_measured():
    rows = [rank_metrics([["A"], ["B"]], [["A"], ["A"]], 2), rank_metrics([["A"]], [[], []], 2), None]
    got = average(rows)
    assert got["count"] == 2 and (got["hit"], got["recall"], got["all"], got["mrr"]) == pytest.approx((HALF, 1 / 4, 0, HALF))


@pytest.mark.parametrize("rows", [[], [None, None]])
def test_nothing_measured_is_not_zero(rows):
    got = average(rows)
    assert got["count"] == 0 and got["hit"] is None and got["recall"] is None and got["all"] is None and got["mrr"] is None


@pytest.mark.parametrize("claims, expected", [
    (["뒷받침됨", "아님"], "미충족"), (["뒷받침됨"], "충족"), (["뒷받침됨", "모름"], "모름"), ([], "해당 없음"), (None, "미채점"),
    (["모름", "아님"], "미충족"), (["뒷받침됨", "뒷받침됨"], "충족")])
def test_claims_become_one_verdict(claims, expected):
    assert verdict(claims) == expected


def test_unknown_word_is_an_error():
    with pytest.raises(ValueError):
        verdict(["뒷받침됨", "대체로 맞음"])


def test_faithfulness_of_the_five_answers():
    got = faithfulness(["미충족", "충족", "모름", "해당 없음", "미채점"])
    assert got["score"] == pytest.approx(1 / 3) and got["judged"] == 3
    assert [got[name] for name in ("충족", "미충족", "모름", "해당 없음", "미채점")] == [1] * 5


@pytest.mark.parametrize("verdicts", [[], ["해당 없음", "미채점"]])
def test_nothing_judged_is_not_zero(verdicts):
    got = faithfulness(verdicts)
    assert got["judged"] == 0 and got["score"] is None
