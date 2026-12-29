"""에이전트 8장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime

TODAY = date(2026, 12, 9)
KNIT, PADDING, OTHERS = "20261128-3305", "20261203-1188", "20261201-0042"
SLOT, CONTACT, OPEN = "수거 시간대", "연락 방법", "끝나지 않은 일"
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
OTHER = dict(READING)
RETURN = READING | {"ask": "취소·반품 접수"}
KNIT_BACK = RETURN | {"product": "니트 가디건", "reason": "단순 변심"}
CLOCK = {"task_id", "seconds", "at", "first_text", "drafted", "version", "started"}
MADE = {"id", "tool_use_id", "refund_id", "pickup_id", "exchange_id", "ticket_id"}


def session(who="C-1001", role="고객", today=TODAY, db_path=None):
    from tools import Session
    return Session(who, today, role=role, **({"db_path": db_path} if db_path else {}))


def kinds(rows):
    return [(r["kind"], r["value"], r["order_id"]) for r in rows]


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


def prompt_of(name):
    """시스템 프롬프트는 약속에 있는 함수에서 얻는다(25-2, 29-5). 평가 대상에 다른 메서드가 있다고 여기지 않는다."""
    import config
    from importlib import import_module
    return import_module("agent.memory" if name == "agent-v7" else "agent.gates").system(config.RAG_FIND)


class Talk:
    """한 도우미. 대화를 새로 열어도(again) 데이터베이스와 기억은 그대로다. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, folder, name="agent-v7") -> None:
        from agent import scenario
        from agent.courier import Courier
        self.target, self.folder, self.path, self.system = target, folder, folder / "shop.db", prompt_of(name)
        folder.mkdir(parents=True, exist_ok=True)
        scenario.fresh_db(self.path)
        self.courier, self.today, self.api = Courier(), TODAY, None
        self.again()

    def again(self):
        """새 대화. 다시 찾아온 고객이다."""
        from conversation import Conversation
        self.conversation = Conversation(self.system)
        return self

    def sql(self, *statements):
        with closing(sqlite3.connect(self.path)) as con, con:
            for statement in statements:
                con.execute(statement)

    def rows(self, table):
        with closing(sqlite3.connect(self.path)) as con:
            con.row_factory = sqlite3.Row
            there = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone()
            return [dict(r) for r in con.execute(f"SELECT * FROM {table}")] if there else []

    def mine(self, who="C-1001", role="고객"):
        from agent.memory import Memory
        return Memory(session(who, role, self.today, self.path))

    def ask(self, text, *steps, approve=True, who="C-1001", role="고객", **more):
        """steps는 모델이 차례로 할 일이다. 딕셔너리는 라우터가 옮겨 적은 것, 글은 답, 튜플은 도구 호출이다."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)
        self.api = fakes.FakeAPI(*map(one, steps or ("부르면 안 되는 호출",)))
        self.target.client = self.api.client()
        return self.target.answer(Request(text, [], [], who, self.today, "Asia/Seoul", self.path, conversation=self.conversation, role=role, courier=self.courier,
                                          approve=approve if callable(approve) else lambda pending: approve, now=datetime(self.today.year, self.today.month, self.today.day, 12), **more))

    def bodies(self, *, answering=True):
        """보낸 요청. answering이면 답하는 모델에게 보낸 것만(옮겨 적는 호출에는 도구가 없다)."""
        return [b for b in (json.loads(r.content) for r in self.api.requests) if "tools" in b or not answering]


def results(messages):
    """(도구 이름, 결과의 글). 부른 차례대로 짝을 짓는다. 가짜 응답의 도구 ID는 턴마다 같을 수 있다."""
    asked, found = {}, []
    for b in (b for m in messages if isinstance(m["content"], list) for b in m["content"]):
        if b["type"] == "tool_use":
            asked[b["id"]] = b["name"]
        elif b["type"] == "tool_result":
            found.append((asked[b["tool_use_id"]], b["content"]))
    return found


# 글을 볼 때는 값만 본다. 쉼표, 콜론, 날짜의 표기는 약속에 없다. 값은 통째로 같아야 한다
DAY = re.compile(r"(?<!\d)(?:(\d{4}|\d\d)\s*[년./-]\s*)?(\d{1,2})\s*[월./-]\s*(\d{1,2})(?!\d|\s*월)")


def told(text, kind, value):
    """'연락 방법: 문자', '연락 방법 문자', '연락 방법(문자)'가 몇 번 나오나."""
    return len(re.findall(rf"{kind}\W{{1,3}}{value}", text))


def has_won(text, amount):
    """49,000원, 49000원. 490,000원이나 490000원은 아니다."""
    return bool(re.search(rf"(?<![\d,])({amount:,}|{amount})(?!\d|,\d)", text))


def has_day(text, day):
    """2026-12-16, 2026. 12. 16., 2026년 12월 16일, 12월 16일, 12/16. 연도를 적었으면 연도까지 맞아야 한다."""
    year, *rest = map(int, day.split("-"))
    return any([int(m), int(d)] == rest and (not y or int(y) in (year, year % 100)) for y, m, d in DAY.findall(text))


def notes(body):
    """그 요청에 든 앱 알림."""
    return "\n".join(m["content"] for m in body["messages"] if m["role"] == "system")
