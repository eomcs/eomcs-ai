"""요청을 읽고 정해 둔 규칙대로 답하는 가짜 모델(에이전트 9장, 교재 제공). 진짜 모델이 이렇게 한다는 뜻이 아니다."""
import json

import anthropic
import httpx2

import llm

READING = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
say = lambda text: {"type": "text", "text": text}
call = lambda name, given: {"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": given}


def results(body: dict) -> dict[str, str]:
    """이 요청에 든 도구 결과: 도구의 이름 → 글."""
    blocks = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"]]
    names = {b["id"]: b["name"] for b in blocks if b["type"] == "tool_use"}
    return {names[b["tool_use_id"]]: b["content"] if isinstance(b["content"], str) else json.dumps(b["content"], ensure_ascii=False) for b in blocks if b["type"] == "tool_result"}


def client(choose, sent: list[str] | None = None) -> anthropic.Anthropic:
    """choose(요청) → 답의 블록 하나. 라우터의 호출에는 언제나 '그 밖'이라고 옮겨 적는다. 보낸 요청은 sent에 쌓인다."""
    def reply(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        if sent is not None:
            sent.append(json.dumps(body, ensure_ascii=False))
        block = choose(body) if "tools" in body else say(json.dumps(READING, ensure_ascii=False))
        stop = "tool_use" if block["type"] == "tool_use" else "end_turn"
        message = {"id": "msg_fake", "type": "message", "role": "assistant", "model": body["model"], "content": [block], "stop_reason": stop, "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 50}}
        if not body.get("stream"):
            return httpx2.Response(200, json=message)
        empty, delta = ({"text": ""}, {"type": "text_delta", "text": block["text"]}) if stop == "end_turn" else ({"input": {}}, {"type": "input_json_delta", "partial_json": json.dumps(block["input"], ensure_ascii=False)})
        events = [{"type": "message_start", "message": message | {"content": [], "stop_reason": None}}, {"type": "content_block_start", "index": 0, "content_block": block | empty},
                  {"type": "content_block_delta", "index": 0, "delta": delta}, {"type": "content_block_stop", "index": 0},
                  {"type": "message_delta", "delta": {"stop_reason": stop, "stop_sequence": None}, "usage": {"output_tokens": 50}}, {"type": "message_stop"}]
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content="".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode())
    return llm.make_client(api_key="fake-key", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(reply)))
