"""RAG 5장 인수 테스트의 준비물. 가짜 임베딩으로 돌린다. 글은 교재의 정제본(clean-ref)이다. 고치지 않는다.

학습자의 index/, cache/, evals/에는 아무것도 쓰지 않는다.
"""
import json
import zlib

import pytest

DIMS = 64
SOME = {"D2", "D8", "F02", "N19", "P12", "P27"}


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
    monkeypatch.setattr(config, "RAG_V5_SPLIT", "structure-v1", raising=False)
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


@pytest.fixture(scope="session")
def library():
    from rag.evidence import Library
    return Library.load(edition="clean-ref")


@pytest.fixture
def piece(library):
    """piece("D2 제8조 ③") → 검색 기록에 적힌 조각 하나."""
    from rag.evidence import locate
    def make(id: str, rank: int = 1) -> dict:
        doc, where = id.split(" ", 1)
        source = library.sources[doc]
        return {"rank": rank, "id": id, "doc": doc, "ver": source.ver, "where": where, "span": list(locate(source.text, where)),
                "score": 0.5, "base": source.base}
    return make


@pytest.fixture
def write_search(folders):
    """write_search("titled-v1", {"s014": ([찾은 조각…], [넣은 조각…])}) → 나누기만 다른 검색 실행 기록 파일."""
    def make(splitter: str, found: dict, *, searchset_hash: str | None = None, **settings):
        import config
        from evalset import file_hash
        config.SEARCH_RUNS_DIR.mkdir(exist_ok=True)
        run_id = f"20270208-1010{len(list(config.SEARCH_RUNS_DIR.glob('*'))):02d}-ab12-rag-v5-search"
        retrieval = {"index": "rag-v5", "version": "0123456789ab", "embedding": {"provider": "fake", "model": "one"}, "docs": {"D2": "c2f261f46ab5"},
                     "chunks": 1234, "k": 3, "candidates": 10, "text_edition": "clean-ref", "splitter": splitter} | settings
        lines = [{"type": "meta", "run_id": run_id, "target": "rag-v5", "searchset": config.SEARCHSET_PATH.name,
                  "searchset_hash": searchset_hash or file_hash(config.SEARCHSET_PATH), "cases": list(found), "repeats": 1,
                  "settings": {"retrieval": retrieval}, "started": "2027-02-08T10:10:10+09:00", "commit": "abc1234", "dirty": False}]
        lines += [{"type": "answer", "case": id, "attempt": 1, "status": "ok",
                   "retrieval": {"query": "질문", "error": None, "seconds": 0.1, "embed_tokens": None, "embed_cost_usd": 0.0, "method": "vector",
                                 "skipped": False, "candidates": candidates, "context": context, "dropped": [], "citations": []}}
                  for id, (candidates, context) in found.items()]
        lines.append({"type": "end", "finished": "2027-02-08T10:12:10+09:00"})
        path = config.SEARCH_RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make
