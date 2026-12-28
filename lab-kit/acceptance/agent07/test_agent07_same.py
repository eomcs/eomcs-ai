"""약속 28 머리말: 멈추지 않은 턴은 agent-v5와 같다."""
import json

import pytest
from agent07_help import ASK_CANCEL, ASK_RETURN, CANCEL, OTHER, PADDING, RETURN, Talk, plain

FAULT = RETURN | {"product": "공기청정기", "reason": "불량·오배송", "day": None, "slot": None}


def cheaper(talk):
    def ask(pending):
        if len(talk.asked) == 1:
            talk.sql(f"UPDATE orders SET item_total = item_total - 1000 WHERE order_id = '{PADDING}'")
        return True
    return ask


TALKS = {
    "한 턴에 끝": [(ASK_RETURN, [RETURN], {"approve": True})],
    "이유를 묻고 잇기": [("니트 가디건 반품이요", [RETURN | {"reason": None, "day": None, "slot": None}], {}), ("마음이 바뀌었어요. 목요일 오전이요", [RETURN], {"approve": True}), ("고마워요", [OTHER, "네"], {})],
    "화면에서 아니요": [(ASK_CANCEL, [CANCEL], {"approve": False})],
    "묻는 사이에 바뀜": [(ASK_CANCEL, [CANCEL], {"approve": cheaper})],
    "상담원에게": [("공기청정기 불량이라 환불해 주세요", [FAULT], {"who": "C-8008"}), ("네, 넘겨 주세요. 공기청정기요", [FAULT], {"who": "C-8008"})],
    "함께 온 부탁": [("겨울 패딩 취소하고 쿠폰도 봐 주세요", [CANCEL | {"rest": "쿠폰"}, ("list_coupons", {}), "쿠폰이 있습니다."], {"approve": True})],
    "그 밖": [("니트 가디건 언제 샀죠?", [OTHER, ("list_orders", {"since": None, "until": None, "keyword": "니트"}), "11월 28일입니다."], {"approve": True})],
    "답하지 못한 턴": [("언제 샀죠?", [OTHER], {}), ("고마워요", [OTHER, "네"], {})],
}


def play(talk, name):
    answers, sent = [], []
    for text, steps, more in TALKS[name]:
        if more.get("approve") is cheaper:
            more = more | {"approve": cheaper(talk)}
        answers.append(talk.ask(text, *steps, **more))
        sent += [json.loads(r.content) for r in talk.api.requests]
    return plain({"요청": sent, "화면": talk.asked, "접수": talk.rows("refunds"), "수거": talk.rows("pickups"), "상담원": talk.rows("tickets"), "보낸 것": talk.courier.sent,
                  "답": [[a.text, a.status, a.stop, a.model, a.cost_usd, a.tool_calls, a.rounds, a.path] for a in answers], "대화": talk.conversation.messages})


@pytest.mark.parametrize("name", TALKS)
def test_a_turn_that_never_stops_is_the_same(made, tmp_path, name):
    old, new = (play(Talk(made(v), tmp_path / v), name) for v in ("agent-v5", "agent-v6"))
    for key in old:
        assert new[key] == old[key], key


def test_the_table_of_moves_is_untouched():
    from agent import flow, graph
    assert "화면" not in flow.STATES and set(graph.GRAPH.get_graph().nodes) == {*flow.STATES, "라우터", "__start__", "__end__"}
