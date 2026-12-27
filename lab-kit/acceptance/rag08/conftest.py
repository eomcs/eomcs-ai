"""RAG 8장 인수 테스트의 준비물. 가짜 임베딩과 작은 문서 묶음으로 돌린다. 고치지 않는다.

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
    for name, value in {"RAG_TOKENS": "bigrams-v1", "RRF_K": 60, "RRF_EACH": 50, "RRF_KEYWORD": 1.0}.items():      # 고른 값이 저마다 다르다
        monkeypatch.setattr(config, name, value, raising=False)
    for name, value in {"RAG_STEPS": "", "RAG_POOL": 50, "RAG_BUDGET": 2000, "REWRITER": "file"}.items():
        monkeypatch.setattr(config, name, value, raising=False)
    monkeypatch.setattr(config, "REWRITE_DIR", tmp_path / "rewrites", raising=False)
    (tmp_path / "rewrites").mkdir()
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

    def put(self, id: str, text: str, *, title: str = "운영 정책", audience: str = "고객", status: str = "시행 중", customer: str | None = None) -> None:
        self.texts[id] = text
        (self.docs / f"{id}.md").write_text(f"---\nid: {id}\ntitle: {title}\nkind: 규정\naudience: {audience}\n{f"customer: {customer}" + chr(10) if customer else ""}status: {status}\ndate: 2027-01-01\n---\n{text}\n", encoding="utf-8")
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
    """문서 여덟. 모두 환불을 말하므로 거르지 않으면 어느 검색에서나 나온다."""
    import config
    from rag import registry
    s = Shelf(folders)
    monkeypatch.setattr(registry, "HANDBOOK", s.docs)
    monkeypatch.setattr(config, "WAREHOUSE_DIR", folders / "no-warehouse")
    monkeypatch.setattr(config, "PREPARED_DIR", folders / "prepared")
    s.put("R1", RETURNS, title="반품 정책")
    s.put("R2", "제1조(환불 시기) ① 환불은 반품 상품이 도착한 날부터 3일 안에 한다.\n② 카드 결제의 환불은 카드사에 따라 더 걸린다.", title="환불 정책")
    s.put("R3", "제1조(환불 시기) ① 환불은 반품 상품이 도착한 날부터 7일 안에 한다.", title="환불 정책(이전)", status="폐지(2027-01-01 개정판으로 대체)")
    s.put("R4", "제1조(기간) ① 환불 두 배 행사는 1월 31일까지 한다.", title="환불 행사", status="종료")
    s.put("S1", "제1조(정산) ① 환불한 주문의 수수료는 판매자에게 돌려준다.", title="정산 안내", audience="판매자")
    s.put("M1", "제1조(답변) ① 환불 금액 18,000원은 1월 13일에 들어온다.", title="문의 답변", audience="본인", customer="C-1001")
    s.put("M2", "제1조(답변) ① 환불 금액 52,000원은 1월 15일에 들어온다.", title="문의 답변", audience="본인", customer="C-1002")
    s.put("X1", "제1조(초안) ① 환불 수수료를 새로 받는다.", title="환불 개정(작성 중)", status="초안")
    return s


@pytest.fixture
def who():
    """who("고객", "C-1001") → 세션."""
    from datetime import date
    from tools import Session
    return lambda role="고객", customer=None: Session(customer, date(2027, 1, 20), role=role)


@pytest.fixture
def policies():
    from rag.policy import POLICIES
    return POLICIES


class Said:
    """정해 둔 말을 돌려주는 다듬기. 받은 것을 asked에 남긴다. 정해 두지 않은 종류는 실패한다."""

    name = "said"

    def __init__(self, **outputs) -> None:
        self.outputs, self.asked = outputs, []

    def ask(self, kind: str, text: str):
        self.asked.append((kind, text))
        if kind not in self.outputs:
            raise LookupError("정해 두지 않았다")
        out = self.outputs[kind]
        return out if isinstance(out, str) else json.dumps(out, ensure_ascii=False), {"input_tokens": 100, "output_tokens": 20, "cost_usd": 0.001}


@pytest.fixture
def said():
    return Said


@pytest.fixture
def talk():
    """talk(("고객의 말", "도우미의 말"), …) → 앞의 대화."""
    from evalset import Turn
    return lambda *turns: [Turn(customer=a, assistant=b) for a, b in turns]


@pytest.fixture
def opened(shelf, embedder):
    """opened("hyde", rewriter) → 작은 문서 묶음에서 찾는 rag-v8의 검색기. 쓴 임베딩은 .embedder에 있다."""
    from rag import index
    from rag.scoped import ScopedSearch
    from rag.stepped import SteppedSearch

    def make(steps: str = "none", rewriter=None):
        fake = embedder()
        built = index.build("rag-v6", index.docs_for("rag-v6"), embedder())
        search = SteppedSearch(ScopedSearch("rag-v6", fake, method="hybrid", index=built), steps, rewriter=rewriter)
        search.embedder = fake
        return search
    return make


@pytest.fixture
def library():
    """진짜 규정집. 근거의 위치를 잰다."""
    from rag import registry
    from rag.evidence import Library
    docs, _ = registry.build([registry.HANDBOOK])
    return Library.of_run({"docs": {d.id: d.sha for d in docs}, "text_edition": "raw"})


@pytest.fixture
def spot(library):
    """spot("D2 제8조 ②", wide="D2 제8조") → 기록에 적히는 조각 하나."""
    from rag.evidence import parse

    def make(where: str, *, wide: str | None = None, rank: int = 1) -> dict:
        unit = parse(library.fill(where))
        found = {"rank": rank, "id": where, "doc": unit.doc, "ver": unit.ver, "where": where.split(" ", 1)[1], "span": list(library.span(unit)), "score": 0.5}
        return found | ({"wide": list(library.span(parse(library.fill(wide))))} if wide else {})
    return make


@pytest.fixture
def write_run(folders):
    """write_run({"s001": 기록에 덮어쓸 칸, …}, steps=[…]) → rag-v8의 검색 실행 기록 파일."""
    def make(found: dict, **settings):
        import config
        from evalset import file_hash
        config.SEARCH_RUNS_DIR.mkdir(exist_ok=True)
        run_id = f"20270301-1010{len(list(config.SEARCH_RUNS_DIR.glob('*'))):02d}-ab12-rag-v8-search"
        retrieval = {"index": "rag-v6", "version": "0123456789ab", "embedding": {"provider": "fake", "model": "one"}, "docs": {"D2": "c2f261f46ab5"}, "chunks": 1234, "k": 3,
                     "candidates": 50, "method": "hybrid", "rrf": {"k": 60, "each": 10, "keyword": 0.5}, "steps": [], "budget": 2000} | settings
        blank = {"query": "질문", "error": None, "seconds": 0.02, "embed_tokens": 3, "embed_cost_usd": 0.0, "method": "hybrid", "skipped": False, "candidates": [], "context": [],
                 "dropped": [], "citations": [], "steps": {"asked": "질문", "rewrites": [], "rerank": None, "seconds": {"rewrite": 0.0, "search": 0.02, "rerank": 0.0}}}
        lines = [{"type": "meta", "run_id": run_id, "target": "rag-v8", "searchset": config.SEARCHSET_PATH.name, "searchset_hash": file_hash(config.SEARCHSET_PATH), "cases": list(found),
                  "repeats": 1, "settings": {"retrieval": retrieval}, "started": "2027-03-01T10:10:10+09:00", "commit": "abc1234", "dirty": False}]
        lines += [{"type": "answer", "case": id, "attempt": 1, "status": "ok", "retrieval": blank | more} for id, more in found.items()]
        lines.append({"type": "end", "finished": "2027-03-01T10:12:10+09:00"})
        path = config.SEARCH_RUNS_DIR / f"{run_id}.jsonl"
        path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        return path
    return make
