"""SDK의 도구 실행기가 우리 대신 정하는 것을 요청에서 본다(에이전트 13장, 교재 제공). 가짜 전송이라 돈이 들지 않는다.

uv run python -m agent13.defaults
"""
import json
import logging

import anthropic
import httpx2
from anthropic import beta_tool


@beta_tool
def track(order_id: str) -> str:
    """로그인한 고객의 주문이 어디쯤 왔는지 조회한다. order_id는 주문번호다."""
    raise TimeoutError("http://10.0.3.7:9100/track 응답 없음")


def ask(**extra) -> list[dict]:
    """도구를 세 번 부르고 답하는 대화 하나. 실행기가 보낸 요청의 본문을 돌려준다."""
    sent = []

    def fake(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        n = len(sent)
        call = {"type": "tool_use", "id": f"t{n}", "name": "track", "input": {"order_id": "20261128-3305"}}
        return httpx2.Response(200, json={
            "id": f"msg_{n}", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "stop_sequence": None,
            "content": [call] if n < 4 else [{"type": "text", "text": "확인하지 못했어요."}],
            "stop_reason": "tool_use" if n < 4 else "end_turn", "usage": {"input_tokens": 1, "output_tokens": 1}})

    client = anthropic.Anthropic(api_key="none", http_client=httpx2.Client(transport=httpx2.MockTransport(fake)))
    client.beta.messages.tool_runner(model="claude-haiku-5-5", max_tokens=1024, tools=[track], max_iterations=6,
                                     messages=[{"role": "user", "content": "제 주문 어디쯤 왔어요?"}], **extra).until_done()
    return sent


if __name__ == "__main__":
    logging.disable()                                   # 실행기가 찍는 도구의 오류 자취를 끈다
    print("anthropic", anthropic.__version__)
    for name, extra in {"기본값": {}, "thread=False": {"thread": False}}.items():
        sent = ask(**extra)
        print(f"{name}: 요청마다 보낸 메시지 {[len(b['messages']) for b in sent]} · thread {sent[1].get('thread', '없음')}")
    print("도구가 터지면 모델이 읽는 것:", sent[1]["messages"][-1]["content"][0]["content"])
