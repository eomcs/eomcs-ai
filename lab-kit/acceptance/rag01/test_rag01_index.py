"""RAG 1장 인수 테스트: 색인과 검색(약속 파일 11-3, 11-5, 11-6)."""
import copy
import json
from dataclasses import replace

import numpy as np
import pytest

import config
from rag import index as rag_index
from rag import registry
from rag.search import VectorSearch


def test_only_customer_documents_are_inside(built):
    assert sorted(built.recipe["docs"]) == ["D1", "D2", "D3", "D4", "D5", "D6", "D8"]
    assert {c.doc for c in built.chunks} == set(built.recipe["docs"])
    everything = "\n".join(c.text for c in built.chunks)
    assert "10.8%" not in everything and "페널티" not in everything     # 판매자용 D7에만 있는 말
    with pytest.raises(ValueError):
        rag_index.docs_for("nothing")


def test_articles_and_rows(built):
    texts = {c.id: c for c in built.chunks}
    assert len(texts) == len(built.chunks) == built.vectors.shape[0] == built.stats["chunks"] == 656
    row = texts["D8 [별표 2] P-0074"]
    assert "하루픽업 보관함 목록" in row.text and "운영 시간: 06:00~24:00" in row.text and "P-0075" not in row.text
    assert (row.doc, row.where) == ("D8", "[별표 2] P-0074")
    assert "14일째" in texts["D2 제8조"].text and "제9조(" not in texts["D2 제8조"].text
    assert max(len(c.text) for c in built.chunks) < 1_000             # 표 전체가 한 조각이 되지 않았다


def test_version_follows_the_recipe(built, embedder):
    docs = rag_index.docs_for("rag-v1")
    version = lambda docs, e: rag_index.version_of(rag_index.recipe_of(docs, e))
    assert built.version == version(docs, embedder()) == version(docs[::-1], embedder())
    assert version(docs, embedder(model="other")) != built.version
    for change in ({"sha": "0" * 12}, {"audience": "판매자"}, {"status": "폐지"}):
        assert version([replace(docs[0], **change), *docs[1:]], embedder()) != built.version, change


def test_saved_index_is_the_same(built):
    folder = rag_index.save(built)
    assert folder == config.INDEX_DIR / f"rag-v1-{built.version}"
    again = rag_index.load("rag-v1", built.version)
    assert again.recipe == built.recipe and again.chunks == built.chunks and np.array_equal(again.vectors, built.vectors)


def test_broken_index_is_not_read(built):
    folder = rag_index.save(built)
    (folder / "chunks.jsonl").write_text(
        "\n".join((folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines()[:-1]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError):
        rag_index.load("rag-v1", built.version)                      # 복사하다 끊겼거나 섞였다
    (folder / "index.json").unlink()
    with pytest.raises(FileNotFoundError):
        rag_index.load("rag-v1", built.version)                      # 만들다 멈췄다


def test_old_index_is_not_used_after_a_change(built, embedder):
    rag_index.save(built)
    assert rag_index.current("rag-v1", embedder()).version == built.version
    with pytest.raises(FileNotFoundError):
        rag_index.current("rag-v1", embedder(model="other"))         # 다른 모델의 색인으로 찾지 않는다


# ── 검색 ─────────────────────────────────────────────────────
def test_nearest_first_and_the_question_is_a_query(built, embedder):
    e = embedder(tokens=9, cost_usd=0.002)
    found = VectorSearch(built, e).search("서울 마포구 대학가점", 3)
    assert e.sent == [("query", ["서울 마포구 대학가점"])]
    assert [h.rank for h in found.hits] == [1, 2, 3] and found.hits[0].chunk.id == "D8 [별표 2] P-0074"
    question = e.embed(["서울 마포구 대학가점"], kind="query").vectors[0]
    best = np.sort(built.vectors @ question)[::-1][:3]
    assert [h.score for h in found.hits] == pytest.approx(best.tolist(), abs=1e-3)   # 모든 조각과 견주었다
    assert found.hits[0].doc["title"] == "하루픽업 보관함 목록" and found.hits[0].doc["audience"] == "고객"
    assert (found.query, found.embed_tokens, found.embed_cost_usd) == ("서울 마포구 대학가점", 9, 0.002)


def test_there_is_always_an_answer(built, embedder):
    """규정집에 없는 것을 물어도 결과는 비지 않는다. 그래서 '찾았다'는 '맞다'가 아니다."""
    search = VectorSearch(built, embedder())
    assert len(search.search("우주선도 파나요?", 3).hits) == 3 and len(search.search("우주선도 파나요?", 5).hits) == 5


def test_different_embedding_is_refused(built, embedder):
    with pytest.raises(ValueError):
        VectorSearch(built, embedder(model="other"))


def test_settings_say_what_was_searched(built, embedder):
    s = VectorSearch(built, embedder()).settings()
    marks = {d.id: d.sha for d in registry.customer_docs(registry.build([registry.HANDBOOK])[0])}
    assert (s["index"], s["version"], s["docs"], s["chunks"]) == ("rag-v1", built.version, marks, 656)
    assert s["embedding"]["model"] == "fake-letters" and json.dumps(s, ensure_ascii=False)
    assert copy.deepcopy(s) == s


def test_command_builds_once_and_leaves_a_record(run_python, tmp_path):
    code = """
import os, runpy, sys
from pathlib import Path
import config, rag.embedding
from rag.fakes import HashEmbedder
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.INDEX_DIR, config.INDEX_RUNS_DIR, config.EMBED_LOG_PATH = tmp / "index", tmp / "index-runs", tmp / "embed.jsonl"
config.HERE = tmp
rag.embedding.make_embedder = HashEmbedder
sys.argv = ["rag.index", "rag-v1"]
runpy.run_module("rag.index", run_name="__main__")
"""
    for _ in range(2):
        done = run_python(code)
        assert done.returncode == 0, done.stdout + done.stderr
    [record] = (tmp_path / "index-runs").glob("*.json")               # 같은 판은 다시 만들지 않는다
    data, [folder] = json.loads(record.read_text(encoding="utf-8")), list((tmp_path / "index").iterdir())
    assert folder.name == f"rag-v1-{data['version']}" and data["version"] in done.stdout
    assert data["stats"]["chunks"] == 656 and {"embed_tokens", "embed_cost_usd", "seconds", "built"} <= data["stats"].keys()
