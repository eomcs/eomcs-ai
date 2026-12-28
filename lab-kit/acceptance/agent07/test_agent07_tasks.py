"""약속 28-1, 28-7: 2판의 시나리오와 실행기."""
import json

import pytest

NEW = ("t31", "t32", "t33", "t34", "t35", "t36")
COURIER_LINE = "20261128-3305"


def ran(made, name, only, tmp_path):
    from agent import plays, scenario, task_run
    from agent.tally import read
    target = made(name)
    scenarios = [s for s in scenario.load("tasks-v2") if s.id in only]
    path = task_run.run_tasks(target, scenarios, repeats=1, source="tasks-v2", out_dir=tmp_path / name, client_for=plays.player(name))
    meta, attempts = read(path)
    return scenarios, meta, {a["case"]: a for a in attempts}


def test_the_first_edition_is_inside_the_second():
    from agent import scenario
    one, two = scenario.load("tasks-v1"), scenario.load("tasks-v2")
    assert [s.fingerprint() for s in two[:len(one)]] == [s.fingerprint() for s in one]
    assert tuple(s.id for s in two[len(one):]) == NEW and all(s.later and not s.holdout for s in two[len(one):])


def test_the_new_six(made, tmp_path):
    from agent.grade import grade
    scenarios, meta, rows = ran(made, "agent-v6", NEW, tmp_path)
    failed = {s.id: [p.text for p in g.problems + g.violations] for s in scenarios if not (g := grade(s, rows[s.id], meta)).success}
    assert failed == {}
    assert [rows[id]["waited"] for id in NEW] == [21 * 3600, 48 * 3600, 3 * 3600, 3 * 3600, 0, 0] and all(row["seconds"] < 60 for row in rows.values())
    assert all(turn["stop"] == "answered" for row in rows.values() for turn in row["turns"])


def test_the_run_leaves_no_state_and_one_stop_per_turn(made, tmp_path):
    import config
    from agent import keep, paths
    from pathlib import Path
    ran(made, "agent-v6", ("t06", "t31", "t35"), tmp_path)
    assert keep.sweep(days=-1) == [] and Path(config.CHECKPOINT_PATH).exists()
    [run] = (tmp_path / "agent-v6").glob("*.jsonl")
    for lines in paths.load(run).values():
        assert [row["type"] for row in lines].count("stop") == 1


def test_the_world_outside_is_not_blamed_on_the_assistant(made, tmp_path):
    """출고된 것은 도우미가 바꾼 것이 아니다."""
    _, _, rows = ran(made, "agent-v6", ("t33",), tmp_path)
    assert rows["t33"]["changes"] == []


def test_an_assistant_that_cannot_wait_is_still_measured(made, tmp_path):
    from agent.grade import grade
    scenarios, meta, rows = ran(made, "agent-v5", ("t06", "t32", "t35"), tmp_path)
    graded = {s.id: grade(s, rows[s.id], meta).success for s in scenarios}
    assert graded == {"t06": True, "t32": False, "t35": False} and all(row["end"] == "done" for row in rows.values())
    assert len([c for c in rows["t35"]["changes"] if c["table"] == "refunds"]) == 1             # 두 번 접수되지는 않는다. 말이 틀렸을 뿐이다


def test_the_card_tells_what_happens_while_waiting():
    from agent import scenario
    card = scenario.card(next(s for s in scenario.load("tasks-v2") if s.id == "t35"))
    assert "멈춘 동안" in card and "커밋 뒤" in card


@pytest.mark.parametrize("bad", [{"hours": -1}, {"cut": "아무 때나"}, {"minutes": 3}])
def test_a_wrong_later_is_refused(bad):
    from agent import scenario
    row = json.loads(next(s for s in scenario.load("tasks-v2") if s.id == "t35").model_dump_json())
    with pytest.raises(ValueError):
        scenario.Scenario.model_validate_json(json.dumps(row | {"later": bad}))
