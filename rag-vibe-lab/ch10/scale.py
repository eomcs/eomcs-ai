"""문서가 1배, 10배, 100배일 때 rag-v9가 고르는 것(RAG 10장, 교재 제공). 생성 모델도 임베딩도 부르지 않는다. 40초쯤 걸린다.

uv run python -m rag10.scale                  세 규모의 표
uv run python -m rag10.scale --show s012      그 질문에서 세 규모가 넣을 것

x1은 규정집, x10은 지금의 문서 모두, x100은 거기에 지어낸 문서 977개를 더한 것이다(6장 7절의 것). 6장과 달리 rag-v9의 찾는 방법을 모두 쓴다.
"""
import argparse
import statistics
import time
from datetime import date
from pathlib import Path

import numpy as np

import config
from evalset import load_search
from rag import index as rag_index
from rag.authority import pick
from rag.blocks import block
from rag.embedding import EmbedError
from rag.evidence import Library, marks, parse, piece
from rag.index import Index
from rag.policy import POLICIES, visible
from rag.registry import Doc
from rag.scoped import ScopedSearch
from rag.stepped import SteppedSearch
from rag06.expand import make
from rag06.scale import fillers
from tools import Session

ASKER, POLICY = Session(None, date(2026, 12, 9)), POLICIES["current"]
SIZES = ("x1", "x10", "x100")


def size_of(hits: list) -> int:
    """모델이 읽을 글자 수: 블록의 제목, 출처, 글."""
    return sum(len(b["title"]) + len(b["source"]) + sum(len(t["text"]) for t in b["content"]) for b in map(block, hits))


def shelves() -> dict[str, tuple[Index, list[Doc]]]:
    """규모마다의 색인과 등록부. 파일로 쓰지 않는다."""
    now, docs = rag_index.current("rag-v6", rag_index.embedder_for("rag-v6")), rag_index.docs_for("rag-v6")
    chunks, vectors, more = fillers()
    made = [Doc(id, d["title"], dict(line.split(": ", 1) for line in make(n)[1].splitlines() if ": " in line).get("kind"), d["audience"], None, d["status"],
                "2026-11-01", Path(f"{id}.md"), d["sha"]) for n, (id, d) in enumerate(more.items(), 1)]
    book = [i for i, c in enumerate(now.chunks) if c.doc.startswith("D")]

    def shelf(cs, vs, ds, extra=None):
        return Index("rag-v6", now.version, now.recipe | {"docs": now.recipe["docs"] | (extra or {})}, {}, cs, vs), ds
    return {"x1": shelf([now.chunks[i] for i in book], now.vectors[book], [d for d in docs if d.id.startswith("D")]),
            "x10": shelf(now.chunks, now.vectors, docs),
            "x100": shelf(now.chunks + chunks, np.concatenate([now.vectors, vectors]), docs + made, more)}


def run(cases: list) -> dict:
    """규모마다: 문항 → (넣을 것, 1단계 후보, 찾은 시간)."""
    embedder, found = rag_index.embedder_for("rag-v6"), {}
    original = rag_index.docs_for
    try:
        for size, (index, docs) in shelves().items():
            rag_index.docs_for = lambda name, docs=docs: docs            # 이 프로그램 안에서만 등록부를 바꾼다
            search = SteppedSearch(ScopedSearch("rag-v6", embedder, method="hybrid", index=index))
            search.search(cases[0].text, 50, session=ASKER, policy=POLICY)          # 처음 한 번은 준비하느라 느리다
            rows = {}
            for c in cases:
                start = time.perf_counter()
                got = search.search(c.text, config.RAG_POOL, session=ASKER, policy=POLICY)
                seconds = time.perf_counter() - start
                rows[c.id] = (pick(got.hits, config.RAG_TOP_K, config.RAG_BUDGET, slot=config.RAG_RULE_SLOT)[0], got.hits, seconds)
            found[size] = {"rows": rows, "docs": len(visible(docs, ASKER, POLICY)), "chunks": len(index.chunks)}
    finally:
        rag_index.docs_for = original
    return found


def covered(case, hits: list, library: Library) -> bool:
    got = marks([u for g in case.docs.required for u in g], [piece(h, library) for h in hits], library)
    return got is not None and all(any(set(row) & set(g) for row in got) for g in case.docs.required)


def table(cases: list, found: dict, library: Library) -> str:
    lines = [f"근거가 규정집에 있는 개발용 {len(cases)}문항. 어느 규모에나 답이 있다.", "",
             "| 규모 | 고객이 볼 수 있는 문서 | 색인의 조각 | 넣은 것에 근거가 모두 | 넣는 글자(중앙값) | 가장 많은 것 | 찾기(중앙값) |", "|" + "---|" * 7]
    for size in SIZES:
        rows = found[size]["rows"]
        sizes = [size_of(r[0]) for r in rows.values()]
        lines.append(f"| {size} | {found[size]['docs']:,} | {found[size]['chunks']:,} | {sum(covered(c, rows[c.id][0], library) for c in cases)}/{len(cases)} | {statistics.median(sizes):,.0f} | {max(sizes):,} | "
                     f"{statistics.median(r[2] for r in rows.values()) * 1000:.1f}ms |")
    for a, b in (("x1", "x10"), ("x10", "x100")):
        ok = {s: {c.id for c in cases if covered(c, found[s]["rows"][c.id][0], library)} for s in (a, b)}
        lines += [("\n" if a == "x1" else "") + f"{a} → {b}: 잃음 {len(ok[a] - ok[b])}개 {' '.join(sorted(ok[a] - ok[b]))} · 얻음 {len(ok[b] - ok[a])}개 {' '.join(sorted(ok[b] - ok[a]))}"]
    big, ids = found["x100"]["rows"], lambda size, c: [h.chunk.id for h in found[size]["rows"][c.id][0]]
    inside = lambda which: sum(any(h.chunk.doc.startswith("X") for h in r[which]) for r in big.values())
    return "\n".join(lines + ["", f"x100에서 지어낸 문서가 든 문항: 1단계 후보 {config.RAG_POOL}개에 {inside(1)}/{len(cases)} · 넣은 것에 {inside(0)}/{len(cases)}",
                              f"넣은 것이 똑같은 문항: x1과 x10 {sum(ids('x1', c) == ids('x10', c) for c in cases)}/{len(cases)} · x10과 x100 {sum(ids('x10', c) == ids('x100', c) for c in cases)}/{len(cases)}"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", metavar="문항")
    args = parser.parse_args()
    try:
        cases = [c for c in load_search() if not c.holdout and c.docs.status == "근거 있음" and all(parse(u).doc.startswith("D") for g in c.docs.required for u in g)]
        if args.show:
            cases = [c for c in cases if c.id == args.show] or parser.error(f"{args.show}: 규정집에 근거가 있는 개발용 문항이 아니다")
        found, library = run(cases), Library.load(edition=config.CLEAN_EDITION)
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"재지 못했다: {e}") from None
    if not args.show:
        print(table(cases, found, library))
        return
    print(f"질문: {cases[0].text}\n근거: {' + '.join(' 또는 '.join(g) for g in cases[0].docs.required)}")
    for size in SIZES:
        given = found[size]["rows"][cases[0].id][0]
        print(f"\n── {size}" + ("" if covered(cases[0], given, library) else " · 근거가 모자란다"))
        for h in given:
            print(f"  {h.chunk.id} [{h.doc['kind']} · {h.doc['title']}] {' '.join(h.chunk.text.split())[:60]}")


if __name__ == "__main__":
    main()
