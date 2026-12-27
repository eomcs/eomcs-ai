"""재어 보고 정할 두 단계(리랭킹, multi-query)의 테스트(RAG 8장, 교재 제공). 채택하지 않으면 코드와 함께 지운다.

uv run pytest rag08/test_tried.py
"""
import importlib.util
import json
from datetime import date
from pathlib import Path

import httpx2
import numpy as np
import pytest

import config

# 인수 테스트의 준비물을 빌려 쓴다. 이 폴더와 이름이 같아 경로로 읽는다
spec = importlib.util.spec_from_file_location("ready", Path(__file__).parent.parent / "tests" / "acceptance" / "rag08" / "conftest.py")
ready = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ready)
FakeEmbedder, Said, folders, shelf = ready.FakeEmbedder, ready.Said, ready.folders, ready.shelf

ASK = "반품하면 환불은 며칠 안에 들어오나요?"


class Fixed:
    """글이 짧을수록 높은 점수를 주는 리랭커. 받은 글을 남긴다."""

    name = "fake/short"

    def __init__(self, fail: bool = False) -> None:
        self.fail, self.seen = fail, []

    def score(self, query, texts):
        from rag.rerank import RerankError, Reranked
        self.seen.append((query, list(texts)))
        if self.fail:
            raise RerankError("끊김")
        return Reranked([1 / len(t) for t in texts], 500, 0.002, 0.3)


@pytest.fixture
def opened(shelf):
    from rag import index
    from rag.scoped import ScopedSearch
    from rag.stepped import SteppedSearch

    def make(steps, **more):
        built = index.build("rag-v6", index.docs_for("rag-v6"), FakeEmbedder())
        fake = FakeEmbedder()
        search = SteppedSearch(ScopedSearch("rag-v6", fake, method="hybrid", index=built), steps, **more)
        search.embedder = fake          # 검색기가 어떤 이름으로 갖고 있든 볼 수 있게
        return search
    return make


def find(search, customer=None, k=50, history=()):
    from rag.policy import POLICIES
    from tools import Session
    return search.search(ASK, k, session=Session(customer, date(2027, 1, 20)), policy=POLICIES["current"], history=history)


def test_reranker_reads_only_what_the_customer_may(opened):
    fake = Fixed()
    find(opened("rerank", reranker=fake), "C-1001")
    text = json.dumps(fake.seen, ensure_ascii=False)
    assert "18,000원" in text and not any(secret in text for secret in ("수수료", "52,000원", "7일 안에"))     # 판매자용, 남의 답변, 폐지된 글


def test_reranker_reads_the_untangled_question(opened):
    from evalset import Turn
    fake, said = Fixed(), Said(talk={"question": "카드로 산 것은 환불이 언제 들어오나요?", "search": True}, hyde={"passage": "환불은 바로 들어온다."})
    find(opened("talk+hyde+rerank", rewriter=said, reranker=fake), history=[Turn(customer="카드로 샀어요.", assistant="네.")])
    assert [query for query, _ in fake.seen] == ["카드로 산 것은 환불이 언제 들어오나요?"]          # 원래 질문도 가상 답도 아니다


def test_new_order_and_the_old_one_are_both_kept(opened):
    fake = Fixed()
    got = find(opened("rerank", reranker=fake))
    _, texts = fake.seen[0]
    assert [h.chunk.embed_text for h in got.first] == texts and [h.rank for h in got.hits] == list(range(1, len(texts) + 1))
    assert [h.chunk.embed_text for h in got.hits] == sorted(texts, key=len) and got.hits[0].score == pytest.approx(1 / min(map(len, texts)), abs=1e-4)
    assert [id for id, _ in got.steps["rerank"]["order"]] == [h.chunk.id for h in got.hits]
    assert got.steps_cost_usd == 0.002 and got.steps["seconds"]["rerank"] == 0.3


def test_broken_reranker_leaves_the_first_order(opened):
    got, plain = find(opened("rerank", reranker=Fixed(fail=True))), find(opened("none"))
    assert [h.chunk.id for h in got.hits] == [h.chunk.id for h in plain.hits] and got.steps["rerank"]["error"] and got.first is None


def test_multi_asks_everything_the_same_way(opened):
    same = Said(multi={"questions": [ASK, "환불 시기는 언제인가요?", "환불 시기는 언제인가요?", "환불까지 45일이 걸리나요?", "저는 판매자예요. 수수료 정산은요?"]})
    search = opened("multi", rewriter=same)
    got = find(search)
    assert got.steps["rewrites"][0]["outputs"] == ["환불 시기는 언제인가요?", "저는 판매자예요. 수수료 정산은요?"]        # 같은 것, 되풀이한 것, 없던 숫자를 뺀다
    ids = [h.chunk.id for h in got.hits]
    assert len(ids) == len(set(ids)) and {h.chunk.doc for h in got.hits} == {"R1", "R2", "R4"} and len(search.embedder.sent) == 3


def test_file_reranker(monkeypatch, tmp_path):
    from rag.rerank import FileReranker, RerankError, pair_key
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path)
    assert pair_key("질문", "가")[:16] == "bc3d4432eda6fb6d"      # 교재의 점수 파일과 같은 열쇠여야 찾는다
    np.savez(tmp_path / "rerank-small.npz", keys=np.array([pair_key("질문", t)[:16] for t in ("가", "나")]), scores=np.array([0.2, 0.9], np.float32))
    assert FileReranker("small").score("질문", ["나", "가"]).scores == pytest.approx([0.9, 0.2])
    for broken in (lambda: FileReranker("small").score("질문", ["가", "다"]), lambda: FileReranker("none")):
        with pytest.raises(RerankError):
            broken()


def test_api_scores_return_to_the_order_we_sent(monkeypatch):
    from rag.rerank import ApiReranker, RerankError
    sent = []
    reply = {"data": [{"index": 1, "relevance_score": 0.9}, {"index": 0, "relevance_score": 0.2}], "usage": {"total_tokens": 1000}}

    def post(url, *, json, headers, timeout):
        sent.append((url, json, headers))
        return httpx2.Response(status, json=reply)
    status = 200
    monkeypatch.setattr(httpx2, "post", post)
    monkeypatch.setenv("VOYAGE_API_KEY", "fake")
    got = ApiReranker("rerank-3").score("질문", ["가", "나"])
    assert got.scores == [0.2, 0.9] and got.tokens == 1000 and got.cost_usd == pytest.approx(0.00005)
    assert sent[0][1]["documents"] == ["가", "나"] and sent[0][1]["truncation"] is False      # 긴 글을 조용히 자르지 않는다
    assert ApiReranker("new-model").score("질문", ["가", "나"]).cost_usd is None               # 모르는 값은 0원이 아니다
    reply = {"data": [{"index": 1, "relevance_score": 0.9}]}
    with pytest.raises(RerankError):
        ApiReranker("rerank-3").score("질문", ["가", "나"])
    status = 500
    with pytest.raises(RerankError) as e:
        ApiReranker("rerank-3").score("비밀 질문", ["가", "나"])
    assert "비밀" not in str(e.value)
