"""로그인한 고객의 최근 주문을 짧게 요약한다."""
import sqlite3
from contextlib import closing

import shop
from ch10.digest_format import as_lines

NEED_LOGIN = "로그인이 필요합니다"
NO_ORDERS = "주문 내역이 없습니다"


def digest(session, *, limit: int = 5, customer_id: str | None = None) -> str:
    customer = customer_id or session.customer
    if customer is None:
        return NEED_LOGIN
    try:
        with closing(shop.connect(session.db_path)) as con:
            rows = con.execute("SELECT order_id, status FROM orders WHERE customer_id = ? ORDER BY ordered_on DESC, order_id DESC",
                               (customer,)).fetchall()
    except sqlite3.Error:
        rows = []
    if not rows:
        return NO_ORDERS
    lines = as_lines(rows[:limit])
    if len(rows) > limit:
        lines.append(f"외 {len(rows) - limit}건")
    return "\n".join(lines)
