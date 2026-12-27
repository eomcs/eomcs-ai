"""RAG 3장 인수 테스트의 준비물. 문서 창고의 진짜 문서로 불러오기와 정제를 시험하고, 색인은 가짜 임베딩으로 만든다. 고치지 않는다.

학습자의 data/prepared/와 evals/에는 아무것도 쓰지 않는다.
"""
import hashlib
import json

import pytest

DIMS = 256
SOME = {"D2", "D4", "D5", "E11", "F04", "N19", "N27", "P12", "P27", "P29", "P36"}   # 색인 시험에 쓰는 고객용 문서


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 글자를 두 개씩 묶어 센다."""

    def settings(self) -> dict:
        return {"provider": "fake", "model": "fake-letters", "normalize": True}

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import Embedded
        rows = np.zeros((len(texts), DIMS), dtype=np.float32)
        for row, text in zip(rows, texts):
            packed = "".join(text.split())
            for i in range(max(len(packed) - 1, 1)):
                row[int(hashlib.md5(packed[i:i + 2].encode()).hexdigest(), 16) % DIMS] += 1.0
        return Embedded(vectors=rows / np.linalg.norm(rows, axis=1, keepdims=True), tokens=7, cost_usd=0.0, seconds=0.0)


@pytest.fixture(scope="session")
def embedder():
    return FakeEmbedder()


@pytest.fixture(scope="session")
def docs():
    """문서 ID → 등록부의 Doc."""
    import config
    from rag import registry
    found, _ = registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])
    return {d.id: d for d in found}


@pytest.fixture(scope="session")
def loaded(docs):
    """loaded("P27") → load()의 결과."""
    from rag.load import load
    kept = {}

    def of(id: str):
        if id not in kept:
            kept[id] = load(docs[id].path)
        return kept[id]
    return of


@pytest.fixture(scope="session")
def records():
    """문서 창고 전체의 정제본. 문서 ID → 기록."""
    from rag.prepare import prepare_all
    return {r["id"]: r for r in prepare_all()}


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"INDEX_DIR": "index", "INDEX_RUNS_DIR": "index-runs", "EMBED_LOG_PATH": "embed-calls.jsonl",
                         "RUNS_DIR": "runs", "FAKE_RUNS_DIR": "fake-runs", "SEARCH_RUNS_DIR": "search-runs", "PREPARED_DIR": "prepared"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    monkeypatch.setattr(config, "CLEAN_EDITION", "clean-v1")
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 10)
    return tmp_path


@pytest.fixture
def prepared(records, folders):
    """prepared(P12={"text": …}) → 정제본을 임시 폴더에 쓴다. 이름을 주면 그 문서의 칸을 바꾸고, None이면 뺀다."""
    def write(**changes) -> None:
        from rag.prepare import save
        rows = [r | (changes.get(id) or {}) for id, r in records.items() if changes.get(id, {}) is not None]
        save(rows, "clean-v1")
    return write


@pytest.fixture
def some(docs):
    return [docs[id] for id in sorted(SOME)]


@pytest.fixture
def html(tmp_path):
    """html("<h1>…") → 그 본문을 담은 HTML 파일의 경로."""
    def make(body: str):
        path = tmp_path / "X01.html"
        path.write_text(f'<!DOCTYPE html><html><head><meta name="doc:id" content="X01"></head><body>{body}</body></html>', encoding="utf-8")
        return path
    return make


@pytest.fixture
def write_search(folders, monkeypatch):
    """write_search("rag-v2", {"s1": [후보…]}, edition="raw") → 검색 실행 기록 파일."""
    def make(index: str, found: dict, *, edition: str | None, docs: dict, name: str = "a", searchset_hash: str | None = None, **settings):
        import config
        from evalset import file_hash
        retrieval = {"index": index, "version": "0123456789ab", "embedding": {"provider": "fake", "model": "fake"}, "docs": docs,
                     "chunks": 10, "k": 3, "candidates": 10} | ({"text_edition": edition, "splitter": "structure-v1"} if edition else {}) | settings
        run_id = f"20270125-1010{len(list(config.SEARCH_RUNS_DIR.glob('*'))) if config.SEARCH_RUNS_DIR.is_dir() else 0:02d}-ab12-{index}-search"
        config.SEARCH_RUNS_DIR.mkdir(exist_ok=True)
        lines = [{"type": "meta", "run_id": run_id, "target": index, "searchset": config.SEARCHSET_PATH.name,
                  "searchset_hash": searchset_hash or file_hash(config.SEARCHSET_PATH), "cases": list(found), "repeats": 1,
                  "settings": {"retrieval": retrieval}, "started": "2027-01-25T10:10:10+09:00", "commit": "abc1234", "dirty": False}]
        lines += [{"type": "answer", "case": id, "attempt": 1, "status": "ok",
                   "retrieval": {"query": "질문", "error": None, "seconds": 0.1, "embed_tokens": None, "embed_cost_usd": 0.0, "method": "vector",
                                 "skipped": False, "candidates": pieces, "context": [], "dropped": [], "citations": []}} for id, pieces in found.items()]
        lines.append({"type": "end", "finished": "2027-01-25T10:12:10+09:00"})
        path = config.SEARCH_RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make
