"""작게 찾고 크게 넣기(약속 15-5)."""
import json
from types import SimpleNamespace

import pytest

import config
from rag import index, prompt
from rag.chunking import split_with
from rag.search import Hit, VectorSearch
from rag.widen import widen


@pytest.fixture
def hits(library):
    """hits("D2 제8조 ③", …) → small-v1의 조각을 그 순위로 찾은 결과."""
    def make(*ids: str) -> list[Hit]:
        found = []
        for rank, id in enumerate(ids, 1):
            source = library.sources[id.split(" ")[0]]
            [c] = [c for c in split_with("small-v1", id.split(" ")[0], source.title, source.text) if c.id == id]
            found.append(Hit(rank, 1 - rank / 100, c, {"sha": source.ver, "title": source.title, "audience": "고객", "status": "시행 중", "base": source.base}))
        return found
    return make


def test_brothers_take_one_seat(hits):
    given = widen(hits("D2 제8조 ③", "D2 제8조 ②", "D2 제10조 ①", "D2 제10조 ②", "D2 제7조 ②", "D2 제3조 ①"), 3)
    assert [g.chunk.where for g in given] == ["제8조", "제10조", "제7조"]
    assert all(mark in given[0].chunk.text for mark in "①②③") and given[0].rank == 1


def test_no_parent_no_change(hits):
    [found] = hits("P12 [표 1] 건조기")
    [given] = widen([found], 3)
    assert (given.chunk.id, given.chunk.text, tuple(given.chunk.span)) == (found.chunk.id, found.chunk.text, tuple(found.chunk.span))


def test_every_old_way_is_the_first_k(library, some, embedder):
    found = VectorSearch(index.build("rag-v4", some, embedder()), embedder()).search("반품은 며칠까지 되나요?", 10).hits
    assert [g.chunk.id for g in widen(found, 3)] == [h.chunk.id for h in found[:3]]


def test_model_sees_the_whole_and_no_lead(hits):
    text = prompt.material(widen(hits("D2 제8조 ②"), 3))
    assert "③ 상품 불량" in text and "① 기간은" in text and text.count("제8조(반품·교환 신청 기간)") == 1
    body = text.split(">\n", 2)[2]
    assert "배송·교환·반품 운영 정책" not in body                                          # 제목은 태그의 속성에만 있다


def test_search_run_keeps_found_and_given_apart(some, embedder, monkeypatch):
    from rag.search_run import run_search
    small = config.SEARCH_RUNS_DIR.parent / "few.jsonl"
    lines = (config.HERE / "evals" / "search-v1.jsonl").read_text(encoding="utf-8").splitlines()[:12]
    small.write_text("\n".join(lines) + "\n", encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", small)

    def answers(name, way):
        monkeypatch.setattr(config, "RAG_V5_SPLIT", way)
        path = run_search(name, VectorSearch(index.build(name, some, embedder()), embedder()))
        return [r["retrieval"] for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["type"] == "answer"]

    new = answers("rag-v5", "small-v1")
    assert all(len(r["candidates"]) == 10 and 1 <= len(r["context"]) <= 3 for r in new)
    assert any({c["id"] for c in r["context"]} - {c["id"] for c in r["candidates"]} for r in new)    # 넣은 것은 찾은 조각이 아니라 더 큰 단위다
    assert all(set(c) >= {"id", "doc", "ver", "where", "span"} and "text" not in c for r in new for c in r["context"])
    assert all([c["id"] for c in r["context"]] == [c["id"] for c in r["candidates"][:3]] for r in answers("rag-v5", "titled-v1"))
    assert all(r["context"] == [] for r in answers("rag-v4", "small-v1"))                             # 앞 장의 색인은 전과 같다


def test_assistant_gives_what_it_wrote_down(api, some, embedder, tmp_path, monkeypatch):
    from datetime import date
    import shop
    from rag.target import RagAssistant
    from targets import Request
    monkeypatch.setattr(config, "RAG_V5_SPLIT", "small-v1")
    shop.reset_db(tmp_path / "shop.db")
    built = index.build("rag-v5", some, embedder())
    api.say("확인할 수 없습니다.")
    got = RagAssistant(VectorSearch(built, embedder())).answer(Request(
        text="② 단순 변심으로 인한 반품은 상품을 받은 날의 다음 날부터 며칠 안에 신청하나요?", history=[], attachments=[], customer="C-1001",
        today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "shop.db"))
    given, small = got.retrieval["context"], {c.id for c in built.chunks if c.parent}
    assert any(c["id"] in small for c in got.retrieval["candidates"][:3])                 # 부모가 있는 조각을 찾았다
    assert not {c["id"] for c in given} & small and 1 <= len(given) <= 3                   # 찾은 작은 조각은 하나도 그대로 넣지 않았다
    said = json.dumps(api.requests[0]["messages"], ensure_ascii=False)
    assert said.count("<조각 id=") == len(given) and all(f'<조각 id=\\"{c["id"]}\\"' in said for c in given)
