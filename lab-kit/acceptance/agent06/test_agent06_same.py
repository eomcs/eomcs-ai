"""약속 27-2: 그래프로 옮겨도 밖에서 보이는 것이 같다. 요청의 본문, 도구, 데이터, 경로, 글을 모두 견준다."""
import pytest
from agent06_help import AIR, KNIT, PICK, TALKS, moves, plain, play, read


@pytest.mark.parametrize("name", TALKS)
def test_the_same_talk_goes_the_same_way(pair, name):
    old, new = pair()
    want, got = play(old, name), play(new, name)
    for part in want:
        assert got[part] == want[part], part


def test_the_talks_walk_every_arrow(made, tmp_path):
    """위의 대화가 지나지 않는 화살표가 있으면, 그 화살표는 같은지 모르는 것이다."""
    from agent.flow import MOVES
    from agent06_help import NEW, Talk
    walked = set()
    for n, name in enumerate(TALKS):
        talk = Talk(made(NEW), tmp_path / f"{n}.db")
        play(talk, name)
        walked |= set(moves(talk.lines))
    assert walked == {(a, b) for a, b, *_ in MOVES}


@pytest.mark.parametrize("booking", ["요청 유실", "답만 유실", "접수됨이라 하고 없음", "늦게 반영"])
def test_the_courier_fails_the_same_way(pair, booking):
    seen = []
    for talk in pair(booking):
        a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK), "수거가 예약되었는지는 확인하지 못했습니다.")
        seen.append(plain([talk.sent, talk.lines, talk.changes(), a.text, a.tool_calls]))
    assert seen[0] == seen[1]


def test_the_limit_is_read_from_the_same_place(pair, monkeypatch):
    """상담원이 접수할 금액의 기준은 문에 하나만 있다. 그래프에 숫자를 옮겨 적으면 여기서 갈라진다."""
    import config
    monkeypatch.setattr(config, "DESK_REFUND_LIMIT", 40_000)
    for talk in pair():
        a = talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT))
        assert "상담원" in a.text and talk.changes() == [] and talk.asked == []


def test_a_busy_server_is_not_asked_more_often(pair):
    """재시도는 SDK에만 있다. 노드가 한 번 더 하면 요청이 곱으로 는다."""
    import fakes
    counts = []
    for talk in pair():
        a = talk.say("니트 가디건 반품해 주세요", "이유를 말씀해 주시겠어요?", raw=[fakes.OVERLOADED] * 3)
        counts.append((len(talk.sent), a.text, a.status, a.cost_complete))
    assert counts[0] == counts[1] == (4, "이유를 말씀해 주시겠어요?", "ok", False)


def test_a_misread_turn_goes_to_the_agent(pair):
    import fakes
    seen = []
    for talk in pair():
        talk.say("공기청정기 환불해 주세요", "이유를 말씀해 주시겠어요?", raw=[fakes.ok("모르겠습니다")], who="C-8008")
        a = talk.say("고장이요", read(**AIR), who="C-8008")
        seen.append(plain([talk.sent, talk.lines, a.text]))
    assert seen[0] == seen[1]


def test_every_scenario_goes_the_same_way(made):
    """개발용 시나리오를 정해 둔 응답으로 끝까지. 교재의 agent06.same이 줄마다 견준다."""
    from agent import plays, scenario
    from agent.task_run import run_tasks
    from agent06 import same
    from agent06_help import NEW, OLD
    picked = [s for s in scenario.load("tasks-v1") if not s.holdout]
    runs = [run_tasks(made(name), picked, repeats=1, client_for=plays.player(name)) for name in (OLD, NEW)]
    assert same.exact(*runs) == []
