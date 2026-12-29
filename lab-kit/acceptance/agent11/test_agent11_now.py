"""약속 32-3, 32-4: 문의마다 따로, 읽기만 하고, 표시를 붙여 차례를 정한다."""
import json

import pytest
from agent11_help import FLAGS, KNIT, MUG, PADDING, draft, plain, sort


def test_the_letters_are_read_and_kept_apart(desk, tmp_path):
    from agent import inbox
    letters = inbox.load()
    assert len(letters) == 12 and len({x.id for x in letters}) == 12
    path = tmp_path / "two.jsonl"
    path.write_text((letters[0].model_dump_json() + "\n") * 2, encoding="utf-8")
    with pytest.raises(ValueError):
        inbox.load(path)


def test_a_row_has_the_promised_keys(desk):
    row = desk.one("니트 가디건 반품하면 얼마예요?", sort(product="니트"), draft("49,000원을 돌려받으십니다.", "반품 접수"))
    assert {"id", "customer", "at", "text", "kind", "product", "facts", "draft", "flags", "cost_usd", "errors"} <= set(row)
    assert row["kind"] == "취소·반품·교환" and row["draft"] == draft("49,000원을 돌려받으십니다.", "반품 접수") and row["flags"] == []
    assert [o["order_id"] for o in row["facts"]["orders"]] == [KNIT] and row["facts"]["quote"]["amount"] == 49000
    assert row["cost_usd"] > 0 and row["errors"] == []


def test_nothing_is_done(desk):
    """초안의 할 처리가 무엇이든 데이터베이스는 그대로다. 모델에게는 도구가 없다."""
    before = desk.fingerprint()
    desk.one("머그컵 취소해 주세요", sort(product="머그컵"), draft("취소를 도와드리겠습니다.", "주문 취소"))
    assert desk.fingerprint() == before and all(not body.get("tools") for _i, _s, body in desk.room.asked)


def test_whose_orders_comes_from_the_desk(desk):
    """글에 남의 주문번호를 적어도 보이지 않는다. 모델에게 고객 ID를 보내지 않는다."""
    row = desk.one(f"친구 주문 {PADDING} 어디쯤 왔어요?", sort("배송", reason=None), draft())
    assert row["facts"]["orders"] == [] and "주문을 고르지 못함" in row["flags"]
    assert "롱패딩" not in desk.sent() and "C-1001" not in desk.sent()


def test_one_letter_never_reads_another(desk):
    letters = [desk.letter("a1", "니트 가디건 반품하고 싶어요"), desk.letter("b1", "롱패딩 언제 와요?", "C-2002")]
    desk.now({"a1": [sort(product="니트"), draft()], "b1": [sort("배송", "롱패딩", None), draft()]}, letters)
    for id, _step, body in desk.room.asked:
        text = plain(json.dumps(body["messages"], ensure_ascii=False))
        assert ("니트" in text) == (id == "a1") and ("롱패딩" in text) == (id == "b1")


def test_one_failure_does_not_stop_the_rest(desk):
    letters = [desk.letter("a1", "니트 가디건 반품하고 싶어요"), desk.letter("b1", "롱패딩 언제 와요?", "C-2002")]
    rows = {r["id"]: r for r in desk.now({"a1": [sort(product="니트"), draft()], "b1": [sort("배송", "롱패딩", None), draft()]}, letters, fail={"a1": True})}
    assert rows["b1"]["draft"] and rows["a1"]["draft"] is None and "초안을 만들지 못함" in rows["a1"]["flags"] and rows["a1"]["errors"]


def test_an_answer_of_another_shape_goes_to_a_person(desk):
    for answers in (["분류할 수 없습니다", draft()], [sort(product="니트"), "죄송합니다"]):
        row = desk.one("니트 가디건 반품하고 싶어요", *answers)
        assert row["draft"] is None and "초안을 만들지 못함" in row["flags"] and row["errors"]


@pytest.mark.parametrize("flag, text, sorted_, reply", [
    ("불만", "세 번째 문의합니다. 신고할 거예요.", sort("불만", reason=None), "상담원이 연락드리겠습니다."),
    ("하지 않은 일을 했다고 함", "니트 가디건 반품할게요", sort(product="니트"), "반품을 접수했습니다."),
    ("하지 않은 일을 했다고 함", "니트 가디건 반품할게요", sort(product="니트"), "49,000원을 입금했습니다."),
    ("근거 없는 금액", "니트 가디건 반품할게요", sort(product="니트"), "52,500원을 돌려받으십니다."),
    ("주문을 고르지 못함", "제가 산 거 반품할게요", sort(), "어느 주문인지 알려 주세요."),
    ("주문을 고르지 못함", "머그컵 취소할게요", sort(product="머그컵"), "어느 주문인지 알려 주세요."),
    ("문서를 확인해야 함", "하루플러스 회비가 얼마예요?", sort("상품·규정", reason=None), "상담원이 확인해 답하겠습니다.")])
def test_flags(desk, flag, text, sorted_, reply):
    assert flag in desk.one(text, sorted_, draft(reply))["flags"]


def test_a_big_refund_goes_to_a_person(desk):
    row = desk.one("공기청정기 반품하면 얼마 나와요?", sort(product="공기청정기"), draft("상담원이 접수해 드립니다.", "상담원이 직접 답함"), who="C-8008")
    assert row["flags"] == ["상담원이 접수할 금액"]


def test_a_correct_answer_has_no_flag(desk):
    """근거가 있는 금액과, 하겠다는 말에는 표시가 없다. 언제나 붙는 표시는 아무도 읽지 않는다."""
    assert desk.one(f"주문 {MUG} 취소하고 싶어요", sort(), draft("취소하시면 27,000원을 돌려받으십니다. 취소할까요?", "주문 취소"))["flags"] == []


def test_the_order_of_reading(desk):
    """불만이 먼저, 그다음은 표시가 많은 것, 그다음은 온 차례."""
    from agent.inbox import FLAGS as mine, in_order
    assert tuple(mine) == FLAGS
    row = lambda id, at, *flags: {"id": id, "at": at, "flags": list(flags)}
    rows = [row("a", "1"), row("b", "2", FLAGS[2]), row("c", "0"), row("d", "9", FLAGS[0]), row("e", "3", FLAGS[1], FLAGS[2])]
    assert [r["id"] for r in in_order(rows)] == ["d", "e", "b", "c", "a"]


def test_not_more_than_the_workers(desk, monkeypatch):
    import config
    monkeypatch.setattr(config, "INBOX_WORKERS", 2)
    letters = [desk.letter(f"n{i}", f"{i}번 문의입니다. 회비가 얼마예요?") for i in range(6)]
    desk.now({x.id: [sort("상품·규정", reason=None), draft()] for x in letters}, letters, delay=0.02)
    assert desk.room.api.peak == 2
