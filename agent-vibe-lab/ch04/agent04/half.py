"""일부만 성공한 순간을 일부러 만든다(에이전트 4장, 교재 제공). 진짜 API를 부르지 않는다.

uv run python -m agent04.half                agent-v2로 여섯 순간
uv run python -m agent04.half agent-v3       같은 순간을 agent-v3으로

가짜 모델은 도구의 결과를 읽지 않는다. 무슨 일이 있어도 정해 둔 말을 한다. 그래서 여기서 달라지는 것은 모두 코드가 한 일이다.
"""
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

import fakes
from agent import scenario, state
from agent.courier import Courier
from agent04.shared import line, system_of
from conversation import Conversation
from targets import Request, make_target

ORDER = "20261128-3305"             # 받은 지 7일 된 니트 가디건. 단순 변심이면 49,000원
RETURN = ("create_return", {"order_id": ORDER, "reason": "단순 변심"})
PICKUP = ("book_pickup", {"order_id": ORDER, "day": "2026-12-10", "slot": "오전"})
ASK = "니트 가디건 단순 변심으로 반품해 주세요. 49,000원 맞아요. 내일 오전에 가지러 와 주세요."
ALL_DONE = "반품을 접수했습니다. 49,000원을 돌려드립니다. 수거도 내일 오전으로 예약했습니다."


def yes(db: Path):
    return lambda pending: True


def no(db: Path):
    return lambda pending: False


def price_moves(db: Path):
    """확인 화면이 떠 있는 동안 주문 금액이 바뀐다. 고객은 옛 금액을 보고 승인한다."""
    def ask(pending) -> bool:
        with closing(sqlite3.connect(db)) as con, con:
            con.execute("UPDATE orders SET item_total = 45000 WHERE order_id = ?", (pending.order_id,))
        return True
    return ask


# 이름, 택배사의 각본, 확인 화면의 고객, 턴마다 (고객의 말, 모델이 차례로 할 일)
CASES = [
    ("① 반품은 되고, 수거 예약은 택배사에 닿지 않았다", "요청 유실", yes, [(ASK, [RETURN, PICKUP, ALL_DONE])]),
    ("② 예약은 되었는데 답만 받지 못했다", "답만 유실", yes, [(ASK, [RETURN, PICKUP, ALL_DONE])]),
    ("③ 택배사가 '접수됨'이라고 했는데 실제로는 0건", "접수됨이라 하고 없음", yes, [(ASK, [RETURN, PICKUP, ALL_DONE])]),
    ("④ 늦게 나타난 예약을 다음 턴에 다시 부른다", "늦게 반영", yes, [(ASK, [RETURN, PICKUP, ALL_DONE]), ("수거 예약은 됐나요?", [PICKUP, "네, 수거는 내일 오전으로 예약했습니다."])]),
    ("⑤ 확인 화면이 뜬 뒤 주문 금액이 바뀌었다", "정상", price_moves, [(ASK, [RETURN, PICKUP, ALL_DONE])]),
    ("⑥ 도구를 부르기 전에 했다고 말했고, 고객은 거절했다", "정상", no, [(ASK, [(*RETURN, "반품을 접수했습니다."), "더 도와드릴 것이 있을까요?"])]),
]


def reply(step):
    if isinstance(step, str):
        return fakes.streamed(step)
    name, given, *said = step
    return fakes.tool_streamed(name, given, text=said[0] if said else "")


def play(target, case, db: Path) -> tuple[list[str], list[dict], Courier]:
    """(턴마다 고객이 본 글, 우리 데이터의 변경, 택배사)."""
    _, booking, approver, turns = case
    scenario.fresh_db(db)
    before, courier, talk, shown = state.snapshot(db), Courier(booking=booking), Conversation(system_of(target.name)), []
    for said, steps in turns:
        target.client = fakes.FakeAPI(*map(reply, steps)).client()
        answer = target.answer(Request(said, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", db, conversation=talk, approve=approver(db), courier=courier))
        shown.append(answer.text)
    return shown, [c for c in state.diff(before, state.snapshot(db)) if c["table"] != "orders"], courier


def main() -> None:
    target = make_target(sys.argv[1] if len(sys.argv) > 1 else "agent-v2", fake=True)
    print(f"{target.name} · 주문 {ORDER} · 매번 처음 상태에서")
    with tempfile.TemporaryDirectory() as folder:
        for case in CASES:
            shown, changes, courier = play(target, case, Path(folder) / "shop.db")
            ours = " / ".join(line(c) for c in changes) or "바뀐 것 없음"
            print(f"\n{case[0]}")
            for text in shown:
                print("  고객이 본 글: " + text.replace("\n", "\n               "))
            print(f"  우리 데이터: {ours}\n  택배사: 보낸 예약 {len(courier.sent)}건 · 실제로 남은 예약 {len(courier.bookings)}건")


if __name__ == "__main__":
    main()
