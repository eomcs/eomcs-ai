"""문제 은행: 고친 코드를 확인한다. 답이 적혀 있으니 원인을 적기 전에는 열지 않는다. AI에게도 읽히지 않는다.

uv run pytest rag11/bank/check_bank.py -k k01
"""
import importlib
import sys
import uuid
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import stand_in as s


def bug(name: str):
    return importlib.import_module(name)


# ── k01 질문은 질문으로 임베딩한다 ─────────────────────────────────
def test_k01_question_is_embedded_as_a_query():
    q = "반품 기한이 며칠이에요?"
    e = s.TableEmbedder({("query", q): s.unit(0, 1, 0), ("document", q): s.unit(1, 0, 0)})
    got = bug("k01_search").search(e, np.stack([s.unit(1, 0, .1), s.unit(0, 1, .1)]), ["A", "B"], q, 1)
    assert e.calls == [("query", q)] and got[0][0] == "B"


# ── k02 질문의 임베딩은 색인을 따른다 ────────────────────────────────
TWO = {"bge-m3": {("query", "질문"): s.unit(0, 1)}, "qwen3-0.6b": {("query", "질문"): s.unit(1, 0)}}


def test_k02_query_follows_the_index():
    opened = bug("k02_open").Opened({"embedding": {"model": "bge-m3", "normalize": True}}, np.stack([s.unit(1, .1), s.unit(.1, 1)]), ["A", "B"], s.maker(TWO, "qwen3-0.6b"))
    assert opened.search("질문", 1)[0][0] == "B"


def test_k02_other_settings_stop_before_searching():
    """이름을 줘도 다른 모델을 만들어 오는 공장이다. 받은 것을 확인해야 한다."""
    stubborn = lambda model=None: s.TableEmbedder(TWO["qwen3-0.6b"], "qwen3-0.6b")
    with pytest.raises(ValueError):
        bug("k02_open").Opened({"embedding": {"model": "bge-m3", "normalize": True}}, np.stack([s.unit(1, 0)]), ["A"], stubborn).search("질문", 1)


# ── k03 거리 함수 ─────────────────────────────────────────────
@pytest.fixture
def chroma():
    import chromadb
    return chromadb.EphemeralClient(), f"k03-{uuid.uuid4().hex[:8]}"


def test_k03_scores_are_cosine(chroma):
    m = bug("k03_chroma")
    c = m.open_collection(*chroma)
    c.add(ids=["x", "y"], embeddings=[[1.0, 0.0], [0.6, 0.8]])
    assert m.similar(c, [0.8, 0.6], 2) == [("y", 0.96), ("x", 0.8)]


def test_k03_old_collection_with_another_distance_is_refused(chroma):
    client, name = chroma
    client.get_or_create_collection(name, embedding_function=None)      # 누군가 기본값으로 먼저 만들었다
    with pytest.raises(ValueError):
        bug("k03_chroma").open_collection(client, name)


# ── k04 근거마다 한 번, 합쳐서 ────────────────────────────────────
A, B = ("D2", (100, 180)), ("D4", (0, 50))


def test_k04_overlapping_pieces_count_once():
    assert bug("k04_recall").recall_at([[A], [B]], [{"doc": "D2", "span": [80, 200]}, {"doc": "D2", "span": [90, 260]}], 2) == 0.5


def test_k04_evidence_split_in_two_is_found():
    assert bug("k04_recall").recall_at([[A]], [{"doc": "D2", "span": [60, 140]}, {"doc": "D2", "span": [130, 220]}], 2) == 1.0


def test_k04_a_gap_is_not_covered():
    assert bug("k04_recall").recall_at([[A]], [{"doc": "D2", "span": [60, 120]}, {"doc": "D2", "span": [150, 220]}], 2) == 0.0


# ── k05 사라진 조각과 바뀐 값 ─────────────────────────────────────
def test_k05_old_pieces_leave_the_store():
    store = s.DictStore(s.Row("F02 Q07", "t1", "m1"), s.Row("F02 Q07-2", "t2", "m1"))
    bug("k05_sync").sync(store, [s.Row("F02 Q07", "t3", "m1")])
    assert set(store.rows) == {"F02 Q07"}


def test_k05_narrowed_audience_reaches_the_store():
    store = s.DictStore(s.Row("D4 제1조", "t1", "고객", {"audience": "고객"}))
    bug("k05_sync").sync(store, [s.Row("D4 제1조", "t1", "판매자", {"audience": "판매자"})])
    assert store.rows["D4 제1조"].meta["audience"] == "판매자"


# ── k06 날짜의 모양 ───────────────────────────────────────────
def test_k06_one_digit_days_and_months():
    m = bug("k06_posted")
    docs = {"N34": {"date": "2026-12-09"}, "N40": {"date": "2026-12-15"}, "D1": {"date": ""}}
    assert m.posted_by(docs, date(2026, 12, 9)) == ["N34", "D1"]
    assert m.posted_by({"a": {"date": "2027-01-05"}, "b": {"date": "2027-09-30"}}, date(2027, 1, 12)) == ["a"]


def test_k06_another_shape_stops():
    with pytest.raises(ValueError):
        bug("k06_posted").posted_by({"N42": {"date": "2026.12.04"}}, date(2026, 12, 9))


# ── k07 두 검색 모두에 권한을 ────────────────────────────────────
def test_k07_customer_never_sees_seller_documents():
    assert bug("k07_hybrid").Hybrid(s.WhereStore(), s.CHUNKS).search("판매 수수료", 5, session=s.who()) == ["N22 ¶1"]


def test_k07_keyword_search_is_still_used():
    """키워드 검색을 꺼서 고치는 것을 막는다."""
    class Nothing(s.WhereStore):
        def search(self, *a, **k):
            return []
    assert bug("k07_hybrid").Hybrid(Nothing(), s.CHUNKS).search("연말 상담", 5, session=s.who()) == ["N22 ¶1"]


def test_k07_seller_still_sees_them():
    assert set(bug("k07_hybrid").Hybrid(s.WhereStore(), s.CHUNKS).search("판매 수수료", 5, session=s.who("판매자"))) == {"N22 ¶1", "S03 ¶4"}


# ── k08 열쇠에 넣을 것 ─────────────────────────────────────────
def test_k08_seller_result_does_not_reach_a_customer():
    cache = bug("k08_cache").CachedSearch(s.ScopedSearch())
    cache.search("수수료", 5, session=s.who("판매자"))
    assert not any("S03" in x for x in cache.search("수수료", 5, session=s.who()))


def test_k08_new_version_and_another_day_are_searched_again():
    inner = s.ScopedSearch()
    cache = bug("k08_cache").CachedSearch(inner)
    for _ in range(2):
        cache.search("수수료", 5, session=s.who())
    assert inner.calls == 1                                             # 캐시를 꺼서 고치는 것을 막는다
    inner.version = "aaaabbbbcccc"
    cache.search("수수료", 5, session=s.who())
    cache.search("수수료", 5, session=s.who(today=date(2026, 12, 10)))
    assert inner.calls == 3


# ── k09 리랭커가 읽는 글 ───────────────────────────────────────
def test_k09_condition_at_the_end_is_read():
    pool = [{"id": "D2 제8조 ②", "text": "단순 변심 반품은 14일째까지 신청한다."}, {"id": "D3 제4조 ②", "text": s.LONG_RULE}]
    assert bug("k09_rerank").rerank(s.Reranker(), "이벤트 적립금도 돌려받아요?", pool, 1)[0] == ["D3 제4조 ②"]


def test_k09_truncated_pairs_are_recorded():
    pool = [{"id": "S04 ¶3", "text": "정산 " * 800}, {"id": "D2 제8조", "text": "단순 변심 반품"}]
    assert bug("k09_rerank").rerank(s.Reranker(), "정산은 언제?", pool, 2)[1]["truncated"] == 1


# ── k10 번호표 ───────────────────────────────────────────────
def test_k10_numbers_follow_what_was_put_in():
    m = bug("k10_cite")
    material, numbers = m.ground(s.HITS, best_last=True)
    assert material.startswith('<조각 번호="1">강원')
    assert m.cited("늦습니다[1]. 배송비가 듭니다[2].", numbers) == ["N07 ¶1", "D2 제10조"]


def test_k10_number_that_was_never_given():
    m = bug("k10_cite")
    assert m.cited("[0] 그리고 [4]", m.ground(s.HITS)[1]) == [None, None]
