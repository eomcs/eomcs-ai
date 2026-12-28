"""에이전트 7장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta

START = datetime(2026, 12, 9, 12)
ASK_RETURN, ASK_CANCEL = "니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전에 가져가 주세요", "겨울 패딩 취소해 주세요"      # 고객이 하지 않은 말은 옮겨 적은 것에서 버려진다
KNIT, PADDING = "20261128-3305", "20261203-1188"
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
RETURN = READING | {"ask": "취소·반품 접수", "product": "니트 가디건", "reason": "단순 변심", "day": "목요일", "slot": "오전"}
CANCEL = READING | {"ask": "취소·반품 접수", "product": "겨울 패딩"}
OTHER = dict(READING)
CLOCK = {"task_id", "seconds", "at", "first_text", "drafted", "version", "started"}
MADE = {"id", "tool_use_id", "refund_id", "pickup_id", "exchange_id", "ticket_id"}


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


class Talk:
    """한 도우미와 한 대화. 데이터베이스, 택배사, 대화를 따로 가진다. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, folder, conversation=None) -> None:
        import config
        from agent import gates, scenario
        from agent.courier import Courier
        from conversation import Conversation
        self.target, self.folder, self.path = target, folder, folder / "shop.db"
        folder.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            scenario.fresh_db(self.path)
        self.courier = Courier(ledger=folder / "courier.json")
        self.system = gates.system(config.RAG_FIND)
        self.conversation = conversation or Conversation(self.system)
        self.now, self.asked, self.api = START, [], None

    def sql(self, statement):
        with closing(sqlite3.connect(self.path)) as con, con:
            con.execute(statement)

    def rows(self, table):
        with closing(sqlite3.connect(self.path)) as con:
            con.row_factory = sqlite3.Row
            there = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone()
            return [dict(r) for r in con.execute(f"SELECT * FROM {table}")] if there else []

    def ask(self, text, *steps, approve=None, who="C-1001", **more):
        """steps는 모델이 차례로 할 일이다. approve는 화면의 답(True, False, None은 아직)이나 함수다."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)

        def answer(pending):
            self.asked.append(pending.amount)
            return approve(pending) if callable(approve) else approve
        self.api = fakes.FakeAPI(*map(one, steps or ("부르면 안 되는 호출",)))
        self.target.client = self.api.client()
        return self.target.answer(Request(text, [], [], who, self.now.date(), "Asia/Seoul", self.path, conversation=self.conversation, approve=answer,
                                          courier=self.courier, now=self.now, **more))

    def resume(self, how, *steps, screen=None, hours=0, **more):
        """hours시간 뒤에 이어 간다. 승인과 거절에는 화면의 번호를 함께 보낸다."""
        self.now += timedelta(hours=hours)
        return self.ask("", *steps, resume=how, screen=screen and screen["id"], **more)

    def reopen(self):
        """프로세스가 새로 뜬 것처럼 대화를 파일에서 다시 연다."""
        from conversation import Conversation
        self.conversation = Conversation.load(self.conversation.save(self.folder / "chats"), self.system)
        self.courier = type(self.courier)(ledger=self.folder / "courier.json")
