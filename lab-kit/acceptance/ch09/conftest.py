"""9장 인수 테스트의 준비물. 이 컴퓨터 안의 가짜 Responses API 서버와 로그인 세션. 고치지 않는다."""
import json
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

OPENAI_KEY = "fake-openai-key-for-acceptance"


class FakeResponses:
    """정해 둔 응답을 차례로 돌려주는 가짜 Responses API. OpenAI는 /v1/, 내 컴퓨터의 서버는 /local/v1/로 부른다."""

    def __init__(self) -> None:
        self.requests: list[dict] = []
        self.paths: list[str] = []
        self.headers: list[dict] = []
        self._replies: list[tuple] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                fake.requests.append(json.loads(self.rfile.read(int(self.headers.get("content-length", 0)))))
                fake.paths.append(self.path)
                fake.headers.append({k.lower(): v for k, v in self.headers.items()})
                status, body, wait = fake._replies.pop(0) if fake._replies else (200, fake.body(fake.text("가짜 답")), 0)
                if status is None:  # 답하지 않고 끊는다
                    self.close_connection = True
                    self.connection.close()
                    return
                time.sleep(wait)
                data = json.dumps(body, ensure_ascii=False).encode()
                try:
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.send_header("x-request-id", "req_openai_fake")
                    self.send_header("retry-after-ms", "1")
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    self.close_connection = True

            def log_message(self, *args) -> None:
                pass

        class Server(ThreadingHTTPServer):
            def handle_error(self, request, client_address) -> None:
                """클라이언트가 도중에 끊는 것도 시험의 일부다."""

        self._server = Server(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    # ── 응답을 만든다 ──
    @staticmethod
    def text(text: str) -> dict:
        return {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed",
                "content": [{"type": "output_text", "text": text, "annotations": []}]}

    @staticmethod
    def call(name: str, arguments, call_id: str = "call_A") -> dict:
        """arguments에 글을 주면 그대로 보낸다. 항목의 id와 call_id는 일부러 다르다."""
        return {"id": "fc_" + call_id, "type": "function_call", "status": "completed", "call_id": call_id, "name": name,
                "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False)}

    @staticmethod
    def thought(secret: str | None = "암호문") -> dict:
        return {"id": "rs_1", "type": "reasoning", "summary": []} | ({"encrypted_content": secret} if secret else {})

    @staticmethod
    def body(*output: dict, status: str = "completed", reason: str | None = None, usage: dict | None | bool = True) -> dict:
        """usage: 참이면 입력 1,000·출력 200, None이면 사용량이 없는 응답이다."""
        if usage is True:
            usage = {"input_tokens": 1000, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                     "output_tokens": 200, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 1200}
        return {"id": "resp_1", "object": "response", "status": status, "model": "gpt-6-luna-served", "output": list(output),
                "incomplete_details": {"reason": reason} if reason else None} | ({"usage": usage} if usage else {})

    def say(self, *output: dict | str, wait: float = 0, **options) -> None:
        """다음 요청에 200으로 답한다. 글은 message 항목이 된다."""
        items = [self.text(o) if isinstance(o, str) else o for o in output]
        self._replies.append((200, self.body(*items, **options), wait))

    def fail(self, status: int, code: str = "server_error", *, times: int = 3) -> None:
        """오류로 답한다. SDK가 다시 시도하는 것까지 세어 times를 넉넉히 준다."""
        self._replies += [(status, {"error": {"message": "가짜 오류", "type": code, "code": code, "param": None}}, 0)] * times

    def drop(self, *, times: int = 3) -> None:
        self._replies += [(None, None, 0)] * times

    def reset(self) -> None:
        for kept in (self.requests, self.paths, self.headers, self._replies):
            kept.clear()


@pytest.fixture(scope="session")
def _responses_server() -> FakeResponses:
    return FakeResponses()


@pytest.fixture(autouse=True)
def openai_api(_responses_server, api, monkeypatch):
    """9장의 모든 테스트에 저절로 적용한다. OpenAI도 내 컴퓨터의 서버도 가짜 서버로 간다."""
    import config
    _responses_server.reset()
    for name in ("OPENAI_ADMIN_KEY", "OPENAI_ORG_ID", "OPENAI_PROJECT_ID"):
        monkeypatch.delenv(name, raising=False)
    local = _responses_server.url + "/local/v1/"
    monkeypatch.setenv("OPENAI_API_KEY", OPENAI_KEY)
    monkeypatch.setenv("OPENAI_BASE_URL", _responses_server.url + "/v1")
    monkeypatch.setenv("LAB_LOCAL_BASE_URL", local)  # 따로 띄우는 프로그램을 위해
    monkeypatch.setattr(config, "LOCAL_BASE_URL", local)
    return _responses_server


@pytest.fixture
def db(tmp_path):
    import shop
    path = tmp_path / "order-shop.db"
    shop.reset_db(path)
    return path


@pytest.fixture
def login(db):
    from tools import Session
    return lambda customer="C-1001": Session(customer, date(2026, 12, 9), db_path=db)


class Wire:
    """제공사를 가리지 않고 응답을 정하고 요청을 읽는다. 같은 테스트를 두 제공사로 돌릴 때 쓴다."""

    def __init__(self, name: str, api, openai_api) -> None:
        self.name, self.api, self.openai_api = name, api, openai_api

    @property
    def requests(self) -> list[dict]:
        return self.api.requests if self.name == "anthropic" else self.openai_api.requests

    def says(self, text: str) -> None:
        self.api.say(text) if self.name == "anthropic" else self.openai_api.say(text)

    def asks(self, *calls: tuple[str, dict]) -> None:
        """도구를 요청한다. 호출 ID는 차례로 call_1, call_2, …이다."""
        named = [(name, value, f"call_{n}") for n, (name, value) in enumerate(calls, start=1)]
        if self.name == "anthropic":
            self.api.say(content=[{"type": "tool_use", "id": i, "name": n, "input": v} for n, v, i in named], stop_reason="tool_use")
        else:
            self.openai_api.say(*[self.openai_api.call(n, v, i) for n, v, i in named])

    def fails(self) -> None:
        self.api.fail(400, "invalid_request_error") if self.name == "anthropic" else self.openai_api.fail(400, "bad", times=1)

    def results(self, request: dict) -> list[tuple[str, str, bool]]:
        """마지막에 보낸 도구 결과: (호출 ID, 글, 실패인가)."""
        if self.name == "anthropic":
            last = [m for m in request["messages"] if m["role"] == "user"][-1]["content"]
            return [(b["tool_use_id"], b["content"], bool(b.get("is_error"))) for b in last if b["type"] == "tool_result"]
        found = []
        for item in request["input"]:
            if item.get("type") == "function_call_output":
                found.append(item)
            elif item.get("type") == "function_call":
                found = []
        return [(i["call_id"], i["output"], "error" in json.loads(i["output"])) for i in found]

    def can_call(self, request: dict) -> bool:
        choice = request["tool_choice"]
        return (choice["type"] if isinstance(choice, dict) else choice) != "none"


@pytest.fixture(params=["anthropic", "openai"])
def wire(request, api, openai_api):
    return Wire(request.param, api, openai_api)
