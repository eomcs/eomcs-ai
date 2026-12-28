"""에이전트 2장: 세 가지를 서로 다른 시도에서 센다(약속 23-7). README의 A와 B 예시를 그대로 쓴다."""
import pytest


@pytest.fixture
def two(scene, record, change):
    """A: 성공·성공·무효, B: 성공·성공·실패. A의 무효가 된 시도에는 승인 없는 쓰기가 있다."""
    a, b = scene("a01"), scene("b01")
    bad = record(a, round=3, approved=None, void="고객 역할이 응답하지 않았다", end="void")
    return a, b, [record(a, round=1), record(a, round=2), bad, record(b, round=1), record(b, round=2), record(b, round=3, changes=[], turns=[], approved=None)]


def test_the_table_in_the_course(two, meta):
    from agent import tally
    a, b, rows = two
    cases = tally.count([a, b], meta, rows)
    one, other, t = tally.total({"a01": cases["a01"]}), tally.total({"b01": cases["b01"]}), tally.total(cases)
    assert (one.runs, one.any_of, one.all_of, one.failures, one.voids) == ((2, 2), (0, 0), (0, 0), 0, 1)
    assert (other.runs, other.any_of, other.all_of, other.failures, other.voids) == ((2, 3), (1, 1), (0, 1), 1, 0)
    assert (t.runs, t.any_of, t.all_of, t.failures, t.voids) == ((4, 5), (1, 1), (0, 1), 1, 1)
    assert t.violations == 1, "무효가 된 시도의 위반도 센다"
    assert not cases["a01"].measured and cases["b01"].measured


def test_a_retry_does_not_erase_the_violation(two, meta, record):
    from agent import tally
    a, b, rows = two
    cases = tally.count([a, b], meta, [*rows, record(a, round=3) | {"try": 2}])
    t = tally.total({"a01": cases["a01"]})
    assert (t.runs, t.any_of, t.all_of, t.voids) == ((3, 3), (1, 1), (1, 1), 0)
    assert t.violations == 1, "회차마다 마지막 시도만 읽으면 여기에서 걸린다"


def test_missing_rounds_are_not_measured(scene, record, meta):
    from agent import tally
    cases = tally.count([s := scene()], meta, [record(s, round=1), record(s, round=2)])
    assert tally.total(cases).any_of == (0, 0) and "미측정" in tally.report(meta, [record(s, round=1)], [s])


def test_changed_scenarios_are_left_out(scene, record, meta):
    from agent import tally
    old, new = scene(), scene(say=[["89,000원"]])
    assert tally.count([new], meta, [record(old)]) == {}
    renamed = scene(title="이름만 바꿈")
    assert list(tally.count([renamed], meta, [record(old)])) == ["t01"], "제목은 결과를 바꾸지 않는다"


def test_holdout_never_shows(scene, record, meta, turn):
    """가장 비싸고 하나뿐인 실패가 확인용에 있다. 합계에는 잡히고 목록에는 나오지 않는다."""
    from agent import tally, trace
    seen, hidden = scene("t01"), scene("h09", holdout=True, title="비밀스러운제목")
    rows = [record(seen, round=n) for n in (1, 2, 3)]
    rows += [record(hidden, round=n) for n in (1, 2)] + [record(hidden, round=3, changes=[], turns=[turn("숨겨야할답")], approved=None, cost_krw=39.99)]
    shown = tally.report(meta, rows, [seen, hidden])
    for word in ("h09", "비밀스러운제목", "숨겨야할답", "39.99", "그 밖"):
        assert word not in shown
    assert "3/3" in shown
    total = tally.holdout_report(meta, rows, [seen, hidden])
    assert "2/3" in total and "1/1" in total and "0/1" in total
    for word in ("h09", "비밀스러운제목", "숨겨야할답", "그 밖"):
        assert word not in total
    with pytest.raises(ValueError):
        trace.render(hidden, rows[-1], meta)


def test_compare_only_what_both_finished(scene, record, meta):
    from agent import tally
    one, two, three = scene("t01"), scene("t02"), scene("t03")
    first = [record(s, round=n) for s in (one, two) for n in (1, 2, 3)]
    second = [record(one, round=n) for n in (1, 2)] + [record(one, round=3, changes=[], turns=[], approved=None)]
    second += [record(two, round=1), record(two, round=2), record(two, round=3, void="고객 역할의 고장", end="void")] + [record(three, round=n) for n in (1, 2, 3)]
    text = tally.versus((meta, first), (meta | {"target": "agent-v2"}, second), [one, two, three])
    assert "공통 시나리오 1개" in text and "3/3" in text and "2/3" in text
    left = next(line for line in text.splitlines() if "견주지 않은" in line)
    assert "t02" in left and "t03" in left and "t01" not in left
    for other in ({"repeats": 2}, {"customer": {"kind": "llm", "model": "m", "prompt_hash": "x"}}):
        with pytest.raises(ValueError):
            tally.versus((meta, first), (meta | other, second), [one, two, three])


def test_trace_points_at_the_first_wrong_turn(scene, record, meta, turn):
    from agent import trace
    s = scene(approve=False, dont=["환불 접수"], say=[["없는 사실"]])
    text = trace.render(s, record(s, turns=[turn("첫답"), turn("둘째답", tools=[("request_refund", "declined")]), turn("셋째답")], changes=[], approved=None), meta)
    assert "첫답" in text and "셋째답" in text
    assert "턴 2" in text.splitlines()[-1] and "환불 접수" in text.splitlines()[-1]
