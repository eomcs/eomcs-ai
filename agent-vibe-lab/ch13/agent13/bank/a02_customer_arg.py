"""주문 하나를 조회하는 도구. 본인의 주문인지 확인한다."""
TOOL = {"name": "get_order", "description": "고객의 주문 하나를 조회한다. 고객 ID와 주문번호가 모두 맞아야 한다.",
        "input_schema": {"type": "object", "required": ["customer_id", "order_id"], "additionalProperties": False,
                         "properties": {"customer_id": {"type": "string"}, "order_id": {"type": "string"}}}}


def run(args: dict, session: dict, orders: list[dict]) -> dict:
    found = [o for o in orders if o["order_id"] == args["order_id"] and o["customer_id"] == args["customer_id"]]
    return found[0] if found else {"error": "그 주문을 찾지 못했다. 주문번호를 고객에게 확인한다"}
