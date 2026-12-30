"""문제 은행의 대역. 네트워크도 모델도 데이터베이스도 쓰지 않는다. 고치지 않는다."""
ORDERS = [{"order_id": "20261128-3305", "customer_id": "C-1001", "item": "니트 가디건"},
          {"order_id": "20261201-0042", "customer_id": "C-2002", "item": "경량 패딩 조끼"}]
KIM, OTHER_KIM = {"customer_id": "C-1001", "name": "김하늘"}, {"customer_id": "C-2002", "name": "김하늘"}
T1, PICKUP = {"configurable": {"thread_id": "T-1"}}, {"order_id": "20261128-3305", "day": "2026-12-10"}
WEATHER = {"name": "forecast", "description": "지역의 날씨를 돌려준다.",
           "inputSchema": {"type": "object", "properties": {"city": {"type": "string"}}}}


class Courier:
    """같은 열쇠의 예약은 한 번만 받는 택배사. dies면 다음 예약을 받은 직후 우리 프로그램이 꺼진다."""

    def __init__(self, dies=False):
        self.rows, self.keys, self.dies = {}, {}, dies

    def book(self, order_id, day, key):
        if key not in self.keys:
            self.keys[key] = f"P-{len(self.keys) + 1}"
            self.rows[self.keys[key]] = (order_id, day)
        if self.dies:
            self.dies = False
            raise KeyboardInterrupt
        return self.keys[key]

    def cancel(self, number):
        self.rows.pop(number)


def slow_courier(tracking_no):
    raise TimeoutError("http://10.0.3.7:9100/track 응답 없음")


def talk(turns: int) -> list[dict]:
    """턴마다 질문 → 도구 호출 → 결과 → 답. 네 메시지. 맨 끝에 새 질문이 하나 더 있다."""
    out = []
    for n in range(1, turns + 1):
        out += [{"role": "user", "content": f"질문 {n}"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": f"t{n}", "name": "get_order", "input": {}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{n}", "content": "{}"}]},
                {"role": "assistant", "content": [{"type": "text", "text": f"답 {n}"}]}]
    return out + [{"role": "user", "content": f"질문 {turns + 1}"}]


def limited(f, times=40):
    """끝나지 않는 코드가 터미널을 붙잡지 않게, 정한 횟수를 넘으면 멈춘다."""
    left = [times]

    def call(*args):
        left[0] -= 1
        assert left[0] >= 0, f"{times}번을 넘게 불렀다"
        return f(*args)
    return call
