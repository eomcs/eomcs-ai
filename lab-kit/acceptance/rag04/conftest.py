"""RAG 4장 인수 테스트의 준비물. 가짜 임베딩과 가짜 임베딩 서버로 돌린다. 글은 교재의 정제본(clean-ref)이다. 고치지 않는다.

학습자의 index/, cache/, evals/에는 아무것도 쓰지 않는다.
"""
import json
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

DIMS = 64
SOME = {"D2", "D5", "E11", "F04", "N19", "N22", "N23", "P12", "P27", "P29"}      # N22와 N23, P27과 P29에는 같은 글이 있다


def letters(text: str) -> list[float]:
    """글자를 두 개씩 묶어 센 벡터. 길이를 맞추지 않은 채로 준다."""
    row, packed = [0.0] * DIMS, "".join(text.split())
    for i in range(max(len(packed) - 1, 1)):
        row[zlib.crc32(packed[i:i + 2].encode()) % DIMS] += 1.0
    return row


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 질문용과 문서용의 벡터가 다르다. 받은 글을 sent에 남기고, fail_at번째 부름에서 실패한다."""

    def __init__(self, model: str = "fake-letters", *, fail_at: int | None = None, provider: str = "fake", **more) -> None:
        self.model, self.fail_at, self.provider, self.more, self.sent = model, fail_at, provider, more, []

    def settings(self) -> dict:
        return {"provider": self.provider, "model": self.model, "normalize": True} | self.more

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import EmbedError, Embedded
        self.sent.append((kind, list(texts)))
        if len(self.sent) == self.fail_at:
            raise EmbedError("가짜로 끊김", tokens=0, cost_usd=0.0)
        rows = np.array([letters(f"{self.model}{kind} " * 3 + t) for t in texts], dtype=np.float32)
        return Embedded(rows / np.linalg.norm(rows, axis=1, keepdims=True), len(texts), 0.001 * len(texts), 0.0)


@pytest.fixture
def embedder():
    return FakeEmbedder


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"INDEX_DIR": "index", "INDEX_RUNS_DIR": "index-runs", "EMBED_LOG_PATH": "embed-calls.jsonl",
                         "RUNS_DIR": "runs", "FAKE_RUNS_DIR": "fake-runs", "SEARCH_RUNS_DIR": "search-runs",
                         "EMBED_CACHE_PATH": "cache/embeddings.sqlite"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder, raising=False)     # 캐시의 자리는 둘째 커밋에서 생긴다
    monkeypatch.setattr(config, "CLEAN_EDITION", "clean-ref")
    monkeypatch.setattr(config, "SEARCHSET_PATH", config.HERE / "evals" / "search-v1.jsonl")
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 10)
    monkeypatch.setattr(config, "EMBED_BATCH", 32)
    return tmp_path


@pytest.fixture(scope="session")
def docs():
    """문서 ID → 등록부의 Doc."""
    import config
    from rag import registry
    found, _ = registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])
    return {d.id: d for d in found}


@pytest.fixture
def some(docs):
    return [docs[id] for id in sorted(SOME)]


class EmbedServer:
    """가짜 임베딩 서버. ollama에는 embeddings로, 나머지에는 data로 답한다."""

    def __init__(self) -> None:
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:
                body = json.loads(self.rfile.read(int(self.headers["content-length"])))
                fake.requests.append(body)
                rows = [letters(t) for t in body["input"]]
                reply = {"embeddings": rows, "prompt_eval_count": 10 * len(rows)} if self.path == "/ollama" else {
                    "data": [{"index": i, "embedding": row} for i, row in enumerate(rows)], "usage": {"total_tokens": 10 * len(rows)}}
                data = json.dumps(reply).encode()
                self.send_response(200)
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
def command(monkeypatch, capsys):
    """command("rag.index", "rag-v4", "--plan") → (끝난 값, 화면의 글). 이 프로세스 안에서 돌린다."""
    import runpy
    import sys

    def run(module: str, *args: str):
        monkeypatch.setattr(sys, "argv", [module, *args])
        monkeypatch.delitem(sys.modules, module, raising=False)
        capsys.readouterr()
        code = 0
        try:
            runpy.run_module(module, run_name="__main__")
        except SystemExit as e:
            code = e.code
        out = capsys.readouterr()
        failed = code if isinstance(code, int) else 1
        return failed or 0, out.out + out.err + (code if isinstance(code, str) else "")
    return run


@pytest.fixture
def write_search(folders):
    """write_search("bge", {"s065": [후보…]}) → 임베딩의 이름만 다른 검색 실행 기록 파일."""
    def make(model: str, found: dict, *, searchset_hash: str | None = None, waits=(0.1,), version: str = "0123456789ab", **settings):
        import config
        from evalset import file_hash
        config.SEARCH_RUNS_DIR.mkdir(exist_ok=True)
        run_id = f"20270201-1010{len(list(config.SEARCH_RUNS_DIR.glob('*'))):02d}-ab12-rag-v4-search"
        retrieval = {"index": "rag-v4", "version": version, "embedding": {"provider": "fake", "model": model}, "docs": {"P27": "99a94294ca0d"},
                     "chunks": 10, "k": 3, "candidates": 10, "text_edition": "clean-ref", "splitter": "structure-v1"} | settings
        lines = [{"type": "meta", "run_id": run_id, "target": "rag-v4", "searchset": config.SEARCHSET_PATH.name,
                  "searchset_hash": searchset_hash or file_hash(config.SEARCHSET_PATH), "cases": list(found), "repeats": 1,
                  "settings": {"retrieval": retrieval}, "started": "2027-02-01T10:10:10+09:00", "commit": "abc1234", "dirty": False}]
        lines += [{"type": "answer", "case": id, "attempt": 1, "status": "ok",
                   "retrieval": {"query": "질문", "error": None, "seconds": waits[i % len(waits)], "embed_tokens": None, "embed_cost_usd": 0.0,
                                 "method": "vector", "skipped": False, "candidates": pieces, "context": [], "dropped": [], "citations": []}}
                  for i, (id, pieces) in enumerate(found.items())]
        lines.append({"type": "end", "finished": "2027-02-01T10:12:10+09:00"})
        path = config.SEARCH_RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make
