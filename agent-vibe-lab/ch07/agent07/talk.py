"""한 마디에 프로세스 하나(에이전트 7장, 교재 제공). 말이 끝날 때마다 도우미의 프로세스가 끝난다. 이어지는 것은 파일에 남은 것뿐이다.

uv run python -m agent07.talk start [반품|취소]     새로 시작한다. 확인 화면이 뜨면 거기에서 끝난다
uv run python -m agent07.talk yes | no | go        화면에 답한다 / 끊긴 것을 이어 간다
uv run python -m agent07.talk again                고객이 같은 말을 다시 한다
uv run python -m agent07.talk change 금액|출고       그사이 주문이 바뀐다(취소의 겨울 패딩)
uv run python -m agent07.talk look                 지금 남아 있는 것
  --cut "커밋 뒤"        그 순간에 프로세스를 끈다. 이름은 agent/cuts.py의 MOMENTS
  --hours 21            시계를 그만큼 옮기고 나서
  --at-once             확인 화면이 뜨면 자리를 비우지 않고 곧바로 "네"를 누른다
  --as C-2002           다른 고객으로 로그인해서
  --target agent-v5     앞 장의 도우미로(start에서 정한다). 이어 갈 줄 모른다
  --dir 폴더             남기는 곳. 기본은 logs/agent07

모델은 정해 둔 대로 답하는 가짜다. 돈이 들지 않는다.
"""
import argparse
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path

import config

SAYS = {"반품": ("니트 가디건 단순 변심으로 반품해 주세요. 수거는 내일 오전이요", {"product": "니트 가디건", "reason": "단순 변심", "day": "내일", "slot": "오전"}),
        "취소": ("겨울 패딩 취소해 주세요", {"product": "겨울 패딩"})}
READING = {"ask": "취소·반품 접수", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
CHANGES = {"금액": "UPDATE orders SET item_total = 79000 WHERE order_id = '20261203-1188'", "출고": "UPDATE orders SET status = '배송 중' WHERE order_id = '20261203-1188'"}
SHIPPED = "그사이 상품이 출고되어 취소할 수 없습니다. 접수하지 않았습니다."
HOW = {"yes": "승인", "no": "거절", "go": "이어서"}


def count(path: Path, table: str) -> int:
    with closing(sqlite3.connect(path)) as con:
        there = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone()
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0] if there else 0


def look(here: Path) -> str:
    """파일에 남은 것만 센다."""
    from agent import cuts
    ledger = here / "courier.json"
    found = {"접수": count(here / "shop.db", "refunds"), **cuts.tries(here / "writes.jsonl"),
             "택배사": len(json.loads(ledger.read_text(encoding="utf-8"))["bookings"]) if ledger.exists() else 0, "우리 표의 수거": count(here / "shop.db", "pickups")}
    return " · ".join(f"{k} {v}" for k, v in found.items())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("act", choices=["start", *HOW, "again", "change", "look"])
    parser.add_argument("what", nargs="?")
    parser.add_argument("--cut")
    parser.add_argument("--hours", type=int, default=0)
    parser.add_argument("--at-once", action="store_true")
    parser.add_argument("--as", dest="who", default="C-1001")
    parser.add_argument("--target", default="agent-v6")
    parser.add_argument("--dir", type=Path, default=config.HERE / "logs" / "agent07")
    args = parser.parse_args()
    here, note = args.dir, args.dir / "now.json"
    if args.act != "start" and not note.exists():
        parser.error("먼저 start를 한다")
    if args.what not in {"start": (None, *SAYS), "change": tuple(CHANGES)}.get(args.act, (None,)):
        parser.error(f"{args.act} 뒤에 올 수 없다: {args.what}")
    here.mkdir(parents=True, exist_ok=True)
    config.CHECKPOINT_PATH, config.LOG_PATH = here / "checkpoints.db", here / "calls.jsonl"

    from agent import scenario
    if args.act == "start":
        for name in ("checkpoints.db", "checkpoints.db-wal", "checkpoints.db-shm", "courier.json", "writes.jsonl"):
            (here / name).unlink(missing_ok=True)
        scenario.fresh_db(here / "shop.db")
        now = {"at": "2026-12-09T12:00:00", "what": args.what or "반품", "target": args.target, "id": None, "screen": None}
    else:
        now = json.loads(note.read_text(encoding="utf-8"))
    now["at"] = (datetime.fromisoformat(now["at"]) + timedelta(hours=args.hours)).isoformat()
    if args.act == "change":
        with closing(sqlite3.connect(here / "shop.db")) as con, con:
            con.execute(CHANGES[args.what])
    if args.act not in ("change", "look"):
        speak(args, here, note, now)
    note.write_text(json.dumps(now, ensure_ascii=False), encoding="utf-8")
    print("  " + look(here))


def speak(args, here: Path, note: Path, now: dict) -> None:
    import fakes
    from agent import cuts, gates
    from agent.courier import Courier
    from conversation import Conversation
    from targets import Request, make_target
    if args.act in HOW and now["target"] != "agent-v6":
        sys.exit(f"  {now['target']}는 이어 갈 줄 모른다. 고객이 할 수 있는 것은 같은 말을 다시 하는 것(again)뿐이다")
    text, given = SAYS[now["what"]]
    target, when = make_target(now["target"], fake=True), datetime.fromisoformat(now["at"])
    said = args.act in ("start", "again")
    reading = [fakes.ok(json.dumps(READING | given, ensure_ascii=False))] if said else []        # 이어 갈 때는 넣지 않는다. 라우터가 읽은 것은 저장되어 있어야 한다
    target.client = fakes.FakeAPI(*reading, fakes.streamed(SHIPPED)).client()
    chat = here / "chats" / f"{now['id']}.json"
    system = gates.system(config.RAG_FIND)
    conversation = Conversation(system) if now["id"] is None else Conversation.load(chat, system) if chat.exists() else Conversation(system, id=now["id"])
    now["id"] = conversation.id
    note.write_text(json.dumps(now, ensure_ascii=False), encoding="utf-8")                      # 꺼지기 전에 적어 둔다
    print(f"[{when:%m월 %d일 %H시}] " + (f"고객: {text}" if said else {"yes": "확인 화면에서 '네'", "no": "확인 화면에서 '아니요'", "go": "이어서"}[args.act]))

    def die():
        print(f"  ✕ '{args.cut}'에서 꺼졌다\n  {look(here)}", flush=True)
        os._exit(9)
    more = {"now": when} if now["target"] == "agent-v6" else {}
    more |= {} if said else {"resume": HOW[args.act], "screen": now["screen"]}
    request = Request(text, [], [], args.who, when.date(), "Asia/Seoul", here / "shop.db", conversation=conversation, approve=lambda pending: True if args.at_once else None,
                      courier=Courier(ledger=here / "courier.json"), **more)
    try:
        with cuts.at(args.cut, die, here / "writes.jsonl"):
            answer = target.answer(request)
            conversation.save(here / "chats")
    except ValueError as e:                 # 이어 갈 것이 없거나 남의 것이다
        sys.exit(f"  멈췄다: {e}")
    screen = getattr(answer, "screen", None)
    now["screen"] = screen and screen["id"]
    print(f"  확인 화면: {screen['question']}\n  {datetime.fromisoformat(screen['until']):%m월 %d일 %H시}까지 답할 수 있다" if screen else f"도우미: {answer.text}")


if __name__ == "__main__":
    main()
