"""약속 27-5: 무엇을 어느 판으로 옮겼는지 기록에 남는다. 앞의 도우미는 그대로다."""
from importlib.metadata import version

from agent06_help import NEW, OLD


def test_the_settings_say_what_was_moved_and_with_what(made):
    old, new = made(OLD).settings(), made(NEW).settings()
    import config
    assert (new["flow"]["name"], new["flow"]["from"]) == (NEW, OLD)
    assert new["flow"]["langgraph"] == version("langgraph") and new["flow"]["max_steps"] == config.GRAPH_MAX_STEPS


def test_nothing_else_in_the_settings_moved(made):
    old, new = made(OLD).settings(), made(NEW).settings()
    free = {"name", "from", "langgraph", "max_steps"}
    assert {k: v for k, v in new.items() if k not in ("flow", "version")} == {k: v for k, v in old.items() if k not in ("flow", "version")}
    assert {k: v for k, v in new["flow"].items() if k not in free} == {k: v for k, v in old["flow"].items() if k not in free}


def test_the_older_assistants_do_not_mention_the_graph(made):
    assert "from" not in made(OLD).settings()["flow"] and "flow" not in made("agent-v3").settings()
