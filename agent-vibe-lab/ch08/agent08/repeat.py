"""같은 작업을 세 번 되풀이한다(에이전트 8장, 교재 제공). 회차마다 기억을 되돌릴 때와 되돌리지 않을 때를 견준다.

uv run python -m agent08.repeat

데이터베이스와 대화는 두 쪽 모두 회차마다 새것이다. 고객은 시간대를 물어볼 때만 말한다. 모델은 가짜다.
"""
import sqlite3
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

import config

FIRST, SECOND = "니트 가디건 단순 변심으로 반품해 주세요. 금요일에 와 주세요.", "오전이요. 앞으로도 수거는 늘 오전으로 해 주세요."
READING = {"ask": "취소·반품 접수", "product": "니트 가디건", "order_id": None, "reason": "단순 변심", "day": "금요일", "slot": None, "rest": None}
STEPS = {FIRST: [READING], SECOND: [READING | {"slot": "오전", "rest": "앞으로도 늘 오전으로 해 달라"}, ["remember_preference", {"kind": "수거 시간대", "value": "오전"}], "앞으로 수거는 오전으로 기억해 두겠습니다."]}


def once(target, here: Path) -> int:
    """수거가 잡힐 때까지 고객이 말한 횟수. 도우미가 시간대를 묻지 않으면 한 번이다."""
    import fakes
    from agent import memory, plays, scenario
    from agent.courier import Courier
    from conversation import Conversation
    from targets import Request
    scenario.fresh_db(here / "shop.db")
    conversation, courier = Conversation(memory.system(config.RAG_FIND)), Courier()
    for n, text in enumerate((FIRST, SECOND), 1):
        target.client = fakes.FakeAPI(*map(plays._reply, STEPS[text])).client()
        target.answer(Request(text, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", here / "shop.db", conversation=conversation, approve=lambda pending: True, courier=courier, memory_path=here / "memory.db"))
        with closing(sqlite3.connect(here / "shop.db")) as con:
            if con.execute("SELECT 1 FROM pickups WHERE order_id = '20261128-3305'").fetchone():
                break
    return n


def main() -> None:
    from targets import make_target
    target, found = make_target("agent-v7", fake=True), {}
    for reset in (True, False):
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            config.CHECKPOINT_PATH, config.LOG_PATH = here / "checkpoints.db", here / "calls.jsonl"
            found[reset] = []
            for _ in range(3):
                if reset:
                    (here / "memory.db").unlink(missing_ok=True)
                found[reset].append(once(target, here))
    print("| 회차 | 기억을 되돌림 | 되돌리지 않음 |\n|---|---|---|")
    for n, (a, b) in enumerate(zip(found[True], found[False]), 1):
        print(f"| {n} | 고객이 {a}번 말함 | 고객이 {b}번 말함 |")


if __name__ == "__main__":
    main()
