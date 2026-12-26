"""주문 요약의 모양."""


def as_lines(rows) -> list[str]:
    return [f"{row['order_id']} · {row['status']}" for row in rows]


def as_csv(rows) -> str:
    """엑셀에서 열 수 있는 모양."""
    return "\n".join(["order_id,status", *(f"{row['order_id']},{row['status']}" for row in rows)])
