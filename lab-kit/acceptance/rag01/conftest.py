"""RAG 1장 인수 테스트의 준비물. 가짜 임베딩, 가짜 임베딩 서버, 작은 문서 묶음, 가짜 API에 묻는 rag-v1. 고치지 않는다."""
import hashlib
import json
import threading
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace

import pytest

DIMS = 1024


def letters(text: str) -> list[float]:
    """글자를 두 개씩 묶어 센 벡터. 같은 글자가 많이 겹치면 가깝다. 길이를 맞추지 않은 채로 준다."""
    row, packed = [0.0] * DIMS, "".join(text.split())
    for i in range(max(len(packed) - 1, 1)):
        row[int(hashlib.md5(packed[i:i + 2].encode()).hexdigest(), 16) % DIMS] += 1.0
    return row


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 받은 글과 kind를 sent에 남긴다. cost와 tokens는 정한 대로 돌려준다."""

    def __init__(self, model: str = "fake-letters", tokens: int | None = 7, cost_usd: float | None = 0.0,
                 seconds: float = 0.0) -> None:
        self.model, self.tokens, self.cost_usd, self.seconds, self.sent = model, tokens, cost_usd, seconds, []

    def settings(self) -> dict:
        return {"provider": "fake", "model": self.model, "normalize": True}

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import Embedded
        self.sent.append((kind, list(texts)))
        rows = np.array([letters(t) for t in texts], dtype=np.float32)
        return Embedded(vectors=rows / np.linalg.norm(rows, axis=1, keepdims=True), tokens=self.tokens,
                        cost_usd=self.cost_usd, seconds=self.seconds)


@pytest.fixture
def embedder():
    return FakeEmbedder


@pytest.fixture(autouse=True)
def rag_folders(monkeypatch, tmp_path):
    """색인과 기록은 임시 폴더에 둔다. 학습자의 index/와 evals/에는 아무것도 쓰지 않는다."""
    import config
    monkeypatch.setattr(config, "INDEX_DIR", tmp_path / "index")
    monkeypatch.setattr(config, "INDEX_RUNS_DIR", tmp_path / "index-runs")
    monkeypatch.setattr(config, "EMBED_LOG_PATH", tmp_path / "embed-calls.jsonl")
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    return tmp_path


@pytest.fixture(scope="session")
def built():
    """고객용 규정집으로 만든 색인. 파일에는 쓰지 않았다."""
    from rag import index
    return index.build("rag-v1", index.docs_for("rag-v1"), FakeEmbedder())


@pytest.fixture
def docs_in(tmp_path):
    """docs_in("이름.md", "글") → 임시 문서 창고에 파일을 만들고 그 폴더를 돌려준다."""
    root = tmp_path / "warehouse"

    def write(name: str, text: str):
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return root
    return write


class EmbedServer:
    """가짜 임베딩 서버. ollama에는 embeddings로, 나머지에는 data로 답한다. 정해 둔 답이 있으면 그것부터 쓴다."""

    def __init__(self) -> None:
        self.requests, self.keys, self.replies = [], [], []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                fake.requests.append(body)
                fake.keys.append(self.headers.get("authorization"))
                status, reply = fake.replies.pop(0) if fake.replies else (200, None)
                if callable(reply):
                    reply = reply(body)
                if reply is None:
                    rows = [letters(t) for t in body["input"]]
                    # data는 일부러 거꾸로 보낸다. index로 줄 세워야 한다
                    reply = {"embeddings": rows, "prompt_eval_count": 10 * len(rows)} if self.path == "/ollama" else {
                        "data": [{"index": i, "embedding": row} for i, row in enumerate(rows)][::-1],
                        "usage": {"total_tokens": 10 * len(rows)}}
                data = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
                self.send_response(status)
                self.send_header("content-length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args) -> None:
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()


@pytest.fixture
def embed_server(monkeypatch):
    """모든 임베딩 경로를 가짜 서버로 돌린다. 키도 가짜다."""
    import config
    server = EmbedServer()
    monkeypatch.setattr(config, "EMBED_URLS", {n: f"{server.url}/{n}" for n in ("ollama", "voyage", "openai")})
    monkeypatch.setattr(config, "EMBED_PRICES", {"priced": 0.10})
    monkeypatch.setenv("VOYAGE_API_KEY", "fake-voyage-key")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key")
    yield server
    server.server.shutdown()
    server.server.server_close()


@pytest.fixture
def make(monkeypatch):
    """make("voyage", "priced") → config를 그렇게 바꾸고 make_embedder()로 만든 임베딩."""
    def of(provider: str, model: str):
        import config
        from rag.embedding import make_embedder
        monkeypatch.setattr(config, "EMBED_PROVIDER", provider)
        monkeypatch.setattr(config, "EMBED_MODEL", model)
        return make_embedder()
    return of


@pytest.fixture
def rag(built):
    """rag(임베딩) → 가짜 API에 묻는 rag-v1."""
    def of(embedding=None):
        from rag.search import VectorSearch
        from rag.target import RagAssistant
        return RagAssistant(VectorSearch(built, embedding or FakeEmbedder()))
    return of


@pytest.fixture
def asking(tmp_path):
    """asking("질문") → 실행기가 넘기는 것과 같은 모양의 Request."""
    import shop
    from targets import Request
    path = tmp_path / "order-shop.db"
    shop.reset_db(path)

    def of(text: str, history=()):
        turns = [SimpleNamespace(customer=c, assistant=a) for c, a in history]
        return Request(text=text, history=turns, attachments=[], customer="C-1001", today=date(2026, 12, 9),
                       timezone="Asia/Seoul", db_path=path)
    return of
