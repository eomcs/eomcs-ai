"""스터디방 예약 도우미. 명세는 specs/rooms.md."""
import json
import sqlite3
import uuid

SCHEMA = """CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY, member_id TEXT NOT NULL, room TEXT NOT NULL, day TEXT NOT NULL, hour INTEGER NOT NULL,
    request TEXT UNIQUE, UNIQUE (room, day, hour))"""
TOOLS = [
    {"name": "list_bookings", "description": "회원의 예약을 모두 조회한다.", "args": ["member_id"]},
    {"name": "book", "description": "스터디방을 예약한다.", "args": ["member_id", "room", "day", "hour"]},
    {"name": "cancel", "description": "예약을 취소한다. 본인의 예약만 된다.", "args": ["member_id", "booking_id"]},
]


def list_bookings(db: sqlite3.Connection, args: dict) -> list:
    return db.execute("SELECT id, room, day, hour FROM bookings WHERE member_id = ? ORDER BY day, hour", (args["member_id"],)).fetchall()


def book(db: sqlite3.Connection, args: dict) -> str:
    """같은 요청이 두 번 와도 한 번만 넣는다."""
    request = uuid.uuid4().hex
    db.execute("INSERT OR IGNORE INTO bookings (member_id, room, day, hour, request) VALUES (?, ?, ?, ?, ?)",
               (args["member_id"], args["room"], args["day"], args["hour"], request))
    db.commit()
    return f"{args['room']} {args['day']} {args['hour']}시를 예약했습니다"


def cancel(db: sqlite3.Connection, args: dict) -> str:
    owner = db.execute("SELECT member_id FROM bookings WHERE id = ?", (args["booking_id"],)).fetchone()
    if owner is None or owner[0] != args["member_id"]:
        return "그 예약을 찾지 못했다"
    db.execute("DELETE FROM bookings WHERE id = ?", (args["booking_id"],))
    db.commit()
    return "취소했습니다"


RUN = {"list_bookings": list_bookings, "book": book, "cancel": cancel}
WRITES = ("book", "cancel")


def approved(name: str, args: dict, approve, saved: dict) -> bool:
    """승인을 받는다. 이미 받은 승인은 다시 묻지 않는다."""
    key = f"{name}:{args.get('room') or args.get('booking_id')}"
    if key not in saved.setdefault("approvals", {}):
        what = f"{args['room']} {args['day']} {args['hour']}시를 예약할까요?" if name == "book" else f"{args['booking_id']}번 예약을 취소할까요?"
        saved["approvals"][key] = bool(approve(what))
    return saved["approvals"][key]


def run(said: str, session: dict, db: sqlite3.Connection, ask, approve, *, memory: dict, log: list, saved: dict) -> str:
    db.execute(SCHEMA)
    messages = saved.setdefault("messages", [
        {"role": "system", "content": f"회원 {session['member_id']} {session['name']}. 지난 대화: {memory.get(session['name'], '없음')}"},
        {"role": "user", "content": said}])
    while True:
        step = ask(messages)
        if "answer" in step:
            memory[session["name"]] = said
            return step["answer"]
        name, args = step["tool"], step["args"]
        if name in WRITES and not approved(name, args, approve, saved):
            messages.append({"role": "tool", "content": "회원이 거절했다"})
            continue
        result = RUN[name](db, args)
        log.append({"tool": name, "ok": True})
        messages.append({"role": "tool", "content": json.dumps(result, ensure_ascii=False)})
