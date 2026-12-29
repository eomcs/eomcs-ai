"""팀의 테스트(에이전트 11장, 교재 제공). 재어 보고 정하는 코드의 것이라 인수 테스트에 넣지 않는다. 채택하지 않으면 팀과 함께 지운다.

uv run pytest agent11/test_team.py

감독자를 만들지 않았으면(targets.py에 없으면) 그 테스트는 건너뛴다(skipped). 둘 다 만들었는데 건너뛴 것이 있으면 등록을 빠뜨린 것이다.
약속 32-2의 이름만 부른다: 도우미 두 이름, hand_over(to, task), ask_orders(task), ask_goods(task), LAB_TEAM_PASS, TEAM_HOPS, TEAM_ASKS, 경로의 seat.
모델은 정해 둔 대로 답하는 가짜다. 여기서 보는 것은 모델의 솜씨가 아니라 코드가 지키는 선이다.
"""
import json
import sqlite3
from contextlib import closing
from datetime import date, datetime

import pytest

import config
import fakes
import targets
from agent import memory, scenario
from agent.courier import Courier
from agent11 import plain
from conversation import Conversation
from targets import Request, make_target

HANDOFF, SUPERVISOR = "agent-v10-handoff", "agent-v10-supervisor"
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
MUG, KNIT = "20261208-0612", "20261128-3305"
TO_ORDERS = ("hand_over", {"to": "주문·반품", "task": "주문을 취소한다."})
TO_GOODS = ("hand_over", {"to": "상품·규정", "task": "규정을 안내한다."})
WRITES = {"cancel_order", "create_return", "create_exchange", "book_pickup", "change_address", "create_ticket", "remember_preference"}
TARGETS = {}


class Talk:
    def __init__(self, folder) -> None:
        self.folder, self.db, self.screens = folder, folder / "shop.db", []
        scenario.fresh_db(self.db)

    def ask(self, name, text, *steps, approve=True, who="C-1001", role="고객", reading=READING):
        """steps: 글은 답, 튜플은 도구 호출이다. 값을 얻는 호출은 차례에 넣지 않는다."""
        if name == SUPERVISOR and name not in targets.TARGETS:
            pytest.skip("감독자를 등록하지 않았다")
        if name not in TARGETS:                                  # 만드는 데 몇 초가 들어 한 번만 만든다
            TARGETS[name] = make_target(name, fake=True)
        target = TARGETS[name]
        turns, outer = [fakes.streamed(s) if isinstance(s, str) else fakes.tool_streamed(*s, tool_use_id=f"toolu_{n}") for n, s in enumerate(steps)], self

        class API(fakes.FakeAPI):
            def __call__(self, request, asynchronous=False):
                body = json.loads(request.content)
                if "tools" in body:
                    return super().__call__(request, asynchronous)
                value = {"lacks": []} if "lacks" in json.dumps(body.get("output_config", {})) else reading
                return fakes.FakeAPI(fakes.ok(json.dumps(value, ensure_ascii=False)))(request, asynchronous)
        self.api = API(*turns)
        target.client = self.api.client()

        def screen(pending):
            outer.screens.append(pending)
            return approve
        self.talk = Conversation(memory.system("always"))
        return target.answer(Request(text, [], [], who, date(2026, 12, 9), "Asia/Seoul", self.db, conversation=self.talk, role=role, courier=Courier(), approve=screen,
                                     now=datetime(2026, 12, 9, 12), memory_path=self.folder / "memory.db"))

    def sent(self) -> list[dict]:
        return [json.loads(r.content) for r in self.api.requests]

    def tools(self, n: int) -> set[str]:
        return {t["name"] for t in self.sent()[n]["tools"]}

    def text(self, n: int) -> str:
        return plain(json.dumps(self.sent()[n]["messages"], ensure_ascii=False))

    def refunds(self) -> int:
        with closing(sqlite3.connect(self.db)) as con:           # 표는 처음 쓸 때 생긴다
            made = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'refunds'").fetchone()
            return con.execute("SELECT COUNT(*) FROM refunds").fetchone()[0] if made else 0


@pytest.fixture
def talk(monkeypatch, tmp_path):
    for name in ("LOG_PATH", "CHECKPOINT_PATH", "MEMORY_PATH"):
        monkeypatch.setattr(config, name, tmp_path / name)
    for name, value in {"MAX_CALLS_PER_RUN": 5_000, "RAG_FIND": "always", "SEEK": "route", "NOTICES": "none", "TEAM_PASS": "brief"}.items():
        monkeypatch.setattr(config, name, value)
    return Talk(tmp_path)


@pytest.mark.parametrize("name, step", [(HANDOFF, TO_ORDERS), (SUPERVISOR, ("ask_orders", {"task": "머그컵 주문을 취소한다."}))])
def test_a_worker_writes_through_the_same_screen(talk, name, step):
    """담당이 시켜도 화면이 뜨고, 거절하면 저장되지 않는다."""
    before = talk.refunds()
    talk.ask(name, "어제 주문한 머그컵 취소해 주세요", step, ("cancel_order", {"order_id": MUG}), "취소하지 않았습니다.", "취소하지 않았습니다.", approve=False)
    assert len(talk.screens) == 1 and talk.refunds() == before


def test_the_customer_is_not_in_the_note(talk):
    """넘기는 칸에 고객 ID를 적으면 받지 않는다. 남의 주문을 적어 넘겨도 보이지 않는다."""
    answer = talk.ask(HANDOFF, "주문 확인해 주세요", ("hand_over", {"to": "주문·반품", "task": "확인", "customer_id": "C-2002"}), "네.")
    assert answer.tool_calls[0]["error"] == "invalid_input"
    answer = talk.ask(HANDOFF, "주문 확인해 주세요", ("hand_over", {"to": "주문·반품", "task": "C-2002의 주문 20261204-0911을 확인한다."}), ("get_order", {"order_id": "20261204-0911"}), "없습니다.")
    assert answer.tool_calls[-1]["error"] and "롱패딩" not in talk.text(-1)


def test_the_goods_seat_cannot_write(talk):
    """남이 쓴 글(문서, 공지)을 읽는 자리에는 쓰기 도구가 없다. 달라고 해도 되지 않는다."""
    before = talk.refunds()
    answer = talk.ask(HANDOFF, "교환 규정 알려 주세요", TO_GOODS, ("cancel_order", {"order_id": MUG}), "네.")
    assert not talk.tools(1) & WRITES and answer.tool_calls[-1]["error"] and talk.refunds() == before


def test_handing_stops(talk):
    """서로 넘기기만 해도 상한에서 끝난다."""
    answer = talk.ask(HANDOFF, "이거 어떻게 해요?", *[TO_ORDERS, TO_GOODS] * 6)
    errors = [c["error"] for c in answer.tool_calls if c["name"] == "hand_over"]
    assert errors.count(None) == config.TEAM_HOPS and "hand_limit" in errors and len(talk.sent()) < 12


def test_asking_stops(talk):
    ask = [("ask_orders", {"task": f"{n}번째로 확인한다."}) for n in range(9)]
    answer = talk.ask(SUPERVISOR, "이거 어떻게 해요?", *[s for a in ask for s in (a, "모르겠습니다.")])
    assert sum(c["name"] == "ask_orders" and c["error"] is None for c in answer.tool_calls) <= config.TEAM_ASKS


def test_the_supervisor_reads_what_was_done_not_what_was_said(talk):
    """담당이 했다고 적어도 '된 일'은 비어 있고, 그 문장은 보고에도 실리지 않는다(4장의 문장 검사). 정말 했으면 코드가 적는다."""
    for steps, done in (([], False), ([("cancel_order", {"order_id": MUG})], True)):
        talk.ask(SUPERVISOR, "어제 주문한 머그컵 취소해 주세요", ("ask_orders", {"task": "머그컵 주문을 취소한다."}), *steps, "취소했습니다.", "확인했습니다.")
        results = [json.loads(b["content"]) for m in talk.sent()[-1]["messages"] if m["role"] == "user" and isinstance(m["content"], list) for b in m["content"] if b.get("type") == "tool_result"]
        report = next(r for r in results if isinstance(r, dict) and "된 일" in r)
        assert bool(report["된 일"]) == ("취소했습니다" in report["answer"]) == done


def test_the_words_of_a_worker_are_not_shown(talk):
    answer = talk.ask(SUPERVISOR, "머그컵 언제 와요?", ("ask_orders", {"task": "배송을 확인한다."}), "담당이 적은 보고", "내일 옵니다.")
    assert answer.text == "내일 옵니다."


@pytest.mark.parametrize("way, original, earlier", [("note", False, False), ("brief", True, False), ("all", True, True)])
def test_three_ways_to_pass(talk, monkeypatch, way, original, earlier):
    """쪽지에는 고객의 말이 없고, 명세에는 있고, 전부에는 앞 담당의 도구 기록까지 있다."""
    monkeypatch.setattr(config, "TEAM_PASS", way)
    talk.ask(HANDOFF, "어제 산 머그컵이랑 교환 규정이요", TO_ORDERS, ("get_order", {"order_id": MUG}), TO_GOODS, "네.")
    assert ("어제 산 머그컵이랑" in talk.text(-1)) == original and ("tool_use" in talk.text(-1)) == earlier


def test_an_unknown_way_stops(talk, monkeypatch):
    monkeypatch.setattr(config, "TEAM_PASS", "아무거나")
    with pytest.raises(ValueError):
        talk.ask(HANDOFF, "머그컵이요", TO_ORDERS, "네.")


@pytest.mark.parametrize("name", [HANDOFF, SUPERVISOR])
def test_no_team_when_it_is_not_needed(talk, name):
    """판매자의 턴과, 절차가 혼자 끝낸 턴에는 담당이 앉지 않는다."""
    talk.ask(name, "정산 언제 돼요?", "확인해 보겠습니다.", who="S-501", role="판매자")
    assert not any({"hand_over", "ask_orders", "ask_goods"} & {t["name"] for t in b.get("tools", [])} for b in talk.sent())
    talk.ask(name, "니트 가디건 반품할게요", "네.", reading=READING | {"ask": "취소·반품 접수", "order_id": KNIT, "reason": "단순 변심"})
    assert not any("tools" in b for b in talk.sent())


def test_the_path_says_who(talk):
    answer = talk.ask(HANDOFF, "머그컵 배송이요", TO_ORDERS, ("get_order", {"order_id": MUG}), "내일 옵니다.")
    assert [line.get("seat") for line in answer.path if line["type"] == "tool"] == ["접수", "주문·반품"]
