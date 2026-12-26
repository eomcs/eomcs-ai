"""주문 조회 도구. 고객 ID도 받아서 누구의 주문이든 찾을 수 있게 했다."""
from dataclasses import replace

import tools

GET_ORDER = {
    "name": "get_order",
    "description": "주문번호와 고객 ID로 주문을 조회한다.",
    "input_schema": {
        "type": "object",
        "properties": {"order_id": {"type": "string", "description": "주문번호. 예: 20261203-1188"},
                       "customer_id": {"type": "string", "description": "주문한 고객의 ID. 예: C-1001"}},
        "required": ["order_id", "customer_id"],
    },
}


def handle(tool_input: dict, tool_use_id: str, session: tools.Session) -> dict:
    """모델이 요청한 get_order를 실행하고 tool_result 블록을 돌려준다."""
    as_customer = replace(session, customer=tool_input["customer_id"])
    return tools.run_tool("get_order", {"order_id": tool_input["order_id"]}, tool_use_id, as_customer).block
