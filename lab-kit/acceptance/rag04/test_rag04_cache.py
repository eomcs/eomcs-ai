"""임베딩 캐시와 이어 하기(약속 14-3)."""
import numpy as np
import pytest

import config
from rag.cache import CachedEmbedder, cache_key
from rag.embedding import EmbedError

SECRET = "김하늘님의 전화번호는 010-1234-5678"


def test_everything_that_changes_the_vector_is_in_the_key():
    base = {"provider": "ollama", "model": "m", "normalize": True, "inputs": {"query": "q: ", "document": ""}}
    keys = {cache_key(*args) for args in (
        (base, "document", "가"), (base, "query", "가"), (base, "document", "나"), (base | {"model": "n"}, "document", "가"),
        (base | {"provider": "file"}, "document", "가"), (base | {"inputs": {"query": "", "document": ""}}, "document", "가"),
        (base | {"dimensions": 256}, "document", "가"))}
    assert len(keys) == 7
    assert cache_key(dict(reversed(base.items())), "document", "가") == cache_key(base, "document", "가")   # 적은 차례는 상관없다


def test_same_text_is_computed_once_and_order_is_kept(embedder):
    texts, plain = ["가나다", "라마바", "가나다", "사아자"], embedder()
    first, inner = plain.embed(texts, kind="document"), embedder()
    got = CachedEmbedder(inner).embed(texts, kind="document")
    assert inner.sent == [("document", ["가나다", "라마바", "사아자"])]
    assert np.allclose(got.vectors, first.vectors) and got.vectors.dtype == np.float32
    assert (got.cached, got.tokens) == (1, 3) and got.cost_usd == pytest.approx(0.003)
    again = CachedEmbedder(inner).embed(texts[::-1], kind="document")
    assert len(inner.sent) == 1 and np.allclose(again.vectors, first.vectors[::-1])
    assert (again.cached, again.tokens, again.cost_usd) == (4, 0, 0.0)          # 이번에 쓴 것만 센다


def test_question_and_document_never_share_a_vector(embedder):
    cache = CachedEmbedder(embedder())
    a, b = (cache.embed(["가나다"], kind=k).vectors for k in ("document", "query"))
    assert not np.allclose(a, b)
    assert np.allclose(cache.embed(["가나다"], kind="document").vectors, a)


def test_another_model_does_not_reuse(embedder):
    CachedEmbedder(embedder("one")).embed(["가나다"], kind="document")
    two = embedder("two")
    CachedEmbedder(two).embed(["가나다"], kind="document")
    assert len(two.sent) == 1


def test_broken_at_the_third_batch_goes_on_from_there(embedder, monkeypatch):
    monkeypatch.setattr(config, "EMBED_BATCH", 2)
    texts, broken = [f"글 {i}번" for i in range(9)], embedder(fail_at=3)
    with pytest.raises(EmbedError) as raised:
        CachedEmbedder(broken).embed(texts, kind="document")
    assert "4개" in str(raised.value) and "글 4번" not in str(raised.value)
    assert raised.value.tokens == 4 and raised.value.cost_usd == pytest.approx(0.004)   # 이미 쓴 값
    healthy = embedder()
    assert CachedEmbedder(healthy).missing(texts, "document") == texts[4:]
    got = CachedEmbedder(healthy).embed(texts, kind="document")
    assert [t for _, part in healthy.sent for t in part] == texts[4:] and all(len(part) <= 2 for _, part in healthy.sent)
    assert np.allclose(got.vectors, embedder().embed(texts, kind="document").vectors)


def test_text_is_not_kept(embedder, folders):
    CachedEmbedder(embedder()).embed([SECRET], kind="document")
    kept = [p for p in (folders / "cache").rglob("*") if p.is_file()]
    assert kept and all(SECRET.encode() not in p.read_bytes() and b"010-1234" not in p.read_bytes() for p in kept)
