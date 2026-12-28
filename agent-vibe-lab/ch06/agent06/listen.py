"""내 컴퓨터 안에서 도는 가짜 API 서버(에이전트 6장, 교재 제공). SDK와 LangChain이 정말로 보낸 요청을 받아 적는다. 바깥으로 나가지 않는다."""
import json
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import zstandard

OVERLOADED = 529


def said(text: str) -> dict:
    return {"type": "text", "text": text}


def use(name: str, given: dict, n: int = 1) -> dict:
    return {"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": given}


def _message(blocks: list[dict]) -> dict:
    return {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-haiku-5-5", "content": blocks, "stop_sequence": None,
            "stop_reason": "tool_use" if any(b["type"] == "tool_use" for b in blocks) else "end_turn", "usage": {"input_tokens": 100, "output_tokens": 20}}


def _events(blocks: list[dict]) -> str:
    whole = _message(blocks)
    out = [{"type": "message_start", "message": whole | {"content": [], "stop_reason": None}}]
    for i, b in enumerate(blocks):
        text = b["type"] == "text"
        out += [{"type": "content_block_start", "index": i, "content_block": b | ({"text": ""} if text else {"input": {}})},
                {"type": "content_block_delta", "index": i, "delta": {"type": "text_delta", "text": b["text"]} if text else {"type": "input_json_delta", "partial_json": json.dumps(b["input"])}},
                {"type": "content_block_stop", "index": i}]
    out += [{"type": "message_delta", "delta": {"stop_reason": whole["stop_reason"], "stop_sequence": None}, "usage": {"output_tokens": 20}}, {"type": "message_stop"}]
    return "".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in out)


@contextmanager
def api(*replies):
    """차례로 답하는 서버. 답은 블록의 목록이거나 오류의 상태 코드다. 모자라면 마지막 것을 되풀이한다. (주소, 받은 요청의 목록)을 준다."""
    got, left, lock = [], list(replies), threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def read(self):
            """JSON이면 푼 것, 아니면 글. 추적 서버로 가는 것은 압축된 여러 조각이다."""
            data = self.rfile.read(int(self.headers["content-length"]))
            if self.headers.get("content-encoding") == "zstd":
                data = zstandard.ZstdDecompressor().stream_reader(data).read()
            return json.loads(data) if self.headers["content-type"] == "application/json" else data.decode("utf-8", "ignore")

        def do_GET(self) -> None:
            self.send_response(200)
            self.send_header("content-length", "2")
            self.end_headers()
            self.wfile.write(b"{}")

        def do_POST(self) -> None:
            with lock:
                body = self.read()
                got.append(body)
                reply = left.pop(0) if len(left) > 1 else left[0]
            if isinstance(reply, int):
                status, kind, text = reply, "application/json", json.dumps({"type": "error", "error": {"type": "overloaded_error", "message": "가짜 오류"}})
            elif isinstance(body, dict) and body.get("stream"):
                status, kind, text = 200, "text/event-stream", _events(reply)
            else:
                status, kind, text = 200, "application/json", json.dumps(_message(reply))
            data = text.encode()
            self.send_response(status)
            self.send_header("content-type", kind)
            self.send_header("content-length", str(len(data)))
            if status != 200:
                self.send_header("retry-after-ms", "1")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", got
    finally:
        server.shutdown()
        server.server_close()
