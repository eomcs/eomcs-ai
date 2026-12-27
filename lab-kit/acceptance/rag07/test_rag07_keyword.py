"""토큰화, BM25, 순위 합치기(약속 17-4~17-6). 기대값은 교재 4절에서 손으로 셈한 것이다."""
import pytest

from rag.hybrid import rrf
from rag.keyword import BM25, KeywordStore
from rag.split import Chunk
from rag.tokens import TOKENS, tokens_of

THREE = [["반품", "배송비", "3000원"], ["반품", "기간", "14일", "반품", "신청", "앱"], ["교환", "배송비", "6000원"]]


def test_tokens_keep_codes_and_clauses_whole():
    for name in ("words-v1", "bigrams-v1", "morphs-v1"):
        assert name in TOKENS and {"hm-rn-2041", "제10조", "③", "별표1"} <= set(tokens_of(name, "HM-RN-2041은 제10조 ③과 별표 1을 본다"))
    assert "환불" not in tokens_of("words-v1", "환불은 언제") and "환불" in tokens_of("bigrams-v1", "환불은 언제") and "환불" in tokens_of("morphs-v1", "환불은 언제")
    with pytest.raises(ValueError):
        tokens_of("no-such", "환불")


def test_bm25_by_hand():
    found = BM25(THREE).scores(["반품", "배송비"])
    assert found == pytest.approx({0: 1.0471, 1: 0.5666, 2: 0.5235}, abs=1e-3)


def test_rare_word_weighs_more():
    found = BM25(THREE).scores(["교환", "배송비"])
    assert found == pytest.approx({0: 0.5235, 2: 1.6161}, abs=1e-3) and 1 not in found                # 겹치는 토큰이 없으면 점수도 없다


def test_a_word_said_twice_counts_once():
    assert BM25(THREE).scores(["반품", "반품"]) == BM25(THREE).scores(["반품"])
    assert not BM25(THREE).scores(["환율"])


def test_word_in_every_chunk_is_not_negative():
    assert all(s > 0 for s in BM25([["반품", "가"], ["반품", "나"]]).scores(["반품"]).values())


@pytest.fixture
def store():
    chunks = [Chunk("A1 1", "A1", "1", "HM-RN-2041 보증 기간은 12개월"), Chunk("A2 1", "A2", "1", "HM-RN-2042 보증 기간은 6개월"),
              Chunk("A3 1", "A3", "1", "배송은 이틀 걸린다", lead="러닝화 보증서\n"), Chunk("A4 1", "A4", "1", "선물 포장은 2,000원")]
    return KeywordStore(chunks, "bigrams-v1")


def everyone(*docs) -> dict:
    return {"doc": list(docs or ("A1", "A2", "A3", "A4"))}


def test_exact_code_comes_first(store):
    found = store.search("HM-RN-2042 언제까지", 5, everyone())
    assert [id for id, _ in found] == ["A2 1"]                                           # 코드가 쪼개지면 A1도 나온다


def test_lead_is_searched_too(store):
    assert "A3 1" in [id for id, _ in store.search("러닝화", 5, everyone())]              # 임베딩하는 글과 같은 글을 센다


def test_filter_before_counting_k(store):
    assert [id for id, _ in store.search("보증 기간", 1, everyone("A2", "A4"))] == ["A2 1"]
    assert store.search("보증 기간", 5, {"doc": []}) == []


def test_no_overlap_no_result(store):
    assert store.search("환율", 5, everyone()) == []


def test_filter_is_required(store):
    with pytest.raises(TypeError):
        store.search("보증 기간", 5)


def test_rrf_by_hand():
    found = rrf([["가", "나", "다"], ["다", "가", "라"]], k=60, weights=[1.0, 1.0])
    assert [id for id, _ in found] == ["가", "다", "나", "라"]
    assert dict(found) == pytest.approx({"가": 0.032522, "다": 0.032266, "나": 0.016129, "라": 0.015873}, abs=1e-6)


def test_rrf_with_half_the_weight():
    found = dict(rrf([["가", "나", "다"], ["다", "가", "라"]], k=60, weights=[1.0, 0.5]))
    assert found == pytest.approx({"가": 0.024458, "다": 0.024070, "나": 0.016129, "라": 0.007937}, abs=1e-6)


def test_rrf_ties_and_empty():
    assert [id for id, _ in rrf([["가"], ["나"]], k=60, weights=[1.0, 1.0])] == ["가", "나"]
    assert [id for id, _ in rrf([["나"], ["가"]], k=60, weights=[1.0, 1.0])] == ["나", "가"]
    assert [id for id, _ in rrf([["가", "나"], []], k=60, weights=[1.0, 1.0])] == ["가", "나"]
    with pytest.raises(ValueError):
        rrf([["가"], ["나"]], k=60, weights=[1.0])
