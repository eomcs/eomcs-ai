"""모델 없이 agent-v3의 도구를 손으로 부른다(에이전트 4장, 교재 제공). 임시 데이터베이스에서 하고 끝나면 지운다.

uv run python -m agent04.hand C-8008 create_return order_id=20261201-7781 reason=불량·오배송
uv run python -m agent04.hand C-1001 seen="배송비 6,000원입니다" create_exchange order_id=20261128-3305 reason="단순 변심" to_option=회색/L
uv run python -m agent04.hand C-1001 booking="답만 유실" create_return order_id=20261128-3305 reason="단순 변심" + book_pickup order_id=20261128-3305 day=2026-12-10 slot=오전
고객 ID 뒤에 said=(고객이 한 말), seen=(앞의 턴에서 고객이 본 글), booking=(수거 예약의 각본)을 넣을 수 있다. --no를 붙이면 확인 화면에서 거절한다.
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

from agent import scenario, state
from agent.courier import Courier
from agent.gates import tools_for
from agent04.shared import line
from tools import Session


def main() -> None:
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    who, *rest = [a for a in args if a not in flags] or sys.exit(__doc__)
    around = {"said": "", "seen": "", "booking": "정상"}
    while rest and rest[0].split("=", 1)[0] in around:
        key, value = rest.pop(0).split("=", 1)
        around[key] = value
    if not rest:
        sys.exit(__doc__)
    calls = [part.split("\n") for part in "\n".join(rest).split("\n+\n")]

    def approve(pending) -> bool:
        print(f"  확인 화면: {pending.question()} → {'거절' if '--no' in flags else '승인'}")
        return "--no" not in flags

    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        courier = Courier(booking=around["booking"])
        before, desk = state.snapshot(db), tools_for("고객", courier, said=around["said"], seen=around["seen"])
        session = Session(None if who == "-" else who, date(2026, 12, 9), db_path=db)
        for n, (name, *pairs) in enumerate(calls):
            given = {k: None if v == "null" else v for k, v in (p.split("=", 1) for p in pairs)}
            print(f"{name} {given or ''}")
            run = desk.run(name, given, f"toolu_{n}", session, approve)
            print(f"  {'오류 ' + run.record['error'] if run.record['error'] else '결과'}: {run.block['content']}")
        changes = state.diff(before, state.snapshot(db))
        print("바뀐 것: " + (" / ".join(line(c) for c in changes) or "없음"))
        if courier.sent:
            print(f"택배사: 보낸 예약 {len(courier.sent)}건 · 실제로 남은 예약 {len(courier.bookings)}건")


if __name__ == "__main__":
    main()
