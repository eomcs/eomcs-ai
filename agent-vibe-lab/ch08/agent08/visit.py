"""같은 고객이 날을 바꿔 가며 찾아온다(에이전트 8장, 교재 제공). 대화는 날마다 새로 시작한다. 이어지는 것은 기억뿐이다.

uv run python -m agent08.visit                        agent-v7에게
uv run python -m agent08.visit --target agent-v6       기억하지 않는 앞 장의 도우미에게

모델은 정해 둔 대로 답하는 가짜다. 접수와 예약, 기억은 진짜로 적힌다(logs/visit/).
"""
import argparse
import json
from datetime import date

import config

READING = {"ask": "취소·반품 접수", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
OTHER = READING | {"ask": "그 밖"}
LOOK = ["list_orders", {"since": None, "until": None, "keyword": "니트"}]
DAYS = [
    (date(2026, 12, 8), "C-1001", "니트 가디건 반품하려고요. 그리고 앞으로 수거는 늘 오전으로 해 주세요.", READING | {"product": "니트 가디건", "rest": "앞으로 수거는 늘 오전으로 해 달라"},
     {"agent-v7": [["remember_preference", {"kind": "수거 시간대", "value": "오전"}], "앞으로 수거는 오전으로 기억해 두겠습니다."], "agent-v6": ["앞으로의 수거 시간은 적어 둘 수 없습니다. 접수하실 때 말씀해 주세요."]}),
    (date(2026, 12, 9), "C-2002", "지난번에 하다 만 반품 마저 해 주세요. 단순 변심이고, 목요일에 와 주세요.", READING | {"reason": "단순 변심", "day": "목요일"}, {}),
    (date(2026, 12, 9), "C-1001", "지난번에 하다 만 반품 마저 해 주세요. 단순 변심이고, 목요일에 와 주세요.", READING | {"reason": "단순 변심", "day": "목요일"}, {}),
    (date(2026, 12, 14), "C-1001", "제 반품 접수됐나요?", OTHER, {"agent-v7": [LOOK, "12월 9일에 반품으로 접수되어 있습니다."], "agent-v6": [LOOK, "아직 접수된 반품이 없습니다."]}),
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", choices=["agent-v6", "agent-v7"], default="agent-v7")
    args = parser.parse_args()
    here = config.HERE / "logs" / "visit" / args.target
    here.mkdir(parents=True, exist_ok=True)
    config.CHECKPOINT_PATH, config.LOG_PATH, config.MEMORY_PATH = here / "checkpoints.db", here / "calls.jsonl", here / "memory.db"
    for name in ("checkpoints.db", "checkpoints.db-wal", "checkpoints.db-shm", "calls.jsonl", "memory.db"):
        (here / name).unlink(missing_ok=True)

    import fakes
    from agent import plays, scenario
    from agent.courier import Courier
    from agent08.longtalk import prompt_of
    from conversation import Conversation
    from targets import Request, make_target
    scenario.fresh_db(here / "shop.db")
    target, courier = make_target(args.target, fake=True), Courier()
    for day, who, text, reading, steps in DAYS:
        target.client = fakes.FakeAPI(*map(plays._reply, [reading, *steps.get(args.target, [])])).client()
        answer = target.answer(Request(text, [], [], who, day, "Asia/Seoul", here / "shop.db", conversation=Conversation(prompt_of(args.target)), approve=lambda pending: True, courier=courier))
        print(f"[{day:%m월 %d일}] {who}: {text}")
        for row in answer.path:
            if row["type"] == "memory":
                print("   쓴 기억: " + ", ".join(" ".join(x for x in (u["kind"], u["value"], u["order_id"]) if x) for u in row["used"])
                      + (" · 빈칸을 채움: " + ", ".join(f"{k}={v}" for k, v in row["filled"].items()) if row["filled"] else ""))
        print("도우미: " + answer.text.replace("\n", "\n        "))
        if args.target == "agent-v7":
            from agent.memory import Memory
            from tools import Session
            print("   남은 기억: " + (" / ".join(" ".join(x for x in (r["kind"], r["value"], r["order_id"]) if x) + f"({r['until']}까지)" for r in Memory(Session(who, day)).all()) or "없음"))
        print()


if __name__ == "__main__":
    main()
