"""RAG 6장 인수 테스트의 준비물. 가짜 임베딩과 작은 문서 묶음으로 돌린다. 고치지 않는다.

학습자의 index/, cache/, evals/, data/에는 아무것도 쓰지 않는다.
"""
import json
import zlib

import pytest

DIMS = 64
RETURNS = """제1조(반품 기간) ① 단순 변심 반품은 상품을 받은 날부터 14일째 되는 날까지 신청한다.
② 상품 불량 반품은 상품을 받은 날부터 30일째 되는 날까지 신청한다.
제2조(배송비) ① 단순 변심 반품의 배송비 3,000원은 고객이 낸다.
② 상품 불량 반품의 배송비는 회사가 낸다."""
PLUS = "제1조(회비) ① 하루플러스의 회비는 한 달에 4,900원이다.\n② 해지하면 다음 달부터 회비를 내지 않는다."


def letters(text: str) -> list[float]:
    """글자를 두 개씩 묶어 센 벡터. 길이를 맞추지 않은 채로 준다."""
    row, packed = [0.0] * DIMS, "".join(text.split())
    for i in range(max(len(packed) - 1, 1)):
        row[zlib.crc32(packed[i:i + 2].encode()) % DIMS] += 1.0
    return row


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 받은 글을 sent에 남기고, fail_at번째 부름에서 실패한다."""

    def __init__(self, model: str = "fake-letters", *, fail_at: int | None = None) -> None:
        self.model, self.fail_at, self.sent = model, fail_at, []

    def settings(self) -> dict:
        return {"provider": "fake", "model": self.model, "normalize": True}

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import EmbedError, Embedded
        self.sent.append((kind, list(texts)))
        if len(self.sent) == self.fail_at:
            raise EmbedError("가짜로 끊김", tokens=0, cost_usd=0.0)
        rows = np.array([letters(self.model * 2 + t) for t in texts], dtype=np.float32)
        return Embedded(rows / np.linalg.norm(rows, axis=1, keepdims=True), len(texts), 0.0, 0.0)

    @property
    def documents(self) -> list[str]:
        """문서로 임베딩한 글 모두."""
        return [t for kind, texts in self.sent if kind == "document" for t in texts]


@pytest.fixture
def embedder():
    return FakeEmbedder


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"INDEX_DIR": "index", "INDEX_RUNS_DIR": "index-runs", "EMBED_LOG_PATH": "embed-calls.jsonl", "RUNS_DIR": "runs",
                         "FAKE_RUNS_DIR": "fake-runs", "SEARCH_RUNS_DIR": "search-runs", "EMBED_CACHE_PATH": "cache/embeddings.sqlite"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    (tmp_path / "index").mkdir()
    monkeypatch.setattr(config, "RAG_STORE", "numpy", raising=False)      # 저장소의 설정은 이 장의 구현에서 생긴다
    monkeypatch.setattr(config, "CHROMA_EF", 100, raising=False)
    monkeypatch.setattr(config, "RAG_V5_SPLIT", "small-v1")
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 10)
    monkeypatch.setattr(config, "CLEAN_EDITION", "clean-ref")
    return tmp_path


class Shelf:
    """마음대로 고칠 수 있는 작은 문서 묶음. 원본과 정제본을 함께 고친다."""

    def __init__(self, root) -> None:
        self.docs, self.texts = root / "docs", {}
        self.docs.mkdir()
        self.prepared = root / "prepared" / "clean-ref" / "docs.jsonl"
        self.prepared.parent.mkdir(parents=True)

    def put(self, id: str, text: str, *, title: str = "운영 정책", audience: str = "고객", status: str = "시행 중") -> None:
        self.texts[id] = text
        (self.docs / f"{id}.md").write_text(f"---\nid: {id}\ntitle: {title}\nkind: 규정\naudience: {audience}\nstatus: {status}\ndate: 2027-01-01\n---\n{text}\n", encoding="utf-8")
        self._prepare()

    def remove(self, id: str) -> None:
        del self.texts[id]
        (self.docs / f"{id}.md").unlink()
        self._prepare()

    def _prepare(self) -> None:
        from rag import registry
        found, _ = registry.build([self.docs])
        self.prepared.write_text("".join(json.dumps({"id": d.id, "ver": d.sha[:6], "title": d.title, "text": self.texts[d.id]}, ensure_ascii=False) + "\n"
                                         for d in found), encoding="utf-8")


@pytest.fixture
def shelf(folders, monkeypatch):
    """문서 셋: R1(반품), R2(회비), R3(보관함)."""
    import config
    from rag import registry
    s = Shelf(folders)
    monkeypatch.setattr(registry, "HANDBOOK", s.docs)
    monkeypatch.setattr(config, "WAREHOUSE_DIR", folders / "no-warehouse")
    monkeypatch.setattr(config, "PREPARED_DIR", folders / "prepared")
    s.put("R1", RETURNS, title="반품 정책")
    s.put("R2", PLUS, title="하루플러스 약관")
    s.put("R3", "제1조(보관 시간) ① 하루픽업 보관함은 48시간 동안 맡아 둔다.\n② 시간이 지나면 고객센터로 옮긴다.", title="보관함 안내")
    return s


@pytest.fixture
def folders_of(folders):
    """folders_of() → 지금 있는 rag-v5 색인 폴더의 이름."""
    return lambda: sorted(p.name for p in (folders / "index").iterdir() if p.is_dir() and p.name.startswith("rag-v5-"))


@pytest.fixture
def write_search(folders):
    """write_search({"s001": [("조각 ID", 점수), …]}, store=…) → 검색 실행 기록 파일."""
    def make(found: dict, **settings):
        import config
        from evalset import file_hash
        config.SEARCH_RUNS_DIR.mkdir(exist_ok=True)
        run_id = f"20270215-1010{len(list(config.SEARCH_RUNS_DIR.glob('*'))):02d}-ab12-rag-v5-search"
        retrieval = {"index": "rag-v5", "version": "0123456789ab", "embedding": {"provider": "fake", "model": "one"}, "docs": {"D2": "c2f261f46ab5"},
                     "chunks": 1234, "k": 3, "candidates": 4, "text_edition": "clean-ref", "splitter": "small-v1"} | settings
        piece = lambda rank, id, score: {"rank": rank, "id": id, "doc": id.split(" ")[0], "ver": "c2f261", "where": id.split(" ", 1)[1], "span": None, "score": score}
        lines = [{"type": "meta", "run_id": run_id, "target": "rag-v5", "searchset": config.SEARCHSET_PATH.name, "searchset_hash": file_hash(config.SEARCHSET_PATH),
                  "cases": list(found), "repeats": 1, "settings": {"retrieval": retrieval}, "started": "2027-02-15T10:10:10+09:00", "commit": "abc1234", "dirty": False}]
        lines += [{"type": "answer", "case": id, "attempt": 1, "status": "ok",
                   "retrieval": {"query": "질문", "error": None, "seconds": 0.1, "embed_tokens": None, "embed_cost_usd": 0.0, "method": "vector", "skipped": False,
                                 "candidates": [piece(n, *p) for n, p in enumerate(pieces, 1)], "context": [], "dropped": [], "citations": []}}
                  for id, pieces in found.items()]
        lines.append({"type": "end", "finished": "2027-02-15T10:12:10+09:00"})
        path = config.SEARCH_RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make
