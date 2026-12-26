"""RAG 2장 인수 테스트: rag-v1이 남기는 단계별 기록과 인용(약속 파일 12-5)."""
import json

import pytest

import config
from rag.cite import citations

DOCS = {"D2": {"title": "배송·교환·반품 운영 정책", "status": "시행 중"},
        "D4": {"title": "하루플러스 멤버십 이용 규정", "status": "시행 중"},
        "D5": {"title": "하루플러스 멤버십 이용 규정", "status": "폐지(2026-09-30)"},
        "D8": {"title": "하루픽업 보관함 목록", "status": "시행 중"}}


def test_candidates_and_context_are_kept_apart(api, rag, asking, built):
    api.say("월 3,900원입니다(하루플러스 멤버십 이용 규정 제1조).")
    got = rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?")).retrieval
    found, used = got["candidates"], got["context"]
    assert (got["method"], got["skipped"], got["dropped"]) == ("vector", False, [])
    assert [c["rank"] for c in found] == list(range(1, 11)) and len(used) == 3
    assert [c["id"] for c in used] == [c["id"] for c in found[:3]] == [h["id"] for h in got["hits"]]
    chunks = {c.id: c for c in built.chunks}
    for c in found:
        assert (c["doc"], c["where"]) == (chunks[c["id"]].doc, chunks[c["id"]].where) and len(c["ver"]) == 6
        assert c["span"][0] < c["span"][1]
    assert set(used[0]) == {"id", "doc", "ver", "where", "span"}
    assert {"doc": "D4", "where": "제1조", "in_context": True} in got["citations"]


def test_the_model_still_gets_only_k(api, rag, asking):
    rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?"))
    said = json.dumps(api.requests[0]["messages"], ensure_ascii=False)
    assert said.count("<조각 ") == 3


def test_text_of_the_documents_is_not_copied(api, rag, asking):
    got = rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?"))
    assert "첫 달 회비를" not in json.dumps(got.retrieval, ensure_ascii=False)


def test_where_it_is_can_be_read_back(api, rag, asking):
    """기록의 위치로 원문을 다시 꺼낼 수 있어야, 나중에 사람이 판정할 수 있다."""
    from rag.evidence import Library
    library = Library.load()
    [first, *_] = [c for c in rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?")).retrieval["context"] if c["id"] == "D4 제1조"]
    assert "월 3,900원" in library.quote("D4", first["span"])


def test_k_larger_than_the_candidates(api, rag, asking, monkeypatch):
    monkeypatch.setattr(config, "RAG_TOP_K", 5)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 2)
    got = rag().answer(asking("반품은 며칠까지 돼요?")).retrieval
    assert len(got["context"]) == len(got["hits"]) == 5 and len(got["candidates"]) >= 5


def test_settings_tell_how_many_were_kept(rag):
    found = rag().settings()["retrieval"]
    assert (found["k"], found["candidates"]) == (3, 10)


def test_failed_search_leaves_empty_stages(api, rag, asking, embedder):
    got = rag(embedder(broken="반품")).answer(asking("반품은 며칠까지 돼요?"))
    assert got.status == "error" and "hits" not in got.retrieval and api.requests == []
    assert [got.retrieval[name] for name in ("candidates", "context", "dropped", "citations")] == [[]] * 4


def context(*places: str) -> list[dict]:
    return [{"id": p, "doc": p.split(" ", 1)[0], "ver": "000000", "where": p.split(" ", 1)[1], "span": [0, 1]} for p in places]


def test_citations_are_matched_with_what_was_given():
    text = "30일째까지 됩니다(배송·교환·반품 운영 정책 제8조 ③, 제10조). 자세한 것은 배송·교환·반품 운영 정책 제8조를 보세요."
    assert citations(text, DOCS, context("D2 제8조", "D2 제11조")) == [
        {"doc": "D2", "where": "제8조", "in_context": True}, {"doc": "D2", "where": "제10조", "in_context": False}]


def test_table_and_same_title():
    text = "06:00에 엽니다(하루픽업 보관함 목록 [별표 2]). 회비는 3,900원입니다(하루플러스 멤버십 이용 규정 제1조)."
    got = citations(text, DOCS, context("D8 [별표 2] P-0074", "D5 제1조"))
    assert got == [{"doc": "D8", "where": "[별표 2]", "in_context": True}, {"doc": "D4", "where": "제1조", "in_context": False}]


@pytest.mark.parametrize("text", ["", "제8조를 보세요.", "배송·교환·반품 운영 정책에 따릅니다."])
def test_no_citation(text):
    assert citations(text, DOCS, context("D2 제8조")) == []


def test_article_number_is_not_cut_short():
    got = citations("(배송·교환·반품 운영 정책 제1조)", DOCS, context("D2 제11조", "D2 제10조"))
    assert got == [{"doc": "D2", "where": "제1조", "in_context": False}]
