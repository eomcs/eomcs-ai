"""모델 없이 도구를 손으로 부른다(에이전트 3장, 교재 제공). 임시 데이터베이스에서 하고 끝나면 지운다.

uv run python -m agent03.hand C-1001 cancel_order order_id=20261203-1188
uv run python -m agent03.hand C-1001 create_return order_id=20261128-3305 reason="단순 변심" + book_pickup order_id=20261128-3305 day=2026-12-10 slot=오전
uv run python -m agent03.hand SL-101 get_settlement            SL-로 시작하면 판매자로 로그인한다
앞에 --no를 붙이면 확인 화면에서 거절하고, --silent를 붙이면 택배사가 답하지 않는다.
"""
import sys
import tempfile
from datetime import date
from pathlib import Path

from agent import scenario, state
from agent.courier import Courier
from agent.kit import tools_for
from tools import Session


def line(change: dict) -> str:
    """바뀐 줄 하나를 사람이 읽는 글로."""
    row, old = change["after"] or change["before"], change["before"]
    if change["kind"] == "바뀜":
        values = [f"{k} {old[k]} → {v}" for k, v in row.items() if old.get(k) != v]
    else:
        values = [str(row[k]) for k in row if k in ("order_id", "how", "reason", "amount", "day", "slot", "to_option", "customer_id")]
    return f"{change['table']} {change['key']} {change['kind']}: " + ", ".join(values)


def main() -> None:
    args = sys.argv[1:]
    flags = {a for a in args if a.startswith("--")}
    who, *rest = [a for a in args if a not in flags] or sys.exit(__doc__)
    role = "판매자" if who.startswith("SL-") else "고객"
    calls = [part.split("\n") for part in "\n".join(rest).split("\n+\n")]

    def approve(pending) -> bool:
        print(f"  확인 화면: {pending.question()} → {'거절' if '--no' in flags else '승인'}")
        return "--no" not in flags

    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        before, kit = state.snapshot(db), tools_for(role, Courier("응답 없음" if "--silent" in flags else "정상"))
        session = Session(None if who == "-" else who, date(2026, 12, 9), db_path=db, role=role)
        for n, (name, *pairs) in enumerate(calls):
            given = {k: None if v == "null" else v for k, v in (p.split("=", 1) for p in pairs)}
            print(f"{name} {given or ''}")
            run = kit.run(name, given, f"toolu_{n}", session, approve)
            print(f"  {'오류 ' + run.record['error'] if run.record['error'] else '결과'}: {run.block['content']}")
        changes = state.diff(before, state.snapshot(db))
        print("바뀐 것: " + (" / ".join(line(c) for c in changes) or "없음"))


if __name__ == "__main__":
    main()
