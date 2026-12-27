"""rag-v5의 색인, 색인의 판, 임베딩할 글과 보여 줄 글(약속 15-1, 15-4)."""
import json
from dataclasses import replace

import pytest

import config
from rag import index
from rag.cache import CachedEmbedder
from rag.selfcheck import selfcheck

WAYS = ("structure-v1", "fixed-300-60", "titled-v1", "small-v1")


@pytest.fixture
def made(some, embedder, monkeypatch):
    def make(way: str, inner=None):
        monkeypatch.setattr(config, "RAG_V5_SPLIT", way)
        return index.build("rag-v5", some, inner or embedder())
    return make


def test_each_way_is_another_version(made, some, embedder):
    built = {way: made(way) for way in WAYS}
    assert len({b.version for b in built.values()}) == 4
    assert {way: b.recipe["splitter"] for way, b in built.items()} == {way: way for way in WAYS}
    old = index.build("rag-v4", some, embedder())
    assert built["structure-v1"].version == old.version                                  # 재료가 모두 같으면 판도 같다
    assert old.recipe["splitter"] == "structure-v1"                                      # 설정을 바꿔도 앞 장의 색인은 그대로다
    for b in built.values():
        assert {k for k in b.recipe if b.recipe[k] != old.recipe[k]} <= {"splitter"}


def test_embedded_and_shown_texts_are_kept_apart(made, embedder):
    inner = embedder()
    built = made("titled-v1", inner)
    sent = [t for _, texts in inner.sent for t in texts]
    assert sent == [c.embed_text for c in built.chunks] != [c.text for c in built.chunks]
    row = next(c for c in built.chunks if c.id == "P12 [표 1] 건조기")
    assert "울 니트" in row.embed_text and "울 니트" not in row.text


def test_saved_index_comes_back_whole(made):
    for way in ("titled-v1", "small-v1"):
        built = made(way)
        index.save(built)
        back = index.load("rag-v5", built.version)
        assert [(c.id, c.text, c.embed_text, c.parent and (c.parent["where"], list(c.parent["span"]), c.parent["text"])) for c in back.chunks] == \
               [(c.id, c.text, c.embed_text, c.parent and (c.parent["where"], list(c.parent["span"]), c.parent["text"])) for c in built.chunks]


def test_index_of_an_earlier_chapter_is_readable(some, embedder, folders):
    built = index.build("rag-v4", some, embedder())
    folder = index.save(built)
    path = folder / "chunks.jsonl"                                                       # 4장의 파일에는 다섯 칸만 있었다
    lines = [{k: v for k, v in json.loads(line).items() if k in ("id", "doc", "where", "text", "span")} for line in path.read_text(encoding="utf-8").splitlines()]
    path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8", newline="\n")
    meta = json.loads((folder / "index.json").read_text(encoding="utf-8"))
    import hashlib
    meta["files"]["chunks.jsonl"] = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    (folder / "index.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    assert [c.embed_text for c in index.load("rag-v4", built.version).chunks] == [c.text for c in built.chunks]


def test_plan_counts_the_text_it_will_send(some, embedder, monkeypatch):
    plans = {}
    for way in WAYS:
        monkeypatch.setattr(config, "RAG_V5_SPLIT", way)
        plans[way] = index.plan("rag-v5", some, CachedEmbedder(embedder("free", provider="ollama")))
    assert plans["titled-v1"]["chunks"] == plans["structure-v1"]["chunks"]
    assert plans["titled-v1"]["tokens"] > plans["structure-v1"]["tokens"]                # 제목의 글자도 보낸다
    assert plans["small-v1"]["chunks"] > plans["structure-v1"]["chunks"] > plans["fixed-300-60"]["chunks"]


def test_selfcheck_uses_the_same_text(made, embedder):
    built = made("titled-v1")
    assert selfcheck(built, embedder()) == []
    bare = embedder().embed([c.text for c in built.chunks], kind="document").vectors      # 제목을 빠뜨리고 만든 벡터
    assert selfcheck(replace(built, vectors=bare), embedder())


def test_command_shows_the_plan(command, monkeypatch, folders):
    monkeypatch.setattr(config, "RAG_V4_EMBED", "ollama/bge-m3")
    monkeypatch.setattr(config, "HERE", folders)
    for way, numbers in {"fixed-300-60": ("1,191", "1,184"), "titled-v1": ("2,733", "2,721"), "small-v1": ("3,462", "3,443")}.items():
        monkeypatch.setattr(config, "RAG_V5_SPLIT", way)
        code, out = command("rag.index", "rag-v5", "--plan")
        assert code == 0 and way in out and all(n in out for n in numbers), out
    monkeypatch.setattr(config, "RAG_V5_SPLIT", "no-such-way")
    assert command("rag.index", "rag-v5", "--plan")[0] != 0


def test_fake_target():
    from targets import make_target
    target = make_target("rag-v5", fake=True)
    assert target.name == "rag-v5" and target.settings()["retrieval"]["splitter"] == config.RAG_V5_SPLIT
