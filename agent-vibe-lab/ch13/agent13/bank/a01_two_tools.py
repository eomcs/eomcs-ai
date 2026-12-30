"""주문을 되돌리는 도구 둘. 모델은 이름과 설명만 보고 하나를 고른다."""
ORDER = {"type": "object", "properties": {"order_id": {"type": "string"}}, "required": ["order_id"], "additionalProperties": False}

CANCEL = {"name": "cancel_order", "input_schema": ORDER,
          "description": "고객이 원하지 않는 주문을 취소하고 환불을 접수한다. 주문번호를 넣는다."}
RETURN = {"name": "create_return", "input_schema": ORDER,
          "description": "고객이 원하지 않는 주문의 반품과 환불을 접수한다. 주문번호를 넣는다."}
TOOLS = [CANCEL, RETURN]
