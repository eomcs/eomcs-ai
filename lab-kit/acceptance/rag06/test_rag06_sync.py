"""증분 색인(약속 16-4): 바뀐 것만 다시 계산하고, 끊기면 옛 판이고, 다 되면 새 판 한 벌이다."""
import json
from dataclasses import replace

import pytest

import config
from rag import index
from rag.search import StoreSearch
from rag.sync import live_version, sync


def found(embedder, query: str = "단순 변심 반품은 며칠까지 신청하나요?", k: int = 50) -> dict[str, str]:
    """찾은 조각의 ID → 글."""
    search = StoreSearch("rag-v5", embedder)
    hits = search.search(query, k).hits
    search.store.close()
    return {h.chunk.id: h.chunk.text for h in hits}


def test_first_time_fills_the_store(shelf, embedder, folders_of):
    e = embedder()
    c = sync("rag-v5", e)
    assert (c.before, sorted(c.added), c.changed, c.relabeled, c.removed) == (None, ["R1", "R2", "R3"], [], [], [])
    assert c.after == live_version("rag-v5") == index.version_of(index.recipe_of(index.docs_for("rag-v5"), e, "rag-v5"))
    assert folders_of() == [f"rag-v5-{c.after}"] and len(found(e)) == 8 == c.embedded


def test_index_from_the_last_chapter_is_used_as_it_is(shelf, embedder):
    built = index.build("rag-v5", index.docs_for("rag-v5"), embedder())
    index.save(built)
    e = embedder()
    c = sync("rag-v5", e)
    assert c.after == built.version and e.documents == []                                # 이미 만든 색인이다. 저장소만 채운다
    assert len(found(e)) == len(built.chunks)


def test_nothing_changed_nothing_done(shelf, embedder):
    first, e = sync("rag-v5", embedder()), embedder()
    again = sync("rag-v5", e)
    assert (again.before, again.after) == (first.after, first.after) and e.sent == [] and again.embedded == 0


def test_only_the_changed_document_is_embedded(shelf, embedder, folders_of):
    first = sync("rag-v5", embedder())
    shelf.put("R1", shelf.texts["R1"].replace("14일째", "20일째").split("\n제2조")[0], title="반품 정책")      # 고치고, 제2조를 없앴다
    e = embedder()
    c = sync("rag-v5", e)
    assert (c.changed, c.added, c.relabeled, c.removed) == (["R1"], [], [], []) and c.before == first.after != c.after
    assert len(e.documents) == 1 == c.embedded and "20일째" in e.documents[0]            # 글이 그대로인 ②는 다시 계산하지 않는다
    texts = found(e)
    assert "20일째" in texts["R1 제1조 ①"] and not any("14일째" in t for t in texts.values())
    assert not any(id.startswith("R1 제2조") for id in texts) and len(texts) == 6         # 없앤 조항의 조각이 남지 않는다
    assert folders_of() == [f"rag-v5-{c.after}"]                                         # 옛 판의 폴더는 지운다


def test_added_and_removed(shelf, embedder):
    sync("rag-v5", embedder())
    shelf.remove("R3")
    shelf.put("R4", "제1조(포장) ① 선물 포장은 2,000원이다.", title="포장 안내")
    e = embedder()
    c = sync("rag-v5", e)
    assert (c.added, c.changed, c.removed) == (["R4"], [], ["R3"]) and len(e.documents) == 1
    docs = {id.split(" ")[0] for id in found(e)}
    assert docs == {"R1", "R2", "R4"}


def test_same_text_new_label(shelf, embedder):
    first = sync("rag-v5", embedder())
    shelf.put("R2", shelf.texts["R2"], title="하루플러스 약관", status="폐지(2027-02-01)")
    e = embedder()
    c = sync("rag-v5", e)
    assert (c.relabeled, c.changed) == (["R2"], []) and e.documents == [] and c.after != first.after
    search = StoreSearch("rag-v5", e)
    asked = e.embed(["회비"], kind="query").vectors[0]
    old = {id for id, _ in search.store.search(asked, 50, {"status": ["폐지(2027-02-01)"]})}
    expected = {chunk.id for chunk in index.load("rag-v5", c.after).chunks if chunk.doc == "R2"}
    assert old == expected and len(old) == 2                                             # 저장소에 베껴 둔 값도 바뀐다
    assert next(h for h in search.search("회비", 50).hits if h.chunk.doc == "R2").doc["status"] == "폐지(2027-02-01)"
    search.store.close()


def test_new_title_is_new_text(shelf, embedder):
    sync("rag-v5", embedder())
    shelf.put("R3", shelf.texts["R3"], title="하루픽업 보관함")                            # 제목은 임베딩할 글의 앞에 붙는다(15-3)
    e = embedder()
    c = sync("rag-v5", e)
    assert c.changed == ["R3"] and len(e.documents) == 2


def test_other_embedding_is_all_new(shelf, embedder, folders_of):
    sync("rag-v5", embedder("one"))
    e = embedder("two")
    c = sync("rag-v5", e)
    assert sorted(c.added) == ["R1", "R2", "R3"] and len(e.documents) == 8 and len(found(e)) == 8 and len(folders_of()) == 1


def test_broken_while_embedding(shelf, embedder, monkeypatch, folders_of):
    first = sync("rag-v5", embedder())
    shelf.put("R1", shelf.texts["R1"].replace("14일째", "20일째"), title="반품 정책")
    with pytest.raises(Exception):
        sync("rag-v5", embedder(fail_at=1))
    assert live_version("rag-v5") == first.after
    assert any("14일째" in t for t in found(embedder()).values())                         # 옛 판 그대로다
    c = sync("rag-v5", embedder())
    texts = found(embedder())
    assert live_version("rag-v5") == c.after and len(texts) == 8 and not any("14일째" in t for t in texts.values())
    assert folders_of() == [f"rag-v5-{c.after}"]


def test_broken_while_filling(shelf, embedder, monkeypatch, folders_of):
    from rag.store_chroma import ChromaStore
    first = sync("rag-v5", embedder())
    shelf.put("R1", shelf.texts["R1"].replace("14일째", "20일째"), title="반품 정책")
    put = ChromaStore.put

    def half(self, chunks, vectors, metas):
        put(self, chunks[:1], vectors[:1], metas[:1])
        raise RuntimeError("가짜로 끊김")

    monkeypatch.setattr(ChromaStore, "put", half)
    with pytest.raises(Exception):
        sync("rag-v5", embedder())
    assert live_version("rag-v5") == first.after and any("14일째" in t for t in found(embedder()).values())
    monkeypatch.setattr(ChromaStore, "put", put)
    c = sync("rag-v5", embedder())
    texts = found(embedder())
    assert len(texts) == 8 and not any("14일째" in t for t in texts.values()) and folders_of() == [f"rag-v5-{c.after}"]


def test_a_store_that_lost_rows_is_not_used(shelf, embedder, monkeypatch):
    from rag.store_chroma import ChromaStore
    first = sync("rag-v5", embedder())
    shelf.put("R4", "제1조(포장) ① 선물 포장은 2,000원이다.\n② 하나씩 따로 포장할 수 있다.", title="포장 안내")
    put = ChromaStore.put
    monkeypatch.setattr(ChromaStore, "put", lambda self, chunks, vectors, metas: put(self, chunks[:1], vectors[:1], metas[:1]))
    with pytest.raises(ValueError):
        sync("rag-v5", embedder())                                                       # 오류 없이 하나를 빠뜨렸다. 수를 세어 알아낸다
    assert live_version("rag-v5") == first.after


def test_plan_changes_nothing(shelf, embedder, folders_of):
    first = sync("rag-v5", embedder())
    shelf.put("R1", shelf.texts["R1"].replace("14일째", "20일째"), title="반품 정책")
    e = embedder()
    c = sync("rag-v5", e, plan=True)
    assert c.changed == ["R1"] and c.embedded == 1 and e.sent == []
    assert live_version("rag-v5") == first.after and folders_of() == [f"rag-v5-{first.after}"]


def test_a_record_is_left(shelf, embedder, folders):
    c = sync("rag-v5", embedder())
    [record] = (folders / "index-runs").glob("*.json")
    data = json.loads(record.read_text(encoding="utf-8"))
    assert data["version"] == c.after and data["stats"]["chunks"] == 8
