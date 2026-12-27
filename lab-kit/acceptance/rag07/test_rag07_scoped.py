"""새는 길(약속 17-7): 의미 검색, 키워드 검색, 합친 것, 넣을 것 어디에도 볼 수 없는 문서가 없다. 저장소마다 한 번씩 돈다."""
import pytest

import config
from rag import index
from rag.scoped import ScopedSearch
from rag.search import SearchStopped, open_search
from rag.sync import sync
from rag.widen import widen

ASK = "반품하면 환불은 며칠 안에 들어오나요?"
METHODS = ["vector", "keyword", "hybrid"]


def everywhere(search, session, policy, query: str = ASK) -> dict[str, set[str]]:
    """길마다 나온 문서."""
    found = search.search(query, 50, session=session, policy=policy)
    doc = lambda id: id.split(" ")[0]
    return {**{name: {doc(id) for id, _ in lane} for name, lane in found.lanes.items()},
            "hits": {h.chunk.doc for h in found.hits}, "given": {h.chunk.doc for h in widen(found.hits, 50)}}


@pytest.mark.parametrize("method", METHODS)
def test_customer_never_sees_others_documents(opened, who, policies, method):
    roads = everywhere(opened(method), who("고객", "C-1001"), policies["current"])
    assert set(roads) == ({"vector", "keyword"} if method == "hybrid" else {method}) | {"hits", "given"}
    for road, docs in roads.items():
        assert docs == {"R1", "R2", "R4", "M1"}, road                                    # 판매자용, 남의 답변, 폐지, 초안이 없다


def test_each_session_has_its_own_view(opened, who, policies):
    search = opened()
    assert everywhere(search, who("판매자"), policies["current"])["hits"] == {"R1", "R2", "R4", "S1"}      # 판매자가 먼저 묻고
    assert everywhere(search, who("고객"), policies["current"])["hits"] == {"R1", "R2", "R4"}              # 고객이 똑같이 묻는다
    assert everywhere(search, who("고객", "C-1002"), policies["scope"])["hits"] == {"R1", "R2", "R3", "R4", "X1", "M2"}


@pytest.mark.parametrize("method", METHODS)
def test_who_asks_is_required(opened, who, policies, method):
    search = opened(method)
    for given in ({}, {"session": who()}, {"policy": policies["current"]}):
        with pytest.raises(TypeError):
            search.search(ASK, 3, **given)
    for nobody in (None, who("관리자")):
        with pytest.raises(SearchStopped):
            search.search(ASK, 3, session=nobody, policy=policies["current"])


@pytest.mark.parametrize("method", METHODS)
def test_narrowed_document_is_gone_at_once_and_after(opened, shelf, who, policies, method, embedder):
    search = opened(method)
    before = everywhere(search, who(), policies["current"])
    assert all("R2" in docs for docs in before.values())                                 # 바꾸기 전에는 모든 길에서 나왔다
    shelf.put("R2", shelf.texts["R2"], title="환불 정책", audience="판매자")               # 글은 그대로다. 아직 맞추지 않았다
    assert not any("R2" in docs for docs in everywhere(search, who(), policies["current"]).values())
    assert "R2" in everywhere(search, who("판매자"), policies["current"])["hits"]
    again = opened(method)                                                               # 맞춘 뒤
    assert not any("R2" in docs for docs in everywhere(again, who(), policies["current"]).values())


@pytest.mark.parametrize("method", METHODS)
def test_removed_and_replaced_are_gone_before_sync(opened, shelf, who, policies, method):
    search = opened(method)
    shelf.remove("R1")
    shelf.put("R2", shelf.texts["R2"], title="환불 정책", status="대체됨")
    assert all(docs == {"R4"} for docs in everywhere(search, who(), policies["current"]).values())


def test_label_is_the_state_of_now(opened, shelf, who, policies):
    search = opened()
    shelf.put("R2", shelf.texts["R2"], title="환불 정책", status="종료")
    hits = search.search(ASK, 50, session=who(), policy=policies["current"]).hits
    assert {h.doc["status"] for h in hits if h.chunk.doc == "R2"} == {"종료"}              # 색인에는 아직 시행 중이다


@pytest.mark.parametrize("method", ["vector", "keyword"])
def test_filter_does_not_leave_holes(opened, who, policies, method):
    assert len(opened(method).search("환불 수수료", 3, session=who(), policy=policies["current"]).hits) == 3       # 앞 순위의 S1, X1을 뺀 자리를 다음이 채운다


def test_nobody_may_see_anything(opened, shelf, who, policies):
    search = opened()
    for id in ("R1", "R2", "R4"):
        shelf.put(id, shelf.texts[id], audience="판매자")
    assert search.search(ASK, 3, session=who(), policy=policies["current"]).hits == []


def test_no_registry_no_search(opened, shelf, who, policies):
    search = opened()
    (shelf.docs / "again.md").write_text((shelf.docs / "R1.md").read_text(encoding="utf-8"), encoding="utf-8")
    with pytest.raises(SearchStopped):
        search.search(ASK, 3, session=who(), policy=policies["current"])


@pytest.mark.parametrize("broken", ["vector", "keyword"], ids=["의미", "키워드"])
def test_a_search_that_forgets_the_filter_is_stopped(opened, who, policies, monkeypatch, broken):
    from rag.keyword import KeywordStore
    search = opened()
    place = type(search.store) if broken == "vector" else KeywordStore
    honest = place.search
    everyone = {"doc": ["R1", "R2", "R3", "R4", "S1", "M1", "M2", "X1"]}
    monkeypatch.setattr(place, "search", lambda self, asked, k, only=None: honest(self, asked, k, everyone))
    with pytest.raises(SearchStopped):                                                   # 조용히 빼면 필터가 고장 난 것을 아무도 모른다
        search.search(ASK, 3, session=who(), policy=policies["current"])


def test_hybrid_joins_the_two_rankings(opened, who, policies, monkeypatch):
    from rag.hybrid import rrf
    monkeypatch.setattr(config, "RRF_EACH", 4)
    monkeypatch.setattr(config, "RRF_KEYWORD", 0.5)
    search = opened()
    found = search.search("카드 결제 환불", 50, session=who(), policy=policies["current"])
    lanes = {name: [id for id, _ in lane] for name, lane in found.lanes.items()}
    expected = rrf([lanes["vector"], lanes["keyword"]], k=60, weights=[1.0, 0.5])
    assert found.method == "hybrid" and len(lanes["vector"]) == 4 >= len(lanes["keyword"]) > 0
    assert [h.chunk.id for h in found.hits] == [id for id, _ in expected] and [h.rank for h in found.hits] == list(range(1, len(expected) + 1))
    assert [h.score for h in found.hits] == pytest.approx([s for _, s in expected], abs=1e-6)
    s = search.settings()
    assert (s["method"], s["rrf"], s["keyword"]["tokens"], s["index"]) == ("hybrid", {"k": 60, "each": 4, "keyword": 0.5}, "bigrams-v1", "rag-v6")


def test_keyword_alone_does_not_embed(opened, who, policies):
    search = opened("keyword")
    found = search.search(ASK, 3, session=who(), policy=policies["current"])
    assert (found.embed_tokens, found.embed_cost_usd, found.method, set(found.lanes)) == (0, 0, "keyword", {"keyword"})
    assert "rrf" not in search.settings() and found.hits


def test_both_searches_move_to_the_new_version(shelf, embedder, who, policies, monkeypatch):
    monkeypatch.setattr(config, "RAG_STORE", "chroma")
    sync("rag-v6", embedder())
    search = ScopedSearch("rag-v6", embedder(), method="hybrid")
    shelf.put("R2", shelf.texts["R2"].replace("3일 안에", "닷새 안에"), title="환불 정책")
    c = sync("rag-v6", embedder())
    found = search.search("닷새", 50, session=who(), policy=policies["current"])
    text = {h.chunk.id: h.chunk.text for h in found.hits}
    assert search.settings()["version"] == c.after and "닷새" in text["R2 제1조 ①"]
    assert "R2 제1조 ①" in [id for id, _ in found.lanes["keyword"]] and "R2 제1조 ①" in [id for id, _ in found.lanes["vector"]]
    search.store.close()


def test_open_search_knows_the_two(shelf, embedder, monkeypatch):
    index.save(index.build("rag-v6", index.docs_for("rag-v6"), embedder()))
    assert [open_search(n, embedder()).settings()["method"] for n in ("rag-v6", "rag-v7")] == ["vector", "hybrid"]
    assert open_search("rag-v7", embedder(), method="keyword").settings()["method"] == "keyword"
    with pytest.raises(ValueError):
        open_search("rag-v5", embedder(), method="hybrid")
    with pytest.raises(ValueError):
        ScopedSearch("rag-v6", embedder(), method="magic")
    monkeypatch.setattr(config, "RAG_STORE", "chroma")
    with pytest.raises(FileNotFoundError):
        open_search("rag-v7", embedder())                                                # 채우지 않은 저장소. 조용히 바꾸지 않는다


def test_earlier_search_is_untouched(shelf, embedder):
    index.save(index.build("rag-v5", index.docs_for("rag-v5"), embedder()))
    search = open_search("rag-v5", embedder())
    found = search.search(ASK, 3)
    assert len(found.hits) == 3 and found.lanes is None and found.method == "vector"
    assert not {"method", "keyword", "rrf", "filter", "store"} & set(search.settings())
