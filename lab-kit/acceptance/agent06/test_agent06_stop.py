"""약속 27-4: 화면을 닫으면 그 뒤의 일은 하지 않는다. 고객의 말은 바깥으로 나가지 않는다."""
import json
import threading
import time

import pytest
from agent06_help import KNIT, PICK, plain, read

FULL = ("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK))
ORDER = ["list_orders", "calc_refund", "create_return", "list_pickup_slots", "book_pickup"]


@pytest.mark.parametrize("leave_after", [1, 2, 3, 4, 5])
def test_closing_the_screen_stops_before_the_next_tool(pair, leave_after):
    """n번째 진행 표시를 보고 닫으면 n번째 도구는 부르지 않았다. 셋째가 접수다."""
    seen = []
    for talk in pair():
        path = talk.watch(*FULL, leave_after=leave_after)
        time.sleep(0.2)                         # 뒤에서 몰래 이어 가는 일이 있으면 드러날 만큼
        assert [row["name"] for row in path if row["type"] == "tool"] == ORDER[:leave_after - 1]
        assert sorted(c["table"] for c in talk.changes()) == ["refunds"][:leave_after > 3]
        assert path[-1]["type"] == "stop" and path[-1]["reason"] == "interrupted"
        seen.append(plain(path))
    assert seen[0] == seen[1]


def test_nothing_is_left_running_after_the_screen_is_closed(new):
    before = threading.active_count()
    new.watch(*FULL, leave_after=2)
    assert threading.active_count() == before


def test_the_talk_can_go_on_after_a_closed_screen(pair):
    for talk in pair():
        talk.watch(*FULL, leave_after=2)
        a = talk.say(*FULL)
        assert sorted(c["table"] for c in talk.changes()) == ["pickups", "refunds"] and "49,000원" in a.text


def test_nothing_goes_to_a_tracing_service(new, monkeypatch):
    """LANGSMITH_TRACING이 켜진 컴퓨터에서도 고객의 말과 주문이 다른 곳으로 가지 않는다."""
    import langsmith.utils
    from agent06.listen import api, said
    from langchain_core.tracers.langchain import wait_for_all_tracers
    with api([said("네")]) as (url, got):
        for name, value in {"LANGSMITH_TRACING": "true", "LANGSMITH_ENDPOINT": url, "LANGSMITH_API_KEY": "none"}.items():
            monkeypatch.setenv(name, value)
        langsmith.utils.get_env_var.cache_clear()
        try:
            new.say(*FULL)
            wait_for_all_tracers()
            assert got == [], json.dumps(got, ensure_ascii=False)[:200]
        finally:
            monkeypatch.undo()
            langsmith.utils.get_env_var.cache_clear()
