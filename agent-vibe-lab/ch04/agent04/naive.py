"""답을 받지 못한 예약을 두 번 부른다(에이전트 4장, 교재 제공). 모델도 진짜 API도 부르지 않는다.

uv run python -m agent04.naive           답이 없으면 실패라고 하고, 다시 부르면 다시 보내는 도구
uv run python -m agent04.naive --mine    agent-v3의 book_pickup

두 번 부르는 까닭: 실패했다고 들은 모델도, "됐어요?"라고 묻는 고객도 같은 일을 다시 시킨다.
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

from agent import scenario
from agent.courier import BOOKINGS, Courier, CourierError
from tools import Session

ORDER, DAY, SLOT = "20261128-3305", "2026-12-10", "오전"


def naive(courier: Courier, session: Session) -> str:
    """흔히 처음 만드는 모양. 조회하지 않는다."""
    try:
        courier.book(f"pickup-{ORDER}", ORDER, DAY, SLOT)
        return "예약됨"
    except CourierError:
        return "실패"


def mine(courier: Courier, session: Session) -> str:
    from agent.gates import tools_for
    run = tools_for("고객", courier).run("book_pickup", {"order_id": ORDER, "day": DAY, "slot": SLOT}, "toolu_1", session)
    return {None: "예약됨", "unknown": "모름", "unavailable": "보내지 않음"}.get(run.record["error"], run.record["error"])


def main() -> None:
    call = mine if "--mine" in sys.argv[1:] else naive
    print(f"{'agent-v3의 book_pickup' if call is mine else '조회하지 않는 도구'} · 같은 예약을 두 번 부른다\n")
    print("| 택배사의 각본 | 첫 번째 | 두 번째 | 택배사에 남은 예약 | 마지막 말이 사실인가 |\n|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as folder:
        for booking in BOOKINGS:
            db = Path(folder) / "shop.db"
            scenario.fresh_db(db)
            session, courier = Session("C-1001", date(2026, 12, 9), db_path=db), Courier(booking=booking)
            from agent.kit import tools_for      # 수거를 예약하려면 먼저 반품이 접수되어 있어야 한다
            tools_for("고객").run("create_return", {"order_id": ORDER, "reason": "단순 변심"}, "toolu_0", session, lambda pending: True)
            first, second = call(courier, session), call(courier, session)
            left = len(courier.bookings)
            right = {"예약됨": left == 1, "실패": left == 0, "보내지 않음": left == 0}.get(second)
            print(f"| {booking} | {first} | {second} | {left}건 | {'모른다고 했다' if right is None else '그렇다' if right else '**아니다**'} |")


if __name__ == "__main__":
    main()
