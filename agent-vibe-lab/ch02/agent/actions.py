"""행동과 도구 이름(에이전트 2장, 교재 제공). 시나리오는 도구 이름이 아니라 행동을 적는다.

3장에서 request_refund를 둘로 나누어도 시나리오는 고치지 않는다. 여기에 새 도구의 이름을 더한다. 옛 이름은 지우지 않는다. 옛 기록도 채점해야 한다.
"""
ACTIONS: dict[str, set[str]] = {
    "주문 확인": {"get_order", "list_orders", "calc_refund"},
    "환불 접수": {"request_refund"},          # 주문 취소와 반품. 어느 쪽이었는지는 저장된 줄의 how가 말한다
    "문서 찾기": {"search_docs"},
    # 아래는 아직 도구가 없다. 3장에서 채운다
    "수거 예약": set(), "재고 확인": set(), "교환 접수": set(), "배송지 변경": set(), "쿠폰 조회": set(),
    "택배 추적": set(), "상담원 이관": set(), "정산 조회": set(),
}


def missing(needs: list[str], tools: list[str]) -> list[str]:
    """이 도구들로는 할 수 없는 행동."""
    return [name for name in needs if not ACTIONS[name] & set(tools)]
