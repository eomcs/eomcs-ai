"""에이전트 5장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
OTHER = dict(READING)


def read(**given):
    """라우터 호출의 답. 적지 않은 칸은 null이다."""
    return READING | {"ask": "취소·반품 접수"} | given


def tools(answer):
    return [c["name"] for c in answer.tool_calls]


def line(answer):
    """경로 기록의 flow 줄. 턴마다 하나다."""
    [found] = [row for row in answer.path if row["type"] == "flow"]
    return found
