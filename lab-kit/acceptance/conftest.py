"""인수 테스트가 함께 쓰는 준비물. 교재가 제공한다. 고치지 않는다.

학습자마다 코드가 다르므로 내부 이름을 바꿔 끼우지 않는다. 같은 컴퓨터 안(127.0.0.1)에 가짜 API 서버를 띄우고
SDK가 그 주소로 요청하게 한다. 그래서 여기의 테스트는 "무엇을 보냈고 무엇을 돌려주었는가"만 본다.
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]  # 저장소의 맨 위
FAKE_KEY = "fake-key-for-acceptance"


class FakeAPI:
    """정해 둔 응답을 차례로 돌려주는 가짜 Messages API. 정해 둔 것이 없으면 "가짜 답"을 돌려준다."""

    def __init__(self) -> None:
        self.requests: list[dict] = []   # 받은 요청의 본문(보낸 차례대로)
        self.headers: list[dict] = []
        self._replies: list[dict] = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self) -> None:
                body = self.rfile.read(int(self.headers.get("content-length", 0)))
                fake.requests.append(json.loads(body))
                fake.headers.append({k.lower(): v for k, v in self.headers.items()})
                reply = fake._replies.pop(0) if fake._replies else fake._message([{"type": "text", "text": "가짜 답"}])
                if reply.get("drop"):          # 답하지 않고 연결을 끊는다
                    self.close_connection = True
                    self.connection.close()
                    return
                if reply.get("hang"):          # 한참 아무것도 보내지 않는다. 그사이 클라이언트가 끊을 수 있다
                    time.sleep(reply["hang"])
                data = json.dumps(reply["body"], ensure_ascii=False).encode()
                try:
                    self.send_response(reply["status"])
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.send_header("request-id", "req_fake")
                    if reply.get("wait_ms", 1) is not None:  # SDK가 다시 시도하기 전에 기다릴 시간
                        self.send_header("retry-after-ms", str(reply.get("wait_ms", 1)))
                    for name, value in reply.get("headers", {}).items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionError):
                    self.close_connection = True  # 기다리다 지친 클라이언트가 먼저 끊었다

            def log_message(self, *args) -> None:
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self._server.server_address[1]}"
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    @staticmethod
    def _message(content: list[dict], stop_reason: str = "end_turn", usage: dict | None = None) -> dict:
        return {"status": 200, "body": {
            "id": "msg_fake", "type": "message", "role": "assistant", "model": "claude-haiku-5-5",
            "content": content, "stop_reason": stop_reason, "stop_sequence": None,
            "usage": {"input_tokens": 1000, "output_tokens": 200} if usage is None else usage}}

    def say(self, text: str | None = None, stop_reason: str = "end_turn", *, content: list[dict] | None = None,
            usage: dict | None = None) -> None:
        """다음 요청에 HTTP 200으로 답한다. 글 하나면 text, 블록을 직접 정하려면 content."""
        if content is None:
            content = [] if text is None else [{"type": "text", "text": text}]
        self._replies.append(self._message(content, stop_reason, usage))

    def fail(self, status: int, error_type: str, message: str = "가짜 오류", *, times: int = 1,
             code: str | None = None, wait_ms: int | None = 1, headers: dict[str, str] | None = None) -> None:
        """다음 요청에 오류로 답한다. SDK가 다시 시도하는 오류라면 times를 넉넉히 준다.

        code는 error.details.error_code(예: 월 지출 상한의 "enforced_spend_limit_reached").
        wait_ms는 retry-after-ms 헤더로 알려 줄 대기 시간이다. None이면 알려 주지 않는다.
        headers는 응답에 더할 헤더다(예: 다시 시도하지 말라는 {"x-should-retry": "false"}).
        """
        error = {"type": error_type, "message": message} | ({"details": {"error_code": code}} if code else {})
        body = {"type": "error", "error": error, "request_id": "req_fake"}
        self._replies += [{"status": status, "body": body, "wait_ms": wait_ms, "headers": headers or {}}] * times

    def drop(self, *, times: int = 1) -> None:
        """답하지 않고 연결을 끊는다."""
        self._replies += [{"drop": True}] * times

    def hang(self, seconds: float, text: str = "늦은 답", *, times: int = 1) -> None:
        """seconds 동안 아무것도 보내지 않다가 답한다. 그 전에 클라이언트가 끊으면 답하지 않는다."""
        self._replies += [self._message([{"type": "text", "text": text}]) | {"hang": seconds}] * times

    def reset(self) -> None:
        self.requests.clear()
        self.headers.clear()
        self._replies.clear()


@pytest.fixture(scope="session")
def _server() -> FakeAPI:
    return FakeAPI()


@pytest.fixture(autouse=True)
def api(_server, monkeypatch, tmp_path):
    """모든 인수 테스트에 저절로 적용한다: 가짜 키, 가짜 서버, 임시 폴더의 호출 기록."""
    _server.reset()
    for name in ("ANTHROPIC_AUTH_TOKEN", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                 "http_proxy", "https_proxy", "all_proxy"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.setenv("no_proxy", "*")
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_KEY)
    monkeypatch.setenv("ANTHROPIC_BASE_URL", _server.url)

    import config
    import llm

    monkeypatch.setattr(config, "LOG_PATH", tmp_path / "logs" / "calls.jsonl")
    monkeypatch.setattr(config, "LOG_TEXT", True)
    monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 1_000_000)  # 한도의 테스트는 따로 프로그램을 띄워 한다
    clear = getattr(llm.get_client, "cache_clear", lambda: None)
    clear()
    yield _server
    clear()


@pytest.fixture
def log():
    """호출 기록을 읽는 함수. log()는 기록의 목록, log.raw()는 파일의 글 그대로."""
    import config

    def read() -> list[dict]:
        return [json.loads(line) for line in read.raw().splitlines()]

    read.raw = lambda: config.LOG_PATH.read_text(encoding="utf-8") if config.LOG_PATH.exists() else ""
    return read


@pytest.fixture
def run_python(tmp_path):
    """새 파이썬 프로그램을 띄운다. run_python("코드") 또는 run_python(file="assistant.py", args=["질문"])."""
    def run(code: str = "", *, file: str | None = None, args: list[str] = (), env: dict | None = None,
            stdin: str = "") -> subprocess.CompletedProcess:
        command = [sys.executable, file, *args] if file else [sys.executable, "-c", code]
        path = os.pathsep.join(p for p in (str(ROOT), os.environ.get("PYTHONPATH", "")) if p)
        full = os.environ | {"PYTHONPATH": path, "PYTHONUTF8": "1", "LAB_ACCEPTANCE_TMP": str(tmp_path)} | (env or {})
        return subprocess.run(command, cwd=ROOT, env=full, input=stdin, capture_output=True, text=True,
                              encoding="utf-8", timeout=60)
    return run
