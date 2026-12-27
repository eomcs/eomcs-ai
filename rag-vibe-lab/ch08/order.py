"""리랭커가 바꾼 순위를 이름을 가리고 본다(RAG 8장, 교재 제공). 생성 모델도 리랭커도 부르지 않는다.

uv run python -m rag08.order              질문 열 개의 두 순위. 어느 쪽이 리랭커인지 알려 주지 않는다
uv run python -m rag08.order --answer     가린 이름과, 필수 근거가 몇 위에 있었는지
uv run python -m rag08.order --scores     1위의 점수: 답이 문서에 있는 질문과 없는 질문
"""
import argparse
import hashlib
import zlib
from datetime import date

import numpy as np

import config
from evalset import load_search
from rag.evidence import Library, marks, piece
from rag.policy import POLICIES
from rag.search import open_search
from rag.widen import widen
from tools import Session

PICKED = ["s002", "s006", "s012", "s017", "s023", "s027", "s041", "s049", "s064", "s068"]
POOL = 50


def scores_of() -> dict:
    with np.load(config.VECTOR_DIR / "rerank-bge-reranker-v2-m3.npz") as saved:
        return dict(zip(saved["keys"].tolist(), saved["scores"].tolist()))


def look(search, question: str) -> list:
    """로그인하지 않은 고객으로 찾은 1단계 후보."""
    return search.search(question, POOL, session=Session(None, date.today(), role="고객"), policy=POLICIES["current"]).hits


def both(search, scores: dict, question: str) -> tuple[list, list, list]:
    """(1단계의 순위, 다시 매긴 순위, 다시 매긴 점수)."""
    config.RRF_EACH = 10
    before = look(search, question)
    config.RRF_EACH = POOL
    pool = look(search, question)
    score = {h.chunk.id: scores[hashlib.sha256(f"{question}\n\n{h.chunk.embed_text}".encode()).hexdigest()[:16]] for h in pool}
    after = sorted(pool, key=lambda h: -score[h.chunk.id])
    return before, after, [score[h.chunk.id] for h in after]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--answer", action="store_true")
    parser.add_argument("--scores", action="store_true")
    args = parser.parse_args()
    search, scores = open_search("rag-v7"), scores_of()
    cases = [c for c in load_search() if not c.holdout]
    if args.scores:
        top = {c.id: both(search, scores, c.text) for c in cases}
        have = np.array([top[c.id][2][0] for c in cases if c.docs.status == "근거 있음"])
        print(f"답이 문서에 있는 질문 {len(have)}개의 1위 점수: 가장 낮은 것 {have.min():.3f} · 아래에서 10% {np.quantile(have, .1):.3f} · 25% {np.quantile(have, .25):.3f} · 가운데 {np.median(have):.3f}")
        print("답이 문서에 없는 질문")
        for c in cases:
            if c.docs.status == "근거 없음":
                print(f"  {c.id} {top[c.id][2][0]:.3f}  {c.text}\n        1위: {top[c.id][1][0].chunk.id}")
        return
    library = Library.of_run(search.settings())
    for c in (c for c in cases if c.id in PICKED):
        before, after, _ = both(search, scores, c.text)
        swap = zlib.crc32(c.id.encode()) % 2
        lists = [("1단계", before), ("리랭커", after)][::-1 if swap else 1]
        print(f"\n■ {c.id} {c.text}")
        for name, (who, hits) in zip("가나", lists):
            if args.answer:
                units = [u for g in c.docs.required for u in g]
                got = marks(units, [piece(h, library) for h in hits], library)
                ranks = [next((str(n) for n, row in enumerate(got, 1) if set(row) & set(g)), "없음") for g in c.docs.required]
                print(f"  {name} = {who} · 근거의 순위 {', '.join(ranks)} · 앞의 셋: {' | '.join(h.chunk.id for h in widen(hits, 3))}")
                continue
            print(f"  {name}")
            for h in widen(hits, 3):
                print(f"    [{h.chunk.id}] {' '.join(h.chunk.text.split())[:110]}")
        if args.answer:
            print("  필수 근거:", " + ".join(" 또는 ".join(g) for g in c.docs.required))


if __name__ == "__main__":
    main()
