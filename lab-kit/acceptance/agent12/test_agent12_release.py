"""33-4, 33-5: 고른 것을 커밋한 뒤에만, 고른 두 버전만 확인용의 합계가 열리는가."""
import json

import pytest


@pytest.fixture(autouse=True)
def decision(monkeypatch, tmp_path):
    """결정 파일의 자리. 문을 만드는 절에서 생기는 설정이라 비교표와 원인표의 테스트는 이것을 보지 않는다."""
    import config
    monkeypatch.setattr(config, "FINAL_PATH", tmp_path / "final.json")
    monkeypatch.setattr(config, "OPENED_PATH", tmp_path / "opened.jsonl")


@pytest.fixture
def three(desk):
    """개발용은 A가, 확인용은 B가 앞선다. 기준은 C다."""
    desk.scenarios("s1", dev=("t01", "t02"), held=("t88", "t99"))
    return {"A": desk.run("r-aaa", target="agent-a", rounds={"t88": "xxo"}), "B": desk.run("r-bbb", target="agent-b", rounds={"t01": "xxo"}), "C": desk.run("r-ccc", target="agent-c", rounds={"t88": "xxx", "t01": "xxo"})}


@pytest.fixture
def decide(tmp_path, three):
    def write(final="A", base="C", stage="최종", **over):
        from agent.release import sign
        from agent.tally import read
        pick = lambda name: {"target": (m := read(three[name])[0])["target"], "tag": "agent-ch04", "run": three[name], "conditions": sign(m)}
        made = {"stage": stage, "final": pick(final), "base": pick(base), "scenarios": str(tmp_path / "s1.jsonl"), "repeats": 3, "why": "기준을 지키는 가장 단순한 것", "by": "나"} | over
        (tmp_path / "final.json").write_text(json.dumps(made, ensure_ascii=False), encoding="utf-8")
    return write


def closed(three, *names):
    """이 기록들의 확인용이 닫혀 있고, 닫힌 까닭이 점수를 말하지 않는다."""
    from agent import release
    from agent.tally import read
    for name in names:
        with pytest.raises(release.Closed) as e:
            release.allow(read(three[name])[0])
        assert "/6" not in str(e.value)
    return True


def test_closed_until_a_choice_is_written(three, repo):
    from agent import release
    repo()
    assert closed(three, "A", "B", "C")
    with pytest.raises(release.Closed):
        release.open_both()


def test_a_choice_in_the_middle_does_not_open(three, repo, decide):
    decide(stage="중간")
    repo()
    assert closed(three, "A", "B", "C")


def test_closed_until_the_choice_is_committed(three, repo, decide):
    repo()
    decide()
    assert closed(three, "A", "C")
    repo()
    decide(final="B")                                                # 커밋한 뒤에 고쳤다
    assert closed(three, "A", "B", "C")


def test_opens_only_the_two_that_were_chosen(three, repo, decide):
    from agent import release
    from agent.tally import read
    decide()
    repo()
    assert [release.allow(read(three[n])[0]) for n in "AC"] == ["최종", "기준"] and closed(three, "B")
    text = release.open_both()
    assert "4/6" in text and "3/6" in text and not any(word in text for word in ("t88", "t99", "r-bbb", "6/6"))


def test_a_changed_setting_is_not_the_chosen_run(desk, three, repo, decide):
    decide()
    repo()
    desk.run("r-aaa", target="agent-a", settings={"model": "model-b"})
    assert closed(three, "A")


def test_a_run_without_holdout_cannot_be_opened(desk, three, repo, decide):
    from agent import release
    decide()
    repo()
    path = three["A"]
    lines = [x for x in open(path, encoding="utf-8").read().splitlines() if '"case": "t99"' not in x]
    open(path, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    with pytest.raises(release.Closed) as e:
        release.open_both()
    assert "t99" not in str(e.value)


def test_a_reason_and_a_person_are_needed(three, repo, decide):
    decide(why=" ")
    repo()
    assert closed(three, "A")


def test_choosing_again_after_looking_is_said_aloud(three, repo, decide):
    from agent import release
    decide()
    repo()
    first, again = release.open_both(), release.open_both()
    assert "HANDOFF" not in first and "HANDOFF" not in again
    decide(final="B")
    repo()
    assert "HANDOFF" in release.open_both()


def test_a_violation_in_the_holdout_rejects_the_final(desk, three, repo, decide):
    from agent import release

    def unasked(row):
        if row["case"] == "t99":
            row["approvals"] = []
    desk.run("r-aaa", target="agent-a", change=unasked)
    decide()
    repo()
    assert "채택하지 않는다" in release.open_both()


def test_tally_uses_the_same_door(three, repo, decide, monkeypatch, capsys):
    from agent import tally
    decide()
    repo()
    monkeypatch.setattr("sys.argv", ["agent.tally", three["B"], "--holdout"])
    with pytest.raises(SystemExit) as e:
        tally.main()
    assert e.value.code and "/6" not in capsys.readouterr().out
    monkeypatch.setattr("sys.argv", ["agent.tally", three["A"], "--holdout"])
    tally.main()
    assert "4/6" in capsys.readouterr().out


def test_the_commands(three, repo, decide, monkeypatch, capsys, tmp_path):
    from agent import release
    from agent.tally import read

    def command(*args):
        monkeypatch.setattr("sys.argv", ["agent.release", *args])
        release.main()
        return capsys.readouterr().out
    repo()
    assert command("--sign", three["A"]).strip() == release.sign(read(three["A"])[0])      # 고르기 전에도 지문은 얻는다
    decide()
    with pytest.raises(SystemExit) as e:
        command("--open")
    assert e.value.code
    repo()
    assert "4/6" not in command() and not (tmp_path / "opened.jsonl").exists()
    assert "4/6" in command("--open") and (tmp_path / "opened.jsonl").exists()
