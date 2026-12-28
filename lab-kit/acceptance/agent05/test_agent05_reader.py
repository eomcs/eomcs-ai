"""약속 26-3: 읽기. 모델은 옮기기만 하고, 고객의 말에 없는 값은 코드가 지운다."""
import json

from agent05_help import READING, read


def reading(talk, *replies):
    import fakes
    from agent.reader import read as call
    api = fakes.FakeAPI(*replies)
    got, result = call(talk, client=api.client(), purpose="test")
    return got, result, json.loads(api.requests[0].content)


def said(**given):
    import fakes
    return fakes.ok(json.dumps(read(**given), ensure_ascii=False))


def test_it_is_one_call_without_tools_and_the_form_has_no_judgement():
    got, _, body = reading([("고객", "장갑 반품할게요")], said(product="장갑"))
    assert (got.ask, got.product, got.reason) == ("취소·반품 접수", "장갑", None)
    assert not body.get("tools")
    assert set(body["output_config"]["format"]["schema"]["properties"]) == set(READING)


def test_values_the_customer_did_not_say_are_erased():
    talk = [("고객", "장갑 반품할게요"), ("도우미", "주문번호 20261128-3305의 가디건 말씀이신가요? 금요일은 어떠세요?"), ("고객", "아니요")]
    got, *_ = reading(talk, said(product="가디건", order_id="20261128-3305", day="금요일"))
    assert (got.product, got.order_id, got.day) == (None, None, None)


def test_spaces_do_not_make_it_a_different_word():
    got, *_ = reading([("고객", "니트가디건 반품할게요")], said(product="니트 가디건"))
    assert got.product == "니트 가디건"


def test_the_whole_talk_is_sent():
    *_, body = reading([("고객", "장갑이요"), ("도우미", "이유가 무엇인가요?"), ("고객", "작아서요")], said(product="장갑", reason="단순 변심"))
    text = json.dumps(body["messages"], ensure_ascii=False)
    assert "장갑이요" in text and "이유가 무엇인가요?" in text and "작아서요" in text


def test_a_cut_or_strange_reply_is_not_a_reading():
    import fakes
    for reply in (fakes.ok('{"ask": "취소', "max_tokens"), fakes.ok("알겠습니다"), fakes.ok(json.dumps(read() | {"amount": 52000}, ensure_ascii=False)), fakes.ok("", "refusal")):
        got, result, _ = reading([("고객", "장갑 반품")], reply)
        assert got is None and result.cost_usd is not None
