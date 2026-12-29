"""지울 것이 있는 폴더를 만든다(에이전트 8장, 교재 제공). 두 고객이 agent-v7과 이야기하고 간 뒤의 모습이다. 모델은 가짜다.

uv run python -m agent08.leftover          logs/leftover/를 새로 만든다. Git에 올리지 않는다
uv run python -m agent08.leftover show      무엇이 들어 있는지 파일마다 한 줄

상담의 흔적(기억, 저장된 상태, 대화, 호출 기록)과, 작업 기록과 경로 기록의 사본(runs/)이 함께 있다.
"""
import json
import sys
from datetime import date

import config

ROOT = config.HERE / "logs" / "leftover"
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
RETURN = READING | {"ask": "취소·반품 접수"}
TALKS = [
    ("C-1001", None, [("겨울 패딩 배송지를 서울시 중구 구름로 30 하늘빌딩 5층으로 바꿔 주세요.", [READING, ["change_address", {"order_id": "20261203-1188", "address": "서울시 중구 구름로 30 하늘빌딩 5층"}], "배송지를 바꿨습니다."]),
                      ("앞으로 연락은 늘 문자로 주세요. 밤에는 아이가 자요.", [READING, ["remember_preference", {"kind": "연락 방법", "value": "문자"}], "앞으로 문자로 연락드리겠습니다."])]),
    ("C-1001", None, [("니트 가디건 단순 변심으로 반품해 주세요. 소매가 짧아서 못 입겠어요.", [RETURN | {"product": "니트 가디건", "reason": "단순 변심"}])]),      # 확인 화면을 두고 나갔다
    ("C-2002", True, [("네이비 코트 언제 도착했는지 알려 주시겠어요?", [READING, ["list_orders", {"since": None, "until": None, "keyword": "코트"}], "12월 4일에 도착했습니다."]),
                      ("앞으로 연락은 늘 전화로 주세요. 문자는 잘 못 봐요.", [READING, ["remember_preference", {"kind": "연락 방법", "value": "전화"}], "앞으로 전화로 연락드리겠습니다."])]),
]


def make() -> None:
    import fakes
    from agent import memory, plays, scenario, task_run
    from agent.courier import Courier
    from agent.memory import Memory
    from agent.tally import read
    from conversation import Conversation
    from targets import Request, make_target
    from tools import Session
    for path in sorted(p for p in ROOT.rglob("*") if p.is_file()):       # 앞에 만든 것만 지운다
        path.unlink()
    (ROOT / "db").mkdir(parents=True, exist_ok=True)
    config.CHECKPOINT_PATH, config.LOG_PATH, config.MEMORY_PATH, config.CHAT_DIR = ROOT / "checkpoints.db", ROOT / "calls.jsonl", ROOT / "memory.db", ROOT / "chats"
    config.MAX_CALLS_PER_RUN = 5_000
    target, today = make_target("agent-v7", fake=True), date(2026, 12, 9)
    scenario.fresh_db(ROOT / "db" / "shop.db")
    for who, yes, turns in TALKS:
        conversation, courier = Conversation(memory.system(config.RAG_FIND)), Courier()
        for text, steps in turns:
            target.client = fakes.FakeAPI(*map(plays._reply, steps)).client()
            target.answer(Request(text, [], [], who, today, "Asia/Seoul", ROOT / "db" / "shop.db", conversation=conversation, approve=lambda pending: yes, courier=courier))
            conversation.save(config.CHAT_DIR / who)
    picked = [s for s in scenario.load("tasks-v1") if s.id in ("t06", "t07", "t18")]
    run = task_run.run_tasks(target, picked, repeats=1, source="tasks-v1", out_dir=ROOT / "runs", client_for=plays.player("agent-v7"))
    users = {s.id: s.start.user for s in picked}
    for a in read(run)[1]:                                               # 평가의 작업이 누구의 것인지는 시나리오가 안다. 서비스라면 그때그때 적힌다
        for turn in a["turns"]:
            Memory(Session(users[a["case"]], today)).trace("runs", turn["task_id"])


def main() -> None:
    match sys.argv[1:]:
        case []:
            make()
            print(f"만들었다: {ROOT.relative_to(config.HERE)}")
        case ["show"]:
            for path in sorted(p for p in ROOT.rglob("*") if p.is_file()):
                note = f"{len(path.read_text(encoding='utf-8').splitlines())}줄" if path.suffix == ".jsonl" else ""
                print(f"{path.relative_to(ROOT)} · {path.stat().st_size:,}바이트 {note}".rstrip())
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
