"""약속 26-2: 전이표와 상태."""
import re

import pytest

STATES = ["주문 확인", "사유", "가능 판정", "사진", "금액 확정", "승인 대기", "접수", "수거 예약", "상담원 이관", "안내"]


def test_the_table_has_the_ten_states_and_says_who_decides():
    from agent.flow import MOVES, STATES as mine
    assert sorted(mine) == sorted(STATES)
    assert {s for a, b, *_ in MOVES for s in (a, b)} == set(STATES)
    assert all(why.strip() and who in ("고객", "모델", "코드") for _, _, why, who in MOVES)
    assert len({(a, b) for a, b, *_ in MOVES}) == len(MOVES)


def test_filing_is_reached_only_from_the_confirm_screen_and_only_the_customer_opens_it():
    from agent.flow import MOVES
    assert [(a, who) for a, b, _, who in MOVES if b == "접수"] == [("승인 대기", "고객")]
    assert [a for a, b, *_ in MOVES if b == "승인 대기"] == ["금액 확정"]


def test_the_model_never_decides_money():
    from agent.flow import MOVES
    assert not [m for m in MOVES if m[3] == "모델" and m[0] in ("가능 판정", "사진", "금액 확정", "승인 대기", "접수")]


def test_every_state_can_be_reached_and_can_reach_the_end():
    from agent.flow import MOVES
    def spread(start, pairs):
        seen, wait = {start}, [start]
        while wait:
            here = wait.pop()
            for a, b in pairs:
                if a == here and b not in seen:
                    seen.add(b)
                    wait.append(b)
        return seen
    pairs = [(a, b) for a, b, *_ in MOVES]
    assert spread("주문 확인", pairs) == set(STATES) == spread("안내", [(b, a) for a, b in pairs])


def test_each_row_of_the_table_can_be_walked():
    from agent.flow import MOVES, Path
    for a, b, *_ in MOVES:
        path = Path()
        path.at = a
        path.go(b)
        assert path.at == b and [list(m) for m in path.moves] == [[a, b]]


def test_an_arrow_that_is_not_in_the_table_stops():
    from agent.flow import MOVES, NoWay, Path
    ways = {(a, b) for a, b, *_ in MOVES}
    for a in STATES:
        for b in [*STATES, "환불 완료"]:
            if (a, b) not in ways:
                path = Path()
                path.at = a
                with pytest.raises(NoWay):
                    path.go(b)
                assert path.at == a and path.moves == []


def test_the_drawing_comes_from_the_table():
    from agent.flow import MOVES, draw
    whole, less = draw(), draw(MOVES[1:])
    arrow = re.compile(r"^\s*\S+ --> \S+: ", re.M)
    assert whole.startswith("stateDiagram-v2") and len(arrow.findall(whole)) == len(MOVES)
    assert len(arrow.findall(less)) == len(MOVES) - 1
    assert all(name in whole for name in STATES) and all(why in whole for _, _, why, _ in MOVES)
