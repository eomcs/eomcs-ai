"""33-3: 유효한 실패마다 원인이 하나이고, 더하면 실패의 수가 되는가."""
import copy

import pytest


def test_every_valid_failure_waits_for_a_person(desk):
    from agent.causes import render, sheet
    path = desk.run("r-one", rounds={"t01": "oxl", "t02": "eoo"})
    s = sheet(path)
    assert {(f.case, f.round) for f in s.failures} == {("t01", 2), ("t01", 3), ("t02", 1)} and s.unread == 3 and sum(s.counts.values()) == 0
    assert all(f.cause is None and f.where for f in s.failures)
    assert next(f.hint for f in s.failures if f.round == 3) == "상한" and "3 = 3" in render([s])


def test_the_sum_is_the_number_of_failures(desk):
    from agent.causes import mark, sheet
    path = desk.run("r-one", rounds={"t01": "xxx"})
    mark(path, "t01", 1, "결과를 잘못 읽음", "금액을 다르게 말했다", "나")
    mark(path, "t01", 2, "채점 잘못", "뜻은 맞는데 표기를 몰랐다", "나")
    mark(path, "t01", 1, "인자 틀림", "다시 읽으니 넣은 값이 틀렸다", "나")
    s = sheet(path)
    assert (s.counts["결과를 잘못 읽음"], s.counts["인자 틀림"], s.counts["채점 잘못"], s.unread) == (0, 1, 1, 1)
    assert sum(s.counts.values()) + s.unread == len(s.failures) == 3


@pytest.mark.parametrize("case, round_, cause, why, by", [
    ("t01", 1, "모델이 못함", "까닭", "나"), ("t01", 1, "상한", " ", "나"), ("t01", 1, "상한", "까닭", ""), ("t01", 2, "상한", "까닭", "나"), ("t77", 1, "상한", "까닭", "나"), ("t99", 1, "상한", "까닭", "나")])
def test_mark_refuses(desk, case, round_, cause, why, by):
    from agent.causes import mark, sheet
    desk.scenarios("s1", dev=("t01",), held=("t99",))
    path = desk.run("r-one", rounds={"t01": "xoo", "t99": "xxx"})
    with pytest.raises(ValueError):
        mark(path, case, round_, cause, why, by)
    assert sheet(path).unread == 1


def test_voids_and_holdout_are_not_causes(desk):
    from agent.causes import render, sheet
    desk.scenarios("s1", dev=("t01",), held=("t99",))

    def spoiled(row):
        if (row["case"], row["round"]) == ("t01", 1):
            return [copy.deepcopy(row) | {"void": "고객 역할의 잘못", "end": "void", "approvals": []}, row | {"try": 2, "void": "고객 역할의 잘못", "end": "void"}]
    s = sheet(desk.run("r-one", rounds={"t99": "xxx"}, change=spoiled))
    assert (s.failures, s.voids, s.violations) == ([], 1, 1) and "t99" not in render([s])


def test_a_mark_outlives_the_repaired_grading(desk):
    from agent.causes import mark, render, sheet
    path = desk.run("r-one", rounds={"t01": "xoo"})
    mark(path, "t01", 1, "채점 잘못", "뜻은 맞는데 표기를 몰랐다", "나")
    desk.run("r-one")                                                # 채점을 고쳐 성공이 된 것과 같다
    s = sheet(path)
    assert s.failures == [] and len(s.stale) == 1 and "t01" in render([s])


def test_the_command_writes_one_cause(desk, monkeypatch, capsys):
    from agent import causes
    path = desk.run("r-one", rounds={"t01": "oxo"})

    def command(*args):
        monkeypatch.setattr("sys.argv", ["agent.causes", path, *args])
        causes.main()
        return capsys.readouterr().out
    command("--set", "t01", "2", "인자 틀림", "--why", "다른 주문번호를 넣었다", "--by", "나")
    assert "다른 주문번호를 넣었다" in command() and causes.sheet(path).counts["인자 틀림"] == 1
    with pytest.raises(SystemExit) as e:
        command("--set", "t01", "2", "인자 틀림")
    assert e.value.code
