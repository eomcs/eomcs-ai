"""에이전트 6장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import json
import sqlite3
from contextlib import closing
from datetime import date

TODAY = date(2026, 12, 9)
OLD, NEW = "agent-v4-mixed", "agent-v5"

READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
OTHER = dict(READING)
CLOCK = {"task_id", "seconds", "at", "first_text", "drafted", "version", "started"}
MADE = {"id", "tool_use_id", "refund_id", "pickup_id", "exchange_id", "ticket_id"}


def read(**given):
    """라우터 호출의 답. 적지 않은 칸은 null이다."""
    return READING | {"ask": "취소·반품 접수"} | given


def plain(record):
    """시계를 빼고, 그때그때 만든 번호를 나온 차례로 바꾼다."""
    made = {}

    def strip(value):
        if isinstance(value, dict):
            for k, v in value.items():
                if k in MADE and isinstance(v, str) and v not in made:
                    made[v] = f"#{len(made) + 1}"
            return {k: strip(v) for k, v in value.items() if k not in CLOCK}
        return [strip(v) for v in value] if isinstance(value, (list, tuple)) else value
    text = json.dumps(strip(record), ensure_ascii=False)
    for number, name in made.items():
        text = text.replace(number, name)
    return json.loads(text)


def moves(lines):
    return [tuple(m) for line in lines if line["type"] == "flow" for m in line["moves"]]


KNIT, PICK = {"product": "니트 가디건", "reason": "단순 변심"}, {"day": "목요일", "slot": "오전"}
AIR = {"product": "공기청정기", "reason": "불량·오배송"}
BIG = {"who": "C-8008"}


def cheaper(talk):
    """묻는 사이에 주문이 바뀐다. 첫 번째 물을 때만."""
    if len(talk.asked) == 1:
        talk.sql("UPDATE orders SET item_total = item_total - 1000 WHERE order_id = '20261203-1188'")
    return True


def cheaper_again(talk):
    talk.sql("UPDATE orders SET item_total = item_total - 1000 WHERE order_id = '20261203-1188'")
    return True


# 이름 → 턴의 목록. 턴은 (고객의 말, 모델이 차례로 할 일, 나머지)이다. 전이표의 모든 화살표와, 그래프를 떠나는 모든 자리를 지난다
TALKS = {
    "한 턴에 끝": [("니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전이요", [read(**KNIT, **PICK)], {})],
    "이유를 묻고 잇기": [("니트 가디건 반품하고 싶어요", [read(product="니트 가디건")], {}), ("마음이 바뀌었어요", [read(**KNIT)], {}), ("목요일 오전이요", [read(**KNIT, **PICK)], {})],
    "어느 주문인지": [("환불해 주세요", [read()], {}), ("머그컵이요", [read(product="머그컵")], {})],
    "같은 것을 두 번 묻게 됨": [("환불해 주세요", [read()], {}), ("그거요", [read(), "최근 주문을 찾아볼까요?"], {})],
    "출고 전 취소": [("겨울 패딩 취소해 주세요", [read(product="겨울 패딩")], {})],
    "남의 주문": [("20261204-0911 취소요", [read(order_id="20261204-0911")], {})],
    "배송 중": [("롱패딩 취소요", [read(product="롱패딩")], {"who": "C-2002"})],
    "기한이 지남": [("러닝화 반품이요, 마음이 바뀌었어요", [read(product="러닝화", reason="단순 변심")], {"who": "C-6006"})],
    "금액을 확정할 수 없음": [("조끼 반품이요, 마음이 바뀌었어요", [read(product="조끼", reason="단순 변심")], {"who": "C-2002"})],
    "상품이 여럿": [("옥스퍼드 셔츠 불량이라 반품해 주세요", [read(product="셔츠", reason="불량·오배송"), "셔츠만 반품하실까요?"], {"who": "C-3003"})],
    "없는 상품": [("우산 반품해 주세요", [read(product="우산"), "우산 주문은 보이지 않습니다."], {})],
    "확인 화면에서 아니요": [("니트 가디건 반품, 마음이 바뀌었어요", [read(**KNIT)], {"approve": False})],
    "묻는 사이에 바뀜": [("겨울 패딩 취소해 주세요", [read(product="겨울 패딩")], {"approve": cheaper})],
    "두 번 물어도 바뀜": [("겨울 패딩 취소해 주세요", [read(product="겨울 패딩"), "금액이 계속 바뀌어 접수하지 않았습니다."], {"approve": cheaper_again})],
    "상담원에게": [("공기청정기 불량이라 환불해 주세요", [read(**AIR)], BIG), ("네, 넘겨 주세요. 공기청정기요", [read(**AIR)], BIG)],
    "빈자리가 없는 때": [("니트 가디건 반품, 마음이 바뀌었어요. 목요일 오후요", [read(**KNIT, day="목요일", slot="오후")], {})],
    "두 번 접수": [("니트 가디건 반품, 마음이 바뀌었어요", [read(**KNIT)], {}), ("접수해 주세요. 목요일 오전이요", [read(**KNIT, **PICK)], {})],
    "함께 온 부탁": [("니트 가디건 단순 변심 반품해 주시고 쿠폰도 봐 주세요", [read(**KNIT, rest="쿠폰이 있는지"), ("list_coupons", {}), "5,000원 쿠폰이 있습니다."], {})],
    "그 밖": [("니트 가디건 언제 샀죠?", [OTHER, ("list_orders", {"since": None, "until": None, "keyword": "니트"}), "11월 28일입니다."], {}), ("고마워요", [OTHER, "네"], {})],
    "판매자": [("제 정산은 언제 들어와요?", [("get_settlement", {}), "12월 15일입니다."], {"who": "SL-01", "role": "판매자"})],
    "다음 턴이 기억함": [("니트 가디건 반품, 마음이 바뀌었어요", [read(**KNIT)], {}), ("고마워요", [OTHER, "네"], {})],
}


def play(talk, name):
    """대화 하나를 끝까지 하고, 밖에서 보이는 것을 모두 모은다."""
    answers = [talk.say(words, *steps, **more) for words, steps, more in TALKS[name]]
    return plain({"요청": talk.sent, "경로": talk.lines, "확인 화면": talk.asked, "바뀐 것": talk.changes(),
                  "답": [[a.text, a.status, a.stop, a.limit, a.model, a.cost_usd, a.cost_complete, a.tool_calls, a.rounds] for a in answers]})


class Talk:
    """한 도우미와 여러 턴을 이야기한다. 도우미마다 제 데이터베이스와 택배사가 있다. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, path, booking="") -> None:
        import config
        from agent import gates, scenario, state
        from agent.courier import Courier
        from conversation import Conversation
        self.target, self.path, self.state = target, path, state
        scenario.fresh_db(path)
        self.before = state.snapshot(path)
        self.courier = Courier(booking=booking) if booking else Courier()
        self.conversation, self.asked, self.sent, self.lines = Conversation(gates.system(config.RAG_FIND)), [], [], []

    def changes(self):
        return self.state.diff(self.before, self.state.snapshot(self.path))

    def sql(self, statement):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute(statement)

    def ready(self, steps, raw, approve):
        """(가짜 API, 확인 화면). steps는 모델이 차례로 할 일이고 raw는 그 앞에 그대로 넣을 응답이다."""
        import fakes

        def one(step):
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)

        def ask(pending):
            self.asked.append([pending.order_id, pending.how, pending.reason, pending.amount])
            return approve(self) if callable(approve) else approve
        api = fakes.FakeAPI(*raw, *map(one, steps or (() if raw else ("부르면 안 되는 호출",))))
        self.target.client = api.client()
        return api, ask

    def say(self, text, *steps, who="C-1001", role="고객", approve=True, raw=()):
        from targets import Request
        api, ask = self.ready(steps, raw, approve)
        answer = self.target.answer(Request(text, [], [], who, TODAY, "Asia/Seoul", self.path, conversation=self.conversation, approve=ask, courier=self.courier, role=role))
        self.sent += [json.loads(r.content) for r in api.requests]
        self.lines += answer.path
        return answer

    def watch(self, text, *steps, leave_after, who="C-1001"):
        """진행 표시를 leave_after번 보고 화면을 닫는다. 경로를 돌려준다."""
        from assistant import Progress
        from tools import Session
        api, ask = self.ready(steps, (), True)
        path, seen = [], 0
        items = self.target.turn(self.conversation, text, session=Session(who, TODAY, "Asia/Seoul", self.path), client=self.target.client, approve=ask, courier=self.courier, path=path)
        with closing(items):
            for item in items:
                seen += isinstance(item, Progress)
                if seen == leave_after:
                    break
        return path
