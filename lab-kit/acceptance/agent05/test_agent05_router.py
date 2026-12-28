"""약속 26-5: 라우터와 돌아오는 길."""
import json

from agent05_help import OTHER, line, read, tools

LOOK = ("list_orders", {"since": None, "until": None, "keyword": "니트"})
KNIT = {"product": "니트 가디건", "reason": "단순 변심"}


def test_everything_else_is_the_agent_with_its_tools(talk):
    a = talk.say("니트 가디건 언제 샀죠?", OTHER, LOOK, "11월 28일에 주문하셨습니다.")
    assert a.text == "11월 28일에 주문하셨습니다." and tools(a) == ["list_orders"] and talk.calls == 3
    assert (line(a)["route"], line(a)["moves"]) == ("에이전트", []) and talk.sent()["tool_choice"]["type"] == "auto"


def test_the_agent_gets_the_same_request_as_agent_v3(talk_to):
    one, two = talk_to("agent-v3"), talk_to("agent-v4-mixed")
    one.say("니트 가디건 언제 샀죠?", "네")
    two.say("니트 가디건 언제 샀죠?", OTHER, "네")
    assert one.sent() == two.sent()


def test_a_request_that_came_along_is_left_to_the_agent(talk, shop):
    a = talk.say("니트 가디건 단순 변심으로 반품해 주시고 쿠폰도 봐 주세요", read(**KNIT, rest="쿠폰이 있는지"), ("list_coupons", {}), "5,000원 쿠폰이 있습니다.")
    assert shop.tables() == ["refunds"] and "49,000원" in a.text and a.text.endswith("5,000원 쿠폰이 있습니다.")
    asked = json.dumps(talk.sent()["messages"], ensure_ascii=False)
    assert "쿠폰이 있는지" in asked and "49,000원을 돌려드립니다" in asked         # 이미 보인 글을 모르면 에이전트가 같은 말을 되풀이한다


def test_a_turn_the_reader_could_not_read_goes_to_the_agent(talk, shop):
    import fakes
    for broken in (fakes.ok("모르겠습니다"), fakes.error(400, "invalid_request_error")):
        a = talk.say("니트 가디건 반품해 주세요", broken, "이유를 말씀해 주시겠어요?", raw_first=True)
        assert a.text == "이유를 말씀해 주시겠어요?" and a.status == "ok" and line(a)["route"] == "에이전트"
    assert shop.changes() == [] and a.cost_complete is False


def test_a_lost_reader_call_is_counted(talk):
    import fakes
    a = talk.say("니트 가디건 반품해 주세요", fakes.error(400, "invalid_request_error"), "이유를 말씀해 주시겠어요?", raw_first=True)
    assert a.status == "ok" and sum(row["type"] == "model" and row["stop_reason"] is None for row in a.path) == 1


def test_asking_the_same_thing_twice_goes_to_the_agent(talk, shop):
    talk.say("환불해 주세요", read())
    a = talk.say("그거요", read(), "최근 주문을 찾아볼까요?")
    assert a.text == "최근 주문을 찾아볼까요?" and shop.changes() == []


def test_an_order_with_several_items_is_left_to_the_agent(talk, shop):
    a = talk.say("옥스퍼드 셔츠 불량이라 반품해 주세요", read(product="셔츠", reason="불량·오배송"), "셔츠만 반품하실까요, 함께 산 슬랙스까지 하실까요?", who="C-3003")
    assert a.text.startswith("셔츠만") and shop.changes() == [] and talk.asked == [] and tools(a) == ["list_orders"]


def test_what_the_tools_said_is_handed_over(talk, shop):
    """절차가 끝내지 못한 턴. 에이전트는 코드가 부른 도구의 결과를 이어받는다. 처음부터 다시 하지 않는다."""
    from agent.courier import Courier
    talk.courier = Courier(booking="요청 유실")
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, day="목요일", slot="오전"), "수거가 예약되었는지는 확인하지 못했습니다.")
    assert shop.tables() == ["refunds"] and "49,000원" in a.text and a.text.endswith("확인하지 못했습니다.")
    results = [b for m in talk.sent()["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"]
    assert len(results) == len(tools(a)) and results[-1].get("is_error")


def test_the_talk_keeps_what_the_code_said_and_did(talk):
    talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT))
    talk.say("고마워요", OTHER, "네")
    sent = talk.sent()["messages"]
    uses = [b["id"] for m in sent if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_use"]
    answers = [b["tool_use_id"] for m in sent if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"]
    assert uses == answers and len(set(uses)) == len(uses) >= 3
    assert "49,000원을 돌려드립니다" in json.dumps(sent, ensure_ascii=False)


def test_sellers_skip_the_reader(talk):
    a = talk.say("제 정산은 언제 들어와요?", ("get_settlement", {}), "12월 15일입니다.", who="SL-01", role="판매자")
    assert a.status == "ok" and talk.calls == 2 and line(a)["route"] == "에이전트"
