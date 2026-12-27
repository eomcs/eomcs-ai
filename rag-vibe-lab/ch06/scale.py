"""방해 문서를 늘려 재기(RAG 6장, 교재 제공). 정답은 그대로 두고 관련 없는 문서만 늘린 세 규모에서 같은 질문을 찾는다.

uv run python -m rag06.scale build                     세 규모의 저장소를 만든다(index/scale/). 20초쯤 걸린다
uv run python -m rag06.scale measure                   두 재현율과 시간
uv run python -m rag06.scale measure --ef 10 40 100    Chroma의 탐색 폭을 바꿔 가며(x100만)

언제나 교재의 벡터(file/bge-m3)로 한다. 견주는 것은 임베딩이 아니라 저장소와 규모다. LAB_PG_URL이 있으면 pgvector도 함께 잰다.
"""
import argparse
import hashlib
import json
import shutil
import time
import warnings
from dataclasses import asdict
from pathlib import Path

import numpy as np

import config
from evalset import load_search
from rag import index as rag_index
from rag.chunking import split_with
from rag.embedding import EmbedError, make_embedder
from rag.evidence import Library, marks, parse, piece
from rag.metrics import rank_metrics
from rag.search import Hit
from rag.split import Chunk
from rag.store import metas_of, open_store
from rag.widen import widen
from rag06.expand import make

warnings.filterwarnings("ignore", category=DeprecationWarning)
FILLERS = 977                                                    # 더하면 규정집의 100배가 되는 문서의 수
SIZES = ("x1", "x10", "x100")                                    # 규정집만 · 지금의 문서 모두 · 방해 문서를 더한 것
ROOT = config.INDEX_DIR / "scale"


def fillers() -> tuple[list[Chunk], np.ndarray, dict]:
    """지어낸 문서를 만들어 지금과 같은 방법으로 나누고, 교재가 계산해 둔 벡터를 붙인다."""
    chunks, docs = [], {}
    for n in range(1, FILLERS + 1):
        _, head, body = make(n)
        meta = dict(line.split(": ", 1) for line in head.splitlines() if ": " in line)
        docs[meta["id"]] = {"sha": "0" * 12, "title": meta["title"], "audience": meta["audience"], "status": meta["status"], "base": ""}
        chunks += split_with("small-v1", meta["id"], meta["title"], body.strip())
    order = {text: i for i, text in enumerate(dict.fromkeys(c.embed_text for c in chunks))}
    with np.load(config.VECTOR_DIR / "filler-bge-m3.npz") as saved:
        if str(saved["texts"]) != hashlib.sha256("\n".join(order).encode()).hexdigest()[:12]:
            raise ValueError("방해 문서의 조각이 교재와 다르다. rag/small.py와 rag06/expand.py를 교재의 것으로 되돌린다")
        vectors = saved["vectors"].astype(np.float32)            # 파일을 줄이려고 8비트 정수로 담아 두었다
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    return chunks, vectors[[order[c.embed_text] for c in chunks]], docs


def megabytes(path: Path) -> float:
    return sum(f.stat().st_size for f in ([path] if path.is_file() else path.rglob("*")) if f.is_file()) / 1e6


def kinds() -> list[str]:
    return ["chroma"] + (["pgvector"] if config.PG_URL else [])


def build() -> None:
    embedder = make_embedder("file/bge-m3")
    docs = rag_index.docs_for("rag-v5")
    chunks = rag_index.chunks_of("rag-v5", docs)
    vectors = embedder.embed([c.embed_text for c in chunks], kind="document").vectors
    recipe = rag_index.recipe_of(docs, embedder, "rag-v5")["docs"]
    more, more_vectors, more_docs = fillers()
    book = [i for i, c in enumerate(chunks) if c.doc.startswith("D")]
    sizes = {"x1": ([chunks[i] for i in book], vectors[book]), "x10": (chunks, vectors), "x100": (chunks + more, np.concatenate([vectors, more_vectors]))}
    print("| 규모 | 문서 | 조각 | 벡터 파일 | " + "chroma 채우기 | chroma 크기 |" + (" pgvector 채우기 |" if config.PG_URL else "") + "\n" + "|---" * (6 + bool(config.PG_URL)) + "|")
    for size, (cs, vs) in sizes.items():
        folder = ROOT / size
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        np.save(folder / "vectors.npy", vs)
        (folder / "chunks.jsonl").write_text("".join(json.dumps(asdict(c), ensure_ascii=False) + "\n" for c in cs), encoding="utf-8", newline="\n")
        (folder / "docs.json").write_text(json.dumps(recipe | more_docs, ensure_ascii=False), encoding="utf-8")
        row = f"| {size} | {len({c.doc for c in cs}):,} | {len(cs):,} | {megabytes(folder / 'vectors.npy'):.0f}MB |"
        for kind in kinds():
            store, start = open_store(kind, folder), time.perf_counter()
            store.delete(sorted({c.doc for c in cs}))            # pgvector에는 지난번 것이 남아 있을 수 있다
            store.put(cs, vs, metas_of(cs, recipe | more_docs))
            took = time.perf_counter() - start
            store.close()
            row += f" {took:.1f}초 |" + (f" {megabytes(folder / 'chroma'):.0f}MB |" if kind == "chroma" else "")
        print(row, flush=True)


def measure(widths: list[int]) -> None:
    embedder = make_embedder("file/bge-m3")
    cases, library = load_search(), Library.load(edition=config.CLEAN_EDITION)
    asked = embedder.embed([c.text for c in cases], kind="query").vectors
    book = [i for i, c in enumerate(cases) if not c.holdout and c.docs.status == "근거 있음"
            and all(parse(u).doc.startswith("D") for group in c.docs.required for u in group)]      # 어느 규모에나 정답이 있는 문항
    k, n = config.RAG_TOP_K, config.RAG_CANDIDATES
    print(f"근사의 재현율은 {len(cases)}문항, 근거는 규정집에 정답이 있는 개발용 {len(book)}문항\n")
    print(f"| 규모 | 조각 | 찾는 곳 | 전수 검색의 앞 {n}개를 되찾음 | 모두@{k} | 넣은 것에 모두 | 찾기(중앙값) | 찾기(95%) | 거르며 찾기 |\n" + "|---" * 9 + "|")
    for size in ("x100",) if widths else SIZES:
        folder = ROOT / size
        chunks = {c.id: c for c in (Chunk(**json.loads(line)) for line in (folder / "chunks.jsonl").read_text(encoding="utf-8").splitlines())}
        docs, vectors, ids = json.loads((folder / "docs.json").read_text(encoding="utf-8")), np.load(folder / "vectors.npy"), list(chunks)
        present = sorted({c.doc for c in chunks.values()})
        exact = open_store("numpy", folder)
        exact.put(list(chunks.values()), vectors, metas_of(list(chunks.values()), docs))
        best = [exact.search(q, n) for q in asked]
        runs = [("numpy(전수)", None, None)] + ([(f"chroma({w})", "chroma", w) for w in widths] if widths else [(kind, kind, None) for kind in kinds()])
        for title, kind, width in runs:
            config.CHROMA_EF = width or config.CHROMA_EF
            store = open_store(kind, folder) if kind else exact
            store.search(asked[0], n)                                                    # 처음 한 번은 파일을 읽느라 느리다
            times, filtered, found = [], [], []
            for q in asked:
                start = time.perf_counter()
                found.append(store.search(q, n))
                times.append((time.perf_counter() - start) * 1000)
                start = time.perf_counter()
                store.search(q, n, {"doc": present})                                     # 볼 수 있는 문서의 목록으로 거른다
                filtered.append((time.perf_counter() - start) * 1000)
            back = sum(min(sum(s >= b[-1][1] - 1e-4 for _, s in f), n) for f, b in zip(found, best))    # 점수가 같으면 어느 조각이든 되찾은 것이다
            hits = {i: [Hit(r, s, chunks[id], docs[chunks[id].doc]) for r, (id, s) in enumerate(found[i], 1)] for i in book}
            got = lambda i, hs: marks([u for g in cases[i].docs.required for u in g], [piece(h, library) for h in hs], library)
            every = sum(rank_metrics(cases[i].docs.required, got(i, hits[i]), k)["all"] for i in book)
            given = sum(all(set(g) & {u for m in got(i, widen(hits[i], k)) for u in m} for g in cases[i].docs.required) for i in book)
            print(f"| {size} | {len(chunks):,} | {title} | {back}/{n * len(asked)}({back / n / len(asked):.3f}) | {every:.0f}/{len(book)} | {given}/{len(book)} | "
                  f"{np.median(times):.1f}ms | {np.percentile(times, 95):.1f}ms | {np.median(filtered):.1f}ms |", flush=True)
            if kind:
                store.close()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["build", "measure"])
    parser.add_argument("--ef", type=int, nargs="+", default=[])
    args = parser.parse_args()
    try:
        build() if args.what == "build" else measure(args.ef)
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"재지 못했다: {e}") from None


if __name__ == "__main__":
    main()
