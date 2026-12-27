"""색인이 설정대로인지 보기, 임베딩 견주기(약속 14-5, 14-6)."""
import json
from dataclasses import replace

import numpy as np
import pytest

import config
from rag import index
from rag.selfcheck import selfcheck


@pytest.fixture
def built(some, embedder):
    return index.build("rag-v4", some, embedder())


def test_a_right_index_has_no_problem(built, embedder):
    texts = [c.text for c in built.chunks]
    assert len(set(texts)) < len(texts)                      # 같은 글이 있어 동점이 난다. 문제가 아니다
    inner = embedder()
    assert selfcheck(built, inner) == []
    assert {kind for kind, _ in inner.sent} == {"document"}


def test_silent_faults_are_found(built, embedder):
    v, texts = built.vectors, [c.text for c in built.chunks]
    mixed = v.copy()
    mixed[::10] = embedder("other").embed(texts[::10], kind="document").vectors
    faults = {"한 칸 밀림": np.roll(v, 1, axis=0), "질문용으로 만듦": embedder().embed(texts, kind="query").vectors,
              "10분의 1이 다른 모델": mixed, "길이가 2": v * 2, "벡터가 모자람": v[:-1], "차원이 다름": v[:, :32] / np.linalg.norm(v[:, :32], axis=1, keepdims=True)}
    for name, vectors in faults.items():
        assert selfcheck(replace(built, vectors=vectors), embedder(), sample=10_000), name


def test_the_sample_reaches_the_end(built, embedder):
    v = built.vectors.copy()
    v[-1] = embedder("other").embed([built.chunks[-1].text], kind="document").vectors[0]
    inner = embedder()
    assert selfcheck(replace(built, vectors=v), inner, sample=5)
    assert sum(len(texts) for _, texts in inner.sent) == 5


def test_command_ends_with_failure(embed_server, command, monkeypatch):
    monkeypatch.setattr(config, "RAG_V4_EMBED", "ollama/bge-m3")
    embedder = index.embedder_for("rag-v4")
    good = index.build("rag-v4", index.docs_for("rag-v4"), embedder)
    index.save(good)
    assert command("rag.selfcheck", "rag-v4")[0] == 0
    index.save(replace(good, vectors=np.roll(good.vectors, 1, axis=0)))
    assert command("rag.selfcheck", "rag-v4")[0] != 0


@pytest.fixture
def piece():
    from rag.evidence import Library, locate, print_of
    source, loc = Library.load(edition="clean-ref").sources["P27"], "표1 봉제선 터짐"
    return {"rank": 1, "id": "P27 [표 1] 봉제선 터짐", "doc": "P27", "ver": source.ver, "where": loc, "span": list(locate(source.text, loc)),
            "score": 0.5, "base": print_of(source.text)}


def row(text: str, name: str) -> list[str]:
    [line] = [x for x in text.splitlines() if x.startswith(f"| {name} ")]
    return [c.strip() for c in line.strip("|").split("|")]


def test_one_line_for_each_embedding(write_search, piece):
    from rag.choose import choose
    config.INDEX_RUNS_DIR.mkdir()
    (config.INDEX_RUNS_DIR / "20270201-101010-rag-v4-aaaaaaaaaaaa.json").write_text(json.dumps(
        {"stats": {"dims": 1024, "seconds": 70.4, "embed_cost_usd": 0.0, "embed_cached": 18}}), encoding="utf-8")
    a = write_search("good", {"s065": [piece], "s067": []}, version="aaaaaaaaaaaa", waits=(0.01, 0.03))
    b = write_search("bad", {"s065": [], "s067": []}, version="bbbbbbbbbbbb")
    text = choose([a, b])
    good, bad = row(text, "fake/good"), row(text, "fake/bad")
    assert good[1:5] == ["2", "0.50", "0.50", "0.50"] and bad[1:5] == ["2", "0.00", "0.00", "0.00"]
    assert "1024" in good and any("70초" in c for c in good) and "20ms" in good
    assert "모름" in bad                                       # 만든 기록이 없으면 0초가 아니라 모름이다


def test_only_the_embedding_may_differ(write_search):
    from rag.choose import choose
    a = write_search("one", {"s065": []})
    with pytest.raises(ValueError, match="기준 글"):
        choose([a, write_search("two", {"s065": []}, text_edition="raw")])
    with pytest.raises(ValueError):
        choose([a, write_search("two", {"s065": []}, searchset_hash="000000000000")])


def test_holdout_is_totals_only(write_search, piece):
    from rag.choose import choose
    a, b = (write_search(name, {"s062": [], "s065": [piece]}) for name in ("one", "two"))
    assert row(choose([a, b]), "fake/one")[1] == "1" and row(choose([a, b]), "fake/one")[2] == "1.00"
    held = choose([a, b], holdout=True)
    assert row(held, "fake/one")[1:3] == ["1", "0.00"] and "s062" not in held
