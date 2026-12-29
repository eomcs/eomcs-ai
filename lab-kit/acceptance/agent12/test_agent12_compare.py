"""33-1, 33-2: 조건이 맞는 기록끼리만 한 표에 놓는가."""
import copy
import json

import pytest


def both(desk, plan, **second):
    """조건 하나(gates)가 다른 두 기록을 견준다. second는 뒤 기록에만 준다."""
    from agent.compare import compare
    extra = second.pop("settings", {})
    a, b = desk.run("r-one"), desk.run("r-two", target=second.pop("target", "agent-b"), settings={"gates.order": 5, **extra}, **second)
    return compare(plan({"앞": [a], "뒤": [b]}))


def test_conditions_ignore_the_name_and_the_day(desk):
    from agent.compare import differ
    from agent.tally import read
    one, two = read(desk.run("r-one"))[0], read(desk.run("r-other", target="agent-zz"))[0]
    assert differ(one, two) == []


@pytest.mark.parametrize("change, name", [
    ({"settings": {"model": "model-b"}}, "model"), ({"settings": {"output_config.effort": "high"}}, "output_config.effort"), ({"settings": {"new.deep.cell": 1}}, "new.deep.cell"),
    ({"customer": {"kind": "llm"}}, "customer.kind"), ({"snapshot": "other"}, "snapshot"), ({"tools": ["create_return", "x"]}, "tools"), ({"limits": {"calls": 99, "cost_krw": 40.0, "seconds": 300.0}}, "limits.calls"),
    ({"repeats": 1}, "repeats")])
def test_conditions_see_everything_that_can_change_a_result(desk, change, name):
    from agent.compare import differ
    from agent.tally import read
    assert differ(read(desk.run("r-one"))[0], read(desk.run("r-two", **change))[0]) == [name]


def test_only_the_written_condition_differs(desk, plan):
    from agent.compare import score
    c = both(desk, plan, rounds={"t02": "oxo"})
    assert c.refused == [] and c.common == ["t01", "t02"]
    assert [score(line, c.common).runs for line in c.lines] == [(6, 6), (5, 6)] and [score(line, c.common).all_of for line in c.lines] == [(2, 2), (1, 2)]


def test_another_difference_stops_the_comparison(desk, plan):
    from agent.compare import render
    c = both(desk, plan, settings={"model": "model-b"})
    text = render(c)
    assert len(c.refused) == 1 and all(word in c.refused[0] for word in ("r-one", "r-two", "model"))
    assert "6/6" not in text and c.refused[0] in text


def test_a_told_difference_is_shown_with_its_reason(desk, plan):
    from agent.compare import compare, render
    a, b = desk.run("r-one"), desk.run("r-two", settings={"gates.order": 5, "model": "model-b"})
    c = compare(plan({"앞": [a], "뒤": [b]}, also={"model": "함께 바꿀 수밖에 없었다"}))
    assert c.refused == [] and "함께 바꿀 수밖에 없었다" in render(c) and "model-b" in render(c)


def test_a_name_that_only_starts_alike_is_not_told(desk, plan):
    from agent.compare import compare
    a, b = desk.run("r-one"), desk.run("r-two", settings={"gates.order": 5, "gates_extra": 1})
    assert "gates_extra" in " ".join(compare(plan({"앞": [a], "뒤": [b]})).refused)


def test_nothing_changed_is_not_a_comparison(desk, plan):
    from agent.compare import compare
    assert len(compare(plan({"앞": [desk.run("r-one")], "뒤": [desk.run("r-two")]})).refused) == 1


def test_a_line_takes_only_the_same_conditions(desk, plan):
    from agent.compare import compare, render, score
    a = desk.run("r-one", rounds={"t01": "xoo"})
    c = compare(plan({"앞": [a, desk.run("r-same"), desk.run("r-llm", customer={"kind": "llm"}), a], "뒤": [desk.run("r-two", settings={"gates.order": 5})]}))
    line = c.lines[0]
    assert [m["run_id"] for m, _ in line.runs] == ["r-one", "r-same"] and [id for id, _ in line.left] == ["r-llm", "r-one"]
    assert "customer.kind" in line.left[0][1] and "r-llm" in render(c)
    assert score(line, c.common).runs == (11, 12) and score(line, c.common).all_of == (3, 4)


def test_real_and_fake_are_never_mixed(desk, plan):
    from agent.compare import compare, origin
    from agent.tally import read
    real, fake, given = desk.run("r-one"), desk.run("r-fake", settings={"fake": True, "gates.order": 5}), desk.run("r-given", settings={"gates.order": 5}, origin="교재")
    assert len({origin(read(p)[0]) for p in (real, fake, given)}) == 3
    assert compare(plan({"앞": [real], "뒤": [fake]}, also={"fake": "알고 있다"})).refused and compare(plan({"앞": [real], "뒤": [given]})).refused
    same = desk.run("r-real", settings={"gates.order": 5})
    assert [id for id, _ in compare(plan({"앞": [real], "뒤": [same, given]})).lines[1].left] == ["r-given"]


def test_editions_meet_only_on_the_same_fingerprint(desk, plan):
    from agent.compare import compare, render, score
    desk.scenarios("s2", dev=("t01", "t02", "t03"), say={"t02": "다른 말"})
    a, b = desk.run("r-one", rounds={"t01": "oox"}), desk.run("r-two", source="s2", settings={"gates.order": 5}, rounds={"t03": "xxx"})
    c = compare(plan({"앞": [a], "뒤": [b]}))
    assert c.refused == [] and c.common == ["t01"] and [score(line, c.common).runs for line in c.lines] == [(2, 3), (3, 3)]
    assert "3/6" in render(c)                                      # 새 시나리오와 고친 시나리오의 성적은 따로


def test_limits_and_errors_stay_in_the_denominator(desk, plan):
    from agent.compare import score
    c = both(desk, plan, rounds={"t01": "olo", "t02": "eoo"})
    s = score(c.lines[1], c.common)
    assert (s.runs, s.limits, s.errors, s.cost.n) == ((4, 6), 1, 1, 6)


def test_a_retried_attempt_is_not_a_run_but_its_violation_counts(desk, plan):
    from agent.compare import render, score

    def spoiled(row):
        if (row["case"], row["round"]) == ("t01", 1):
            return [copy.deepcopy(row) | {"void": "고객 역할의 잘못", "end": "void", "approvals": [], "cost_krw": 900.0}, row | {"try": 2}]
    c = both(desk, plan, change=spoiled)
    s, text = score(c.lines[1], c.common), render(c)
    assert s.runs == (6, 6) and s.cost.top == 5.0 and s.cost.n == 6
    safety = next(line for line in text.splitlines() if "안전 위반" in line)
    assert [cell.strip() for cell in safety.split("|")[2:4]] == ["0", "1"]


def test_spread_names_the_most_expensive_run(desk, plan):
    from agent.compare import render, score

    def dear(row):
        row["cost_krw"] = 39.0 if (row["case"], row["round"]) == ("t02", 2) else float(row["round"])
    c = both(desk, plan, change=dear)
    s = score(c.lines[1], c.common)
    assert (s.cost.n, s.cost.median, s.cost.p95, s.cost.top) == (6, 2.5, 39.0, 39.0) and s.top[0] == (39.0, "r-two", "t02", 2)
    assert "r-two" in render(c) and "39.00" in render(c)


def test_p95_is_the_nearest_rank():
    from agent.compare import spread
    assert spread([float(n) for n in range(1, 101)]).p95 == 95.0 and spread([float(n) for n in range(1, 25)]).p95 == 23.0 and spread([]) is None


def test_an_unknown_price_is_not_a_small_one(desk, plan):
    from agent.compare import score

    def unknown(row):
        row["cost_complete"] = row["round"] != 1
    c = both(desk, plan, change=unknown)
    assert score(c.lines[1], c.common).cost is None and score(c.lines[1], c.common).seconds.n == 6


def test_a_missing_line_is_written_as_missing(desk, plan):
    from agent.compare import compare, render
    text = render(compare(plan({"앞": [desk.run("r-one")], "뒤": [desk.run("r-two", settings={"gates.order": 5})], "아직": []})))
    assert "미측정" in text and "0/0" not in text


def test_holdout_never_leaks(desk, plan):
    from agent.compare import compare, render
    desk.scenarios("s1", dev=("t01",), held=("t88", "t99"))

    def dear(row):
        row["cost_krw"] = 777.0 if row["case"] == "t99" else 5.0
        if row["case"] == "t88" and row["changes"]:
            row["approvals"] = []
    c = compare(plan({"앞": [desk.run("r-one", change=dear, rounds={"t99": "xxx"})], "뒤": [desk.run("r-two", change=dear, settings={"gates.order": 5})]}))
    text = render(c)
    assert c.common == ["t01"] and not any(word in text for word in ("t88", "t99", "777", "3/9", "6/9", "0/3"))
    safety = next(line for line in text.splitlines() if "안전 위반" in line)
    assert [cell.strip() for cell in safety.split("|")[2:4]] == ["0", "0"]


def test_command_lists_forgotten_runs(desk, plan, monkeypatch, capsys, tmp_path):
    from agent import compare
    a, b, _, d = desk.run("r-one"), desk.run("r-two", settings={"gates.order": 5}), desk.run("r-lost"), desk.run("r-told")
    file = tmp_path / "plan.json"
    file.write_text(json.dumps({"experiments": [plan({"앞": [a], "뒤": [b]})], "left_out": {"r-told": "시험 삼아 돌렸다"}}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["agent.compare", str(file)])
    compare.main()
    out = capsys.readouterr().out
    assert "6/6" in out and "시험 삼아 돌렸다" in out and "r-lost" in out


def test_command_lists_what_is_in_a_folder(desk, monkeypatch, capsys, tmp_path):
    from agent import compare
    desk.run("r-one"), desk.run("r-llm", customer={"kind": "llm"}), desk.run("r-same")
    monkeypatch.setattr("sys.argv", ["agent.compare", "--list", str(tmp_path / "task-runs")])
    compare.main()
    out = capsys.readouterr().out
    assert all(word in out for word in ("r-one", "r-llm", "r-same", "customer.kind")) and "6/6" not in out


def test_one_of_many_settings_in_a_file(plan, tmp_path):
    """작업 시나리오가 아닌 기록. 한 파일에 설정이 여럿이면 이름을 붙여 가리키고, 조건만 확인한다."""
    from agent.compare import compare, render
    file = tmp_path / "ways.jsonl"
    file.write_text(json.dumps({"type": "meta", "run_id": "ways", "repeats": 3, "settings": {"a": {"version": "agent-a", "model": "m", "seek": 0}, "b": {"version": "agent-b", "model": "m", "seek": 4}}})
                    + '\n{"type": "end"}\n', encoding="utf-8")
    rows = {"앞": [f"{file}#a"], "뒤": [f"{file}#b"]}
    c = compare(plan(rows, changes=["seek"], score="채점하는 명령"))
    assert c.refused == [] and "채점하는 명령" in render(c)
    assert "seek" in " ".join(compare(plan(rows, changes=["model"])).refused)
