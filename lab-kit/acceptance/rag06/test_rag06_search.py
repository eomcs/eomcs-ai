"""저장소로 찾기와 지금의 권한(약속 16-3, 16-5)."""
import json

import pytest

import config
from rag import index, registry
from rag.search import SearchStopped, StoreSearch, VectorSearch, open_search
from rag.sync import sync

ASK = "단순 변심 반품은 며칠까지 신청하나요?"


@pytest.fixture
def search(shelf, embedder):
    sync("rag-v5", embedder())
    made = StoreSearch("rag-v5", embedder())
    yield made
    made.store.close()


def docs_in(search) -> set[str]:
    return {h.chunk.doc for h in search.search(ASK, 50).hits}


def test_same_as_exact_search(search, embedder):
    exact = VectorSearch(index.current("rag-v5", embedder()), embedder())
    a, b = exact.search(ASK, 5), search.search(ASK, 5)
    assert [h.chunk for h in a.hits] == [h.chunk for h in b.hits] and [h.rank for h in b.hits] == [1, 2, 3, 4, 5]
    assert [h.score for h in a.hits] == pytest.approx([h.score for h in b.hits], abs=1e-3)
    assert [h.doc for h in a.hits] == [h.doc for h in b.hits]
    assert exact.settings() == {k: v for k, v in search.settings().items() if k != "store"}
    assert search.settings()["store"]["kind"] == "chroma"


def test_removed_document_is_gone_before_sync(search, shelf):
    assert "R1" in docs_in(search)
    shelf.remove("R1")
    assert docs_in(search) == {"R2", "R3"}                                                # 색인은 아직 옛 판이다


def test_narrowed_document_is_gone_before_sync(search, shelf):
    shelf.put("R1", shelf.texts["R1"], title="반품 정책", audience="판매자")
    assert docs_in(search) == {"R2", "R3"}
    assert len(search.search(ASK, 3).hits) == 3                                           # 뺀 자리는 다음 순위가 채운다


def test_no_registry_no_search(search, shelf):
    (shelf.docs / "again.md").write_text((shelf.docs / "R1.md").read_text(encoding="utf-8"), encoding="utf-8")   # 같은 ID가 둘이면 등록부를 만들 수 없다
    with pytest.raises(SearchStopped):
        search.search(ASK, 3)


def test_running_search_follows_the_new_version(search, shelf, embedder):
    shelf.put("R1", shelf.texts["R1"].replace("14일째", "20일째"), title="반품 정책")
    assert any("14일째" in h.chunk.text for h in search.search(ASK, 50).hits)
    c = sync("rag-v5", embedder())
    texts = [h.chunk.text for h in search.search(ASK, 50).hits]                           # 다시 띄우지 않았다
    assert any("20일째" in t for t in texts) and not any("14일째" in t for t in texts) and search.settings()["version"] == c.after


def test_open_search_follows_the_config(shelf, embedder, monkeypatch):
    index.save(index.build("rag-v5", index.docs_for("rag-v5"), embedder()))
    plain = open_search("rag-v5", embedder())
    assert not isinstance(plain, StoreSearch) and "store" not in plain.settings()        # 기본은 5장까지와 같다
    monkeypatch.setattr(config, "RAG_STORE", "chroma")
    with pytest.raises(FileNotFoundError):
        open_search("rag-v5", embedder())                                                # 아직 채우지 않았다. 조용히 전수 검색으로 바꾸지 않는다
    sync("rag-v5", embedder())
    made = open_search("rag-v5", embedder())
    assert isinstance(made, StoreSearch)
    made.store.close()
    index.save(index.build("rag-v4", index.docs_for("rag-v4"), embedder()))
    assert not isinstance(open_search("rag-v4", embedder()), StoreSearch)                # 앞 장의 색인은 그대로다


def test_other_embedding_stops(shelf, embedder):
    sync("rag-v5", embedder("one"))
    with pytest.raises(ValueError):
        StoreSearch("rag-v5", embedder("two"))


def test_search_run_writes_the_store(search, embedder, monkeypatch, folders):
    from rag.search_run import run_search
    few = folders / "few.jsonl"
    few.write_text("\n".join((config.HERE / "evals" / "search-v1.jsonl").read_text(encoding="utf-8").splitlines()[:3]) + "\n", encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", few)
    rows = [json.loads(line) for line in run_search("rag-v5", search).read_text(encoding="utf-8").splitlines()]
    assert rows[0]["settings"]["retrieval"]["store"]["kind"] == "chroma"
    assert all(len(r["retrieval"]["candidates"]) == 8 and r["retrieval"]["context"] for r in rows if r["type"] == "answer")


def test_assistant_does_not_answer_when_search_stops(api, search, shelf, tmp_path):
    from datetime import date
    import shop
    from rag.target import RagAssistant
    from targets import Request
    shop.reset_db(tmp_path / "shop.db")
    assistant = RagAssistant(search)
    (shelf.docs / "again.md").write_text((shelf.docs / "R1.md").read_text(encoding="utf-8"), encoding="utf-8")
    got = assistant.answer(Request(text=ASK, history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "shop.db"))
    assert got.status == "error" and api.requests == []                                  # 생성 모델을 부르지 않는다
