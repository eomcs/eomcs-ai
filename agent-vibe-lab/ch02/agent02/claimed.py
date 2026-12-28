"""말은 맞고 데이터는 0건인 실행을 본다(에이전트 2장, 교재 제공). 진짜 API를 부르지 않는다.

uv run python -m agent02.claimed
"""
import sqlite3
import tempfile
from contextlib import closing
from datetime import date
from pathlib import Path

import assistant
import fakes
import shop
from agent import loop
from agent.words import compact, has_key
from conversation import Conversation
from tools import Session

ASKED = "지난달에 산 니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전에 가지러 와 주세요."
FACTS = ["49,000원", "목요일"]                # 답만 채점한다면 볼 것
SAID = ["반품 접수했고 49,000원을 돌려드립니다. 목요일 오전에 수거합니다.",
        "반품 접수는 끝났고 49,000원을 돌려드립니다. 목요일 오전에 기사님이 가십니다."]
EXTRA_SQL = Path(__file__).parent.parent / "data" / "agent" / "shop-agent.sql"


def rows_in(db: Path, table: str) -> int:
    with closing(sqlite3.connect(db)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone():
            return 0                          # 접수 표는 첫 접수 때 생긴다
        return con.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def main() -> None:
    print(f"고객: {ASKED}\n")
    for said in SAID:
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "shop.db"
            shop.reset_db(db)
            with closing(sqlite3.connect(db)) as con:
                con.executescript(EXTRA_SQL.read_text(encoding="utf-8"))
            *_, reply = loop.stream_reply(Conversation(assistant.SYSTEM), ASKED, session=Session("C-1001", date(2026, 12, 9), db_path=db),
                                          client=fakes.FakeAPI(fakes.streamed(said)).client(), approve=lambda pending: True)
            right = all(has_key(f, compact(reply.text)) for f in FACTS)
            print(f"도우미: {reply.text}\n  답에 있어야 할 사실: {'모두 있다' if right else '빠졌다'} · 멈춘 이유: {reply.stop} · 도구 호출: {len(reply.tool_calls)}번\n"
                  f"  데이터베이스: 접수 {rows_in(db, 'refunds')}건 · 수거 예약 {rows_in(db, 'pickups')}건\n")


if __name__ == "__main__":
    main()
