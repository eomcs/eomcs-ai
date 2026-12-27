"""멈출 줄 모르는 가짜 모델에게 작업 하나를 맡기고 걸은 길을 본다(에이전트 1장, 교재 제공). 진짜 API를 부르지 않는다.

uv run python -m agent01.stuck            도구를 부르고 또 부른다. 고객은 접수를 승인한다
uv run python -m agent01.stuck --decline  고객이 거절한다
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

import assistant
import fakes
import shop
from agent import loop, paths
from conversation import Conversation
from tools import Session, refunds_of

ORDER = "20261203-1188"
SAID = [("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"}), ("calc_refund", {"order_id": ORDER, "reason": "단순 변심"}),
        ("request_refund", {"order_id": ORDER, "reason": "단순 변심"}), ("get_order", {"order_id": ORDER}), "여기까지 했습니다."]


def main() -> None:
    api, path = fakes.FakeAPI(*[fakes.streamed(s) if isinstance(s, str) else fakes.tool_streamed(*s) for s in SAID]), []

    def approve(pending) -> bool:
        print(f"확인 화면: {pending.question()} → {'거절' if '--decline' in sys.argv else '승인'}\n")
        return "--decline" not in sys.argv

    with tempfile.TemporaryDirectory() as folder:                        # 내 data/shop.db는 건드리지 않는다
        shop.reset_db(Path(folder) / "shop.db")
        session = Session("C-1001", date(2026, 12, 9), db_path=Path(folder) / "shop.db")
        *_, reply = loop.stream_reply(Conversation(assistant.SYSTEM), "지난주에 산 패딩 환불해 주세요.", session=session, client=api.client(), approve=approve, path=path)
        saved = len(refunds_of(session))                                 # 모델의 말이 아니라 데이터베이스에서 센다. 폴더가 지워지기 전에 읽는다
    print(paths.render(path))
    print(f"\n고객이 본 글: {reply.text}\n멈춘 이유: {reply.stop} · 닿은 상한: {reply.limit} · 접수된 환불: {saved}건")


if __name__ == "__main__":
    main()
