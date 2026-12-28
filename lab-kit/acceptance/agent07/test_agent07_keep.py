"""약속 28-5, 28-7: 저장된 것을 열고 지운다. 설정에 남는다."""
from importlib.metadata import version

import pytest
from agent07_help import ASK_CANCEL, ASK_RETURN, CANCEL, RETURN, Talk


def ids(path):
    import sqlite3
    with sqlite3.connect(path) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if r[0] in ("checkpoints", "writes")]
        return {r[0] for t in tables for r in con.execute(f"SELECT DISTINCT thread_id FROM {t}")}


def test_forget_leaves_nothing_of_that_talk(talk, tmp_path):
    import config
    from agent import keep
    other = Talk(talk.target, tmp_path / "other")
    talk.ask(ASK_CANCEL, CANCEL)
    other.ask(ASK_RETURN, RETURN)
    assert ids(config.CHECKPOINT_PATH) == {talk.conversation.id, other.conversation.id}
    keep.forget(talk.conversation.id)
    keep.forget("없는 대화")
    assert ids(config.CHECKPOINT_PATH) == {other.conversation.id} and keep.waiting(talk.conversation.id) is None and keep.waiting(other.conversation.id)


def test_the_words_are_gone_from_the_file_itself(talk):
    """줄을 지워도 파일의 빈자리에 글자가 남을 수 있다. 파일을 바이트로 연다."""
    import config
    from agent import keep
    from pathlib import Path
    place = Path(config.CHECKPOINT_PATH)
    there = lambda: sum(p.read_bytes().count(ASK_CANCEL.encode()) for p in place.parent.glob(place.name + "*"))
    talk.ask(ASK_CANCEL, CANCEL)
    assert there() > 0
    keep.forget(talk.conversation.id)
    assert there() == 0


def test_sweep_takes_only_the_old(talk):
    from agent import keep
    talk.ask(ASK_CANCEL, CANCEL)
    assert keep.sweep() == [] and keep.waiting(talk.conversation.id)
    assert keep.sweep(days=-1) == [talk.conversation.id] and keep.waiting(talk.conversation.id) is None


def test_the_place_is_read_every_turn_and_stays_out_of_git(talk, tmp_path, monkeypatch):
    import config
    monkeypatch.setattr(config, "CHECKPOINT_PATH", tmp_path / "moved" / "state.db")
    talk.ask(ASK_CANCEL, CANCEL)
    assert ids(tmp_path / "moved" / "state.db") == {talk.conversation.id}


def test_the_default_place_is_ignored_by_git():
    import subprocess
    assert subprocess.run(["git", "check-ignore", "-q", "logs/checkpoints.db"]).returncode == 0


@pytest.mark.parametrize("words", [["show"], []])
def test_the_command_shows_what_is_there(talk, words, monkeypatch, capsys):
    from agent import keep
    talk.ask(ASK_CANCEL, CANCEL)
    monkeypatch.setattr("sys.argv", ["keep", *words, *([talk.conversation.id] if words else [])])
    keep.main()
    out = capsys.readouterr().out
    assert (ASK_CANCEL in out and "C-1001" in out) if words else talk.conversation.id in out


def test_the_settings_say_how_it_is_kept(made):
    old, new = made("agent-v5").settings(), made("agent-v6").settings()
    assert new["keep"] == {"checkpointer": version("langgraph-checkpoint-sqlite"), "durability": "sync", "approval_hours": 24} and "keep" not in old
    assert {k: v for k, v in new.items() if k not in ("version", "flow", "keep")} == {k: v for k, v in old.items() if k not in ("version", "flow")}
    assert {k: v for k, v in new["flow"].items() if k != "name"} == {k: v for k, v in old["flow"].items() if k != "name"}


def test_waiting_is_a_way_to_stop():
    from agent.loop import STOPS
    assert "waiting" in STOPS and len(STOPS) == 7
