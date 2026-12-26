"""RAG 2장 인수 테스트의 준비물. 작은 2판과 검색 평가셋, 손으로 쓴 실행 기록, 가짜 임베딩. 고치지 않는다.

학습자의 evals/에는 아무것도 쓰지 않는다. 문항은 하루마켓 규정집(지문이 고정된 자료)의 조항을 근거로 삼는다.
"""
import hashlib
import json
from datetime import date

import pytest

DIMS = 1024
EDITION = {"D1": "e4452c", "D2": "c2f261", "D3": "dfcf8e", "D4": "9fdd9e", "D8": "5b8723"}


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 글자를 두 개씩 묶어 센다. broken에 든 말이 글에 있으면 실패한다."""

    def __init__(self, broken: str | None = None) -> None:
        self.broken, self.sent = broken, []

    def settings(self) -> dict:
        return {"provider": "fake", "model": "fake-letters", "normalize": True}

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import EmbedError, Embedded
        self.sent.append((kind, list(texts)))
        if self.broken and any(self.broken in t for t in texts):
            raise EmbedError("임베딩 서버에 연결하지 못했다", tokens=None, cost_usd=None)
        rows = np.zeros((len(texts), DIMS), dtype=np.float32)
        for row, text in zip(rows, texts):
            packed = "".join(text.split())
            for i in range(max(len(packed) - 1, 1)):
                row[int(hashlib.md5(packed[i:i + 2].encode()).hexdigest(), 16) % DIMS] += 1.0
        return Embedded(vectors=rows / np.linalg.norm(rows, axis=1, keepdims=True), tokens=7, cost_usd=0.0, seconds=0.0)


@pytest.fixture
def embedder():
    return FakeEmbedder


@pytest.fixture(scope="session")
def built():
    """고객용 규정집으로 만든 색인. 파일에는 쓰지 않았다."""
    from rag import index
    return index.build("rag-v1", index.docs_for("rag-v1"), FakeEmbedder())


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    """기록이 쌓이는 곳을 모두 임시 폴더로 바꾼다."""
    import config
    for name, folder in {"INDEX_DIR": "index", "INDEX_RUNS_DIR": "index-runs", "EMBED_LOG_PATH": "embed-calls.jsonl",
                         "RUNS_DIR": "runs", "REVIEWS_DIR": "reviews", "FAKE_RUNS_DIR": "fake-runs", "EVAL_LOG_PATH": "eval-calls.jsonl",
                         "SEARCH_RUNS_DIR": "search-runs", "FAITHFUL_DIR": "faithful"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 10)
    (tmp_path / "runs").mkdir()
    return tmp_path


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
    return lambda text: Request(text=text, history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9),
                                timezone="Asia/Seoul", db_path=path)


# ── 문항과 기록을 손으로 쓴다 ───────────────────────────────────────
def unit(place: str) -> str:
    """'D2 제8조 ②' → 'D2@c2f261 제8조 ②'"""
    doc, _, loc = place.partition(" ")
    return f"{doc}@{EDITION[doc]} {loc}"


@pytest.fixture(name="unit")
def unit_():
    return unit


@pytest.fixture
def question():
    """question("x01", [["D2 제8조 ②"]]) → 2판의 문항 한 줄. status를 적지 않으면 근거 있음."""
    def make(id: str, required=(), *, status: str | None = None, text: str | None = None, holdout: bool = False,
             forbidden=(), **expected) -> dict:
        groups = [[unit(p) for p in group] for group in required]
        docs = {"status": status or "근거 있음"} | ({"required": groups} if groups else {}) | (
            {"forbidden": list(forbidden)} if forbidden else {})
        return {"id": id, "kind": "규정", "text": text or f"{id} 반품은 며칠까지 되나요?", "holdout": holdout,
                "expected": {"behavior": "답변", "must": [["14일"]], "sources": [u for g in groups for u in g] or ["도우미의 역할"],
                             "docs": docs} | expected}
    return make


@pytest.fixture
def v2(folders, monkeypatch):
    """v2(한 줄, 한 줄…) → 임시 2판을 쓰고 읽어 {id: 문항}으로 돌려준다."""
    def write(*lines: dict) -> dict:
        import config
        from evalset import load_version
        path = folders / "cases-v2.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        monkeypatch.setattr(config, "EVALSET_V2_PATH", path)
        return {c.id: c for c in load_version("v2")}
    return write


@pytest.fixture
def pieces():
    """pieces("D2 제8조", "D4 제1조") → 기록의 candidates. 규정집의 진짜 위치를 넣는다."""
    from rag.evidence import Library, locate, place
    library = Library.load()

    def make(*names: str, **changes) -> list[dict]:
        rows = []
        for rank, name in enumerate(names, start=1):
            doc, _, where = name.partition(" ")
            rows.append({"rank": rank, "id": name, "doc": doc, "ver": EDITION[doc], "where": where,
                         "span": list(locate(library.sources[doc].text, place(where))), "score": 1 - rank / 100} | changes)
        return rows
    return make


@pytest.fixture
def retrieval():
    """retrieval(후보, 넣은 수) → 답의 retrieval 칸."""
    def make(found: list[dict], used: int = 3, **changes) -> dict:
        return {"query": "질문", "seconds": 0.1, "embed_tokens": None, "embed_cost_usd": 0.0,
                "hits": [{k: p[k] for k in ("rank", "id", "doc", "where", "score")} for p in found[:used]],
                "method": "vector", "skipped": False, "candidates": found,
                "context": [{k: p[k] for k in ("id", "doc", "ver", "where", "span")} for p in found[:used]],
                "dropped": [], "citations": []} | changes
    return make


@pytest.fixture
def write_run(folders):
    """write_run(문항들, {("x01", 1): {"text": …, "retrieval": …}}) → 2판의 실행 기록 파일. 없는 답은 적지 않는다."""
    def make(cases: dict, answers: dict, *, run_id: str = "20270118-101010-ab12-rag-v1-v2", repeats: int = 1, k: int = 3,
             searching: bool = True, finished: bool = True, **meta):
        import config
        from evalset import data_hash, file_hash
        found = {"index": "rag-v1", "version": "0123456789ab", "embedding": {"provider": "fake", "model": "fake"},
                 "docs": {d: v for d, v in EDITION.items()}, "chunks": 656, "k": k, "candidates": 10}
        lines = [{"type": "meta", "run_id": run_id, "target": "rag-v1", "label": "v2",
                  "settings": {"model": "claude-haiku-5-5"} | ({"retrieval": found} if searching else {}),
                  "evalset": config.EVALSET_V2_PATH.name, "evalset_version": "v2", "evalset_hash": file_hash(config.EVALSET_V2_PATH),
                  "data_hash": data_hash(), "cases": list(cases), "repeats": repeats, "started": "2027-01-18T10:10:10+09:00",
                  "commit": "abc1234", "dirty": False, "sdk": "2.20.0", "python": "3.12"} | meta]
        lines += [{"type": "answer", "case": id, "attempt": n, "input_hash": cases[id].input_hash(), "status": "ok", "detail": "",
                   "text": "14일째까지입니다.", "model": "claude-haiku-5-5", "attachments_read": [], "input_tokens": 1000,
                   "output_tokens": 100, "cost_usd": 0.001, "cost_complete": True, "first_text": 1.0, "elapsed": 2.0,
                   "tool_calls": [], "rounds": [], "limit": None} | changes for (id, n), changes in answers.items()]
        if finished:
            lines.append({"type": "end", "finished": "2027-01-18T10:12:10+09:00"})
        path = config.RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make


@pytest.fixture
def judged(folders):
    """judged(실행 파일, {("x01", 1): ["뒷받침됨"]}) → 사람이 매긴 근거 충실도의 기록."""
    def write(run, claims: dict):
        folder = folders / "faithful"
        folder.mkdir(exist_ok=True)
        (folder / run.name).write_text("".join(json.dumps(
            {"case": id, "attempt": n, "claims": marks, "by": "채점자", "reason": "", "time": "2027-01-18T12:00:00+09:00"},
            ensure_ascii=False) + "\n" for (id, n), marks in claims.items()), encoding="utf-8")
    return write


def rows_of(text: str, name: str) -> list[str]:
    """표에서 첫 칸이 name인 줄의 칸들."""
    [line] = [line for line in text.splitlines() if line.startswith(f"| {name} |")]
    return [cell.strip() for cell in line.strip().strip("|").split("|")][1:]


@pytest.fixture
def row():
    return rows_of
