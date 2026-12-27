"""질문용과 문서용의 앞말, 색인마다의 임베딩(약속 14-1, 14-2)."""
import hashlib

import numpy as np
import pytest

import config
from rag.embedding import EmbedError, make_embedder

INSTRUCT = "Instruct: Given a customer question, retrieve store documents that answer the question\nQuery:"


def test_the_prefix_goes_with_the_kind(embed_server):
    qwen = make_embedder("ollama/qwen3-embedding:0.6b")
    qwen.embed(["환불돼요?"], kind="query")
    qwen.embed(["환불은 14일"], kind="document")
    make_embedder("ollama/bge-m3").embed(["환불돼요?"], kind="query")
    assert [r["input"] for r in embed_server.requests] == [[INSTRUCT + "환불돼요?"], ["환불은 14일"], ["환불돼요?"]]


def test_settings_tell_the_prefix(monkeypatch):
    assert config.EMBED_INPUTS["e5-small"] == {"query": "query: ", "document": "passage: "}
    said = make_embedder("ollama/qwen3-embedding:0.6b").settings()
    assert said["inputs"] == {"query": INSTRUCT, "document": ""} and said["model"] == "qwen3-embedding:0.6b"
    monkeypatch.setitem(config.EMBED_INPUTS, "qwen3-embedding:0.6b", {"query": "질문: ", "document": ""})
    assert make_embedder("ollama/qwen3-embedding:0.6b").settings() != said


def test_models_without_a_prefix_keep_their_old_settings():
    """앞 장의 색인을 다시 만들게 하지 않는다."""
    assert make_embedder("ollama/bge-m3").settings() == {"provider": "ollama", "model": "bge-m3", "normalize": True}


def test_file_route_looks_up_what_would_be_sent(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path)
    key = lambda kind, sent: hashlib.sha256(f"{kind}\n{sent}".encode()).hexdigest()
    np.savez(tmp_path / "vectors-e5-small.npz", keys=np.array([key("document", "passage: 가"), key("query", "query: 가")]),
             vectors=np.array([[3.0, 4.0], [0.0, 2.0]], dtype=np.float16))
    e5 = make_embedder("file/e5-small")
    assert np.allclose(e5.embed(["가"], kind="document").vectors, [[0.6, 0.8]])
    assert np.allclose(e5.embed(["가"], kind="query").vectors, [[0.0, 1.0]])


def test_name_is_route_and_model(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "openai")
    monkeypatch.setattr(config, "EMBED_MODEL", "priced")
    assert make_embedder().settings()["model"] == "priced"
    assert make_embedder("voyage/voyage-4").settings()["provider"] == "voyage"
    for bad in ("bge-m3", "ollama/", "nowhere/bge-m3"):
        with pytest.raises(EmbedError):
            make_embedder(bad)


def test_each_index_has_its_own_embedding(monkeypatch):
    from rag.index import embedder_for
    monkeypatch.setattr(config, "EMBED_PROVIDER", "openai")
    monkeypatch.setattr(config, "EMBED_MODEL", "priced")
    monkeypatch.setattr(config, "RAG_V4_EMBED", "ollama/bge-m3")
    assert [embedder_for(n).settings()["model"] for n in ("rag-v1", "rag-v2", "rag-v3", "rag-v4")] == ["priced"] * 3 + ["bge-m3"]
