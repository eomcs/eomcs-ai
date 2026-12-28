"""약속 27-3: 그래프의 길은 전이표에서 나온다."""
import pytest
from agent06_help import KNIT, PICK, moves, read

ROUTER = "라우터"


def edges(graph):
    return {(e.source, e.target) for e in graph.get_graph().edges}


def test_the_arrows_between_states_are_the_table():
    from agent.flow import MOVES, STATES
    from agent.graph import GRAPH
    assert {(a, b) for a, b in edges(GRAPH) if a in STATES and b in STATES} == {(a, b) for a, b, *_ in MOVES}


def test_there_is_nothing_else_but_the_router_and_the_two_ends():
    from agent.flow import STATES
    from agent.graph import GRAPH
    assert set(GRAPH.get_graph().nodes) == {*STATES, ROUTER, "__start__", "__end__"}
    found = edges(GRAPH)
    assert {b for a, b in found if a == "__start__"} == {ROUTER} and {b for a, b in found if a == ROUTER} == {"주문 확인", "__end__"}
    assert not [a for a, b in found if b == ROUTER and a != "__start__"]


def test_filing_is_reached_only_from_the_confirm_screen():
    from agent.graph import GRAPH
    assert {a for a, b in edges(GRAPH) if b == "접수"} == {"승인 대기"}


def test_only_the_places_in_the_contract_leave_the_graph():
    """사진, 금액 확정, 접수에서는 나가지 않는다. 접수하고 수거를 묻지 않은 채 끝나는 길이 생긴다."""
    from agent.graph import GRAPH
    assert {a for a, b in edges(GRAPH) if b == "__end__"} == {ROUTER, "주문 확인", "사유", "가능 판정", "승인 대기", "수거 예약", "상담원 이관", "안내"}


@pytest.mark.parametrize("gone", [("금액 확정", "승인 대기"), ("승인 대기", "접수")])
def test_a_row_taken_from_the_table_stops_the_graph(new, monkeypatch, gone):
    """줄을 빼면 그림에서도 사라지고, 가려고 하면 멈춘다. 조용히 끝내지 않는다."""
    from agent import graph
    from agent.flow import MOVES, NoWay
    less = graph.build([m for m in MOVES if tuple(m[:2]) != gone])
    assert gone in edges(graph.GRAPH) and gone not in edges(less) and edges(less) < edges(graph.GRAPH)
    monkeypatch.setattr(graph, "GRAPH", less)
    with pytest.raises(NoWay):
        new.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK))


def test_the_longest_way_fits_in_the_limit_and_a_short_limit_is_heard(new, monkeypatch):
    import config
    from langgraph.errors import GraphRecursionError
    assert 14 <= config.GRAPH_MAX_STEPS <= 50
    new.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK))
    assert moves(new.lines)[-1] == ("수거 예약", "안내")
    monkeypatch.setattr(config, "GRAPH_MAX_STEPS", 3)
    with pytest.raises(GraphRecursionError):
        new.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK))
