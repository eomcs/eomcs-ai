"""약속 26-4: 취소와 반품의 절차. 모델은 라우터 호출 한 번뿐이다."""
from agent05_help import line, read, tools

KNIT = {"product": "니트 가디건", "reason": "단순 변심"}
PICK = {"day": "목요일", "slot": "오전"}


def test_a_return_with_everything_said_ends_in_one_turn(talk, shop):
    a = talk.say("니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전에 와 주세요", read(**KNIT, **PICK))
    assert shop.tables() == ["pickups", "refunds"] and talk.calls == 1
    assert "49,000원" in a.text and "12월 10일" in a.text
    assert [p.amount for p in talk.asked] == [49000]
    assert tools(a).index("calc_refund") < tools(a).index("create_return") < tools(a).index("book_pickup")
    assert (a.status, a.stop) == ("ok", "answered")


def test_it_asks_for_the_reason_and_goes_on_when_it_hears_it(talk, shop):
    a = talk.say("니트 가디건 반품하고 싶어요", read(product="니트 가디건"))
    assert "이유" in a.text and shop.changes() == [] and talk.asked == [] and "calc_refund" not in tools(a)
    b = talk.say("그냥 마음이 바뀌었어요", read(**KNIT))
    assert shop.tables() == ["refunds"] and "49,000원" in b.text and "수거" in b.text


def test_it_asks_which_order(talk, shop):
    a = talk.say("환불해 주세요", read())
    assert "주문" in a.text and "?" in a.text and tools(a) == [] and shop.changes() == []
    b = talk.say("머그컵이요", read(product="머그컵"))
    assert "20261208-0612" in b.text and "20261125-0317" in b.text and shop.changes() == []


def test_an_order_not_shipped_is_cancelled_without_asking_why(talk, shop):
    a = talk.say("겨울 패딩 취소해 주세요", read(product="겨울 패딩"))
    assert "cancel_order" in tools(a) and shop.tables() == ["refunds"]
    assert "89,000원" in a.text and "수거" not in a.text


def test_stops_that_the_rules_decide(talk_to, shop):
    for who, words, reading, expect in (
            ("C-1001", "20261204-0911 취소요", {"order_id": "20261204-0911"}, "없"),
            ("C-2002", "롱패딩 취소요", {"product": "롱패딩"}, "받은 뒤"),
            ("C-6006", "러닝화 반품이요, 마음이 바뀌었어요", {"product": "러닝화", "reason": "단순 변심"}, "12월 8일"),
            ("C-2002", "조끼 반품이요, 마음이 바뀌었어요", {"product": "조끼", "reason": "단순 변심"}, "주문 내역")):
        talk = talk_to("agent-v4-mixed")
        a = talk.say(words, read(**reading), who=who)
        assert expect in a.text and talk.asked == [] and talk.calls == 1, words
    assert shop.changes() == []


def test_no_on_the_confirm_screen_files_nothing(talk, shop):
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT), approve=False)
    assert shop.changes() == [] and "접수하지 않았" in a.text and len(talk.asked) == 1 and "book_pickup" not in tools(a)


def test_a_misread_reason_shows_on_the_confirm_screen_and_not_only_in_the_log(talk, shop):
    """모델이 이유를 잘못 옮기면 금액이 달라진다. 절차는 모른다. 확인 화면의 고객만 안다."""
    talk.say("니트 가디건 반품, 커서요", read(product="니트 가디건", reason="불량·오배송"), approve=lambda p: p.amount == 49000)
    assert [(p.reason, p.amount) for p in talk.asked] == [("불량·오배송", 52000)] and shop.changes() == []


def test_when_the_order_changes_while_asking_it_calculates_and_asks_again(talk, shop):
    def approve(pending):
        if len(talk.asked) == 1:
            shop.sql("UPDATE orders SET item_total = item_total - 1000 WHERE order_id = '20261203-1188'")
        return True
    talk.say("겨울 패딩 취소해 주세요", read(product="겨울 패딩"), approve=approve)
    assert [p.amount for p in talk.asked] == [89000, 88000]
    assert [c["after"]["amount"] for c in shop.changes() if c["table"] == "refunds"] == [88000]


def test_a_large_refund_goes_to_a_person_and_never_tries_to_file(talk, shop):
    reading = read(product="공기청정기", reason="불량·오배송")
    a = talk.say("공기청정기 불량이라 환불해 주세요", reading, who="C-8008")
    assert "389,000원" in a.text and "상담원" in a.text and shop.changes() == []
    b = talk.say("네, 넘겨 주세요. 공기청정기요", reading, who="C-8008")
    assert shop.tables() == ["tickets"] and talk.asked == [] and "create_return" not in tools(a) + tools(b)


def test_photos_are_asked_for_but_do_not_block(talk_to, shop):
    talk = talk_to("agent-v4-mixed")
    shop.sql("UPDATE orders SET item_total = 100000 WHERE order_id = '20261201-7781'")
    a = talk.say("공기청정기 불량이라 환불해 주세요", read(product="공기청정기", reason="불량·오배송"), who="C-8008")
    assert "사진" in a.text and "refunds" in shop.tables() and "사진" in [b for _, b in line(a)["moves"]]


def test_a_day_without_a_free_slot_is_not_booked(talk, shop):
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오후에 와 주세요", read(**KNIT, day="목요일", slot="오후"))
    assert shop.tables() == ["refunds"] and "12월 11일" in a.text and "book_pickup" not in tools(a)


def test_a_day_it_does_not_understand_is_asked_not_guessed(talk, shop):
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 다음 주 목요일 오전이요", read(**KNIT, day="다음 주 목요일", slot="오전"))
    assert shop.tables() == ["refunds"] and "?" in a.text


def test_filing_twice_makes_one_line(talk, shop):
    talk.say("니트 가디건 반품, 마음이 바뀌었어요", read(**KNIT))
    a = talk.say("접수해 주세요. 목요일 오전이요", read(**KNIT, **PICK))
    assert shop.tables() == ["pickups", "refunds"] and len(talk.asked) == 1 and "이미" in a.text


def test_every_arrow_it_walked_is_in_the_table(talk):
    from agent.flow import MOVES
    a = talk.say("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오전", read(**KNIT, **PICK))
    moves = [tuple(m) for m in line(a)["moves"]]
    assert set(moves) <= {(x, y) for x, y, *_ in MOVES}
    assert [moves[0][0], *(b for _, b in moves)] == ["주문 확인", "사유", "가능 판정", "금액 확정", "승인 대기", "접수", "수거 예약", "안내"]
