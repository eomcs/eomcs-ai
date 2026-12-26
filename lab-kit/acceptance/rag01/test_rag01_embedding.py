"""RAG 1장 인수 테스트: 임베딩(약속 파일 11-4). 가짜 서버가 답한다."""
import hashlib
import json

import numpy as np
import pytest

import config
from rag.embedding import EmbedError, make_embedder

SECRET = "김하늘 010-1234-5678"


def lines():
    path = config.EMBED_LOG_PATH
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_batches_order_length_and_cost(embed_server, make, monkeypatch):
    monkeypatch.setattr(config, "EMBED_BATCH", 2)
    texts = ["가나다", "라마바", "사아자", "차카타", "파하가"]
    got = make("voyage", "priced").embed(texts, kind="document")
    assert [r["input"] for r in embed_server.requests] == [texts[:2], texts[2:4], texts[4:]]
    assert got.vectors.shape[0] == 5 and got.vectors.dtype == np.float32
    assert np.allclose(np.linalg.norm(got.vectors, axis=1), 1)
    one_by_one = [make("voyage", "priced").embed([t], kind="document").vectors[0] for t in texts]
    assert np.allclose(got.vectors, one_by_one)                       # 서버가 거꾸로 보내도 보낸 차례대로다
    assert got.tokens == 50 and got.cost_usd == pytest.approx(50 * 0.10 / 1_000_000)


def test_long_text_is_never_cut_silently(embed_server, make):
    make("ollama", "bge-m3").embed(["가"], kind="query")
    make("voyage", "priced").embed(["가"], kind="query")
    make("voyage", "priced").embed(["가"], kind="document")
    ollama, query, document = embed_server.requests
    assert ollama["truncate"] is False and "input_type" not in ollama
    assert query["truncation"] is False and (query["input_type"], document["input_type"]) == ("query", "document")
    assert embed_server.keys == [None, "Bearer fake-voyage-key", "Bearer fake-voyage-key"]


def test_openai_shape(embed_server, make):
    got = make("openai", "no-price").embed(["가", "나"], kind="query")
    assert embed_server.requests == [{"model": "no-price", "input": ["가", "나"]}]
    assert embed_server.keys == ["Bearer fake-openai-key"]
    assert got.tokens == 20 and got.cost_usd is None                  # 단가를 모르면 0원이 아니라 모름이다


def test_local_model_costs_nothing(embed_server, make):
    got = make("ollama", "bge-m3").embed(["가", "나"], kind="query")
    assert got.tokens == 20 and got.cost_usd == 0.0


BAD = {
    "http-400": (400, lambda body: {"error": "too long: " + body["input"][0]}),   # 보낸 글을 되돌려 주는 서버
    "http-500": (500, lambda body: b"oops " + body["input"][0].encode()),
    "not-json": (200, b"<html>"),
    "no-data": (200, {}),
    "null": (200, {"data": None}),
    "too-few": (200, {"data": [], "usage": {"total_tokens": 1}}),
    "same-index": (200, {"data": [{"index": 0, "embedding": [1.0, 0.0]}, {"index": 0, "embedding": [0.0, 1.0]}]}),
    "zero": (200, {"data": [{"index": 0, "embedding": [0.0, 0.0]}, {"index": 1, "embedding": [1.0, 0.0]}]}),
    "nan": (200, b'{"data": [{"index": 0, "embedding": [NaN, 1]}, {"index": 1, "embedding": [1, 0]}]}'),
    "uneven": (200, {"data": [{"index": 0, "embedding": [1.0]}, {"index": 1, "embedding": [1.0, 0.0]}]}),
}


@pytest.mark.parametrize("name", BAD)
def test_every_failure_is_an_embed_error_without_the_text(embed_server, make, name):
    embed_server.replies.append(BAD[name])
    with pytest.raises(EmbedError) as raised:
        make("voyage", "priced").embed([SECRET, "둘째 글"], kind="query")
    log = config.EMBED_LOG_PATH.read_text(encoding="utf-8")
    assert SECRET not in str(raised.value) and SECRET not in log and "010-1234" not in log
    [line] = lines()
    assert line["ok"] is False and line["error"] and line["texts"] == 2


def test_failure_carries_the_cost_already_paid(embed_server, make, monkeypatch):
    monkeypatch.setattr(config, "EMBED_BATCH", 1)
    embed_server.replies += [(200, None), (200, {"data": [{"index": 0, "embedding": [0.0, 0.0]}], "usage": {"total_tokens": 5}})]
    with pytest.raises(EmbedError) as raised:
        make("voyage", "priced").embed(["가나", "다라"], kind="document")
    assert raised.value.tokens == 15 and raised.value.cost_usd == pytest.approx(15 * 0.10 / 1_000_000)


def test_no_server_and_no_key(embed_server, make, monkeypatch):
    monkeypatch.delenv("VOYAGE_API_KEY")
    with pytest.raises(EmbedError, match="VOYAGE_API_KEY") as raised:
        make("voyage", "priced").embed(["가"], kind="query")
    assert embed_server.requests == [] and raised.value.__class__ is EmbedError
    monkeypatch.setattr(config, "EMBED_URLS", {"ollama": "http://127.0.0.1:9/api/embed"})
    with pytest.raises(EmbedError) as raised:
        make("ollama", "bge-m3").embed([SECRET], kind="query")
    assert SECRET not in str(raised.value) and raised.value.cost_usd is None


def test_log_has_counts_only(embed_server, make):
    make("voyage", "priced").embed([SECRET, "둘째 글"], kind="query")
    [line] = lines()
    assert (line["provider"], line["model"], line["kind"], line["texts"], line["ok"]) == ("voyage", "priced", "query", 2, True)
    assert line["input_tokens"] == 20 and line["cost_usd"] == pytest.approx(0.000002)
    assert SECRET not in json.dumps(line, ensure_ascii=False) and "fake-voyage-key" not in json.dumps(line)


def test_vectors_from_the_file(tmp_path, make, monkeypatch):
    monkeypatch.setattr(config, "VECTOR_DIR", tmp_path)
    key = lambda kind, text: hashlib.sha256(f"{kind}\n{text}".encode()).hexdigest()
    np.savez(tmp_path / "vectors-tiny.npz", keys=np.array([key("document", "가"), key("query", "가")]),
             vectors=np.array([[3.0, 4.0], [0.0, 2.0]], dtype=np.float16))
    embedder = make("file", "tiny")
    assert np.allclose(embedder.embed(["가"], kind="document").vectors, [[0.6, 0.8]])
    got = embedder.embed(["가"], kind="query")
    assert np.allclose(got.vectors, [[0.0, 1.0]]) and got.cost_usd == 0.0 and got.tokens is None
    with pytest.raises(EmbedError) as raised:
        embedder.embed(["가", SECRET], kind="query")
    assert SECRET not in str(raised.value)
    with pytest.raises(EmbedError):
        make("file", "none")


def test_unknown_provider(monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "nowhere")
    with pytest.raises((EmbedError, ValueError, SystemExit)):
        make_embedder()
