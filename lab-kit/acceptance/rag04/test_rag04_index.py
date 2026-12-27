"""rag-v4의 색인, 만들기 전의 어림, 색인의 판(약속 14-4)."""
import json
import sqlite3
from contextlib import closing
from dataclasses import replace

import pytest

import config
from rag import index
from rag.cache import CachedEmbedder


def rows_in(path) -> int:
    """캐시 파일의 모든 표에 든 줄의 수."""
    with closing(sqlite3.connect(path)) as db:
        tables = [n for n, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]
        return sum(db.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in tables)


def test_only_the_embedding_differs(some, embedder):
    assert {d.id for d in index.docs_for("rag-v4")} == {d.id for d in index.docs_for("rag-v3")}
    v3, v4 = index.build("rag-v3", some, embedder("one")), index.build("rag-v4", some, CachedEmbedder(embedder("two")))
    assert [(c.id, c.text) for c in v3.chunks] == [(c.id, c.text) for c in v4.chunks]
    assert {k for k in v3.recipe if v3.recipe[k] != v4.recipe[k]} == {"embedding"} and v3.version != v4.version


def test_what_changes_the_version(some, embedder, monkeypatch):
    version = lambda docs, e: index.version_of(index.recipe_of(docs, e, "rag-v4"))
    base = version(some, embedder())
    assert version(list(reversed(some)), CachedEmbedder(embedder())) == base            # 차례와 캐시는 판을 바꾸지 않는다
    changed = [replace(some[0], status="폐지"), replace(some[0], audience="내부"), replace(some[0], title="다른 제목")]
    others = [version([d, *some[1:]], embedder()) for d in changed]
    others += [version(some[1:], embedder()), version(some, embedder("two")), version(some, embedder(inputs={"query": "q: ", "document": ""}))]
    assert len({base, *others}) == 7


def test_plan_counts_and_sends_nothing(some, embedder, monkeypatch):
    monkeypatch.setattr(config, "EMBED_PRICES", {"priced": 0.10})
    remote = embedder("priced", provider="voyage")
    p = index.plan("rag-v4", some, CachedEmbedder(remote))
    texts = [c.text for c in index.build("rag-v3", some, embedder()).chunks]
    unique = set(texts)
    assert remote.sent == [] and p["chunks"] == len(texts) > p["todo"] == len(unique)   # 같은 글은 한 번만 계산한다
    assert p["tokens"] == pytest.approx(sum(map(len, unique)) / config.CHARS_PER_TOKEN, rel=0.01)
    assert p["cost_usd"] == pytest.approx(p["tokens"] * 0.10 / 1_000_000)
    assert index.plan("rag-v4", some, CachedEmbedder(embedder("free", provider="ollama")))["cost_usd"] == 0
    assert index.plan("rag-v4", some, CachedEmbedder(embedder("new", provider="openai")))["cost_usd"] is None    # 모르면 0이 아니다
    CachedEmbedder(remote).embed(texts, kind="document")
    after = index.plan("rag-v4", some, CachedEmbedder(remote))
    assert (after["todo"], after["tokens"], after["cost_usd"]) == (0, 0, 0)


def test_unknown_price_stops_before_sending(embed_server, command, monkeypatch, folders):
    monkeypatch.setattr(config, "RAG_V4_EMBED", "openai/no-price")
    code, out = command("rag.index", "rag-v4")
    assert code != 0 and "단가" in out and embed_server.requests == [] and not list(folders.glob("index/*"))


def test_command_plans_then_builds_then_reuses(embed_server, command, monkeypatch, folders):
    monkeypatch.setattr(config, "RAG_V4_EMBED", "ollama/bge-m3")
    monkeypatch.setattr(config, "HERE", folders)
    code, out = command("rag.index", "rag-v4", "--plan")
    assert code == 0 and "2,733" in out and "2,715" in out and embed_server.requests == []
    code, out = command("rag.index", "rag-v4")
    assert code == 0, out
    assert sum(len(r["input"]) for r in embed_server.requests) == 2715
    [record] = (folders / "index-runs").glob("*.json")
    data = json.loads(record.read_text(encoding="utf-8"))
    assert data["stats"]["embed_cached"] == 18 and "embed_cached" not in json.dumps(data["recipe"])
    calls = len(embed_server.requests)
    kept = rows_in(config.EMBED_CACHE_PATH)
    assert kept >= 2715
    code, out = command("rag.search", "--index", "rag-v4", "제 이름은 김하늘인데 환불돼요?")
    assert code == 0 and len(embed_server.requests) == calls + 1                         # 색인은 다시 만들지 않고 질문만 보낸다
    assert rows_in(config.EMBED_CACHE_PATH) == kept                                     # 고객의 질문은 캐시에 넣지 않는다


def test_fake_target():
    from targets import make_target
    target = make_target("rag-v4", fake=True)
    assert target.name == "rag-v4" and target.settings()["retrieval"]["index"] == "rag-v4"
