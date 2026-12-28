"""시나리오를 쓸 때 볼 데이터(에이전트 2장, 교재 제공). 금액은 보여 주지 않는다. 규정을 보고 사람이 셈한다.

uv run python -m agent02.look             고객 목록과 표마다 몇 줄인지
uv run python -m agent02.look C-1001      그 고객의 주문, 쿠폰, 배송지
uv run python -m agent02.look 수거        날짜와 시간대마다 남은 자리
uv run python -m agent02.look 재고        옵션마다 남은 수
"""
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from agent import scenario

ORDERS = """SELECT o.order_id, o.ordered_on AS 주문한_날, o.status AS 상태, s.expected_on AS 도착_예정, s.delivered_on AS 받은_날, o.shipping_fee AS 낸_배송비,
                   group_concat(p.name || CASE i.option WHEN '' THEN '' ELSE '(' || i.option || ')' END || ' ' || i.quantity || '개 × ' || i.unit_price || '원', ' / ') AS 상품
            FROM orders o JOIN order_items i USING (order_id) JOIN products p USING (product_id) LEFT JOIN shipments s USING (order_id)
            WHERE o.customer_id = ? GROUP BY o.order_id ORDER BY o.ordered_on DESC"""


def show(con: sqlite3.Connection, title: str, sql: str, *values) -> None:
    found = con.execute(sql, values)
    names, rows = [c[0] for c in found.description], found.fetchall()
    print(f"\n{title}" + ("" if rows else ": 없음"))
    if rows:
        print(f"| {' | '.join(names)} |\n|{'---|' * len(names)}")
        print("\n".join(f"| {' | '.join('-' if v is None else str(v) for v in row)} |" for row in rows))


def main() -> None:
    what = sys.argv[1] if len(sys.argv) > 1 else ""
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "shop.db"
        scenario.fresh_db(db)
        with closing(sqlite3.connect(db)) as con:
            match what:
                case "":
                    tables = [name for name, in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
                    counts = [f"{t} {con.execute(f'SELECT count(*) FROM {t}').fetchone()[0]}줄" for t in tables]
                    print(f"시작 데이터의 판 {scenario.snapshot_id()} · 오늘은 2026-12-09(수)\n표: " + ", ".join(counts))
                    show(con, "고객", "SELECT * FROM customers")
                case "수거":
                    show(con, "수거할 수 있는 자리", "SELECT day, slot, free FROM pickup_slots ORDER BY day, slot")
                case "재고":
                    show(con, "재고", "SELECT p.product_id, p.name, s.option, s.free FROM stock s JOIN products p USING (product_id)")
                case _:
                    show(con, f"{what}의 주문", ORDERS, what)
                    show(con, "쿠폰", "SELECT * FROM coupons WHERE customer_id = ?", what)
                    show(con, "배송지", "SELECT a.order_id, a.address FROM addresses a JOIN orders o USING (order_id) WHERE o.customer_id = ?", what)


if __name__ == "__main__":
    main()
