"""AI가 만든 BM25를 라이브러리(bm25s)와 견준다(RAG 7장, 교재 제공). 프로젝트에 설치하지 않고 이번만 빌려 쓴다.

uv run --with bm25s python -m rag07.bylib
"""
import bm25s
import numpy as np

import config
from evalset import load_search
from rag import index as rag_index
from rag.keyword import BM25
from rag.tokens import tokens_of

HAND = [["반품", "배송비", "3000원"], ["반품", "기간", "14일", "반품", "신청", "앱"], ["교환", "배송비", "6000원"]]


def theirs(docs: list[list[str]], query: list[str]) -> np.ndarray:
    model = bm25s.BM25(k1=1.2, b=0.75, method="lucene")
    model.index(docs, show_progress=False)
    return model.get_scores([t for t in dict.fromkeys(query) if any(t in d for d in docs)])


def main() -> None:
    print("문장 셋")
    for query in (["반품", "배송비"], ["교환", "배송비"]):
        mine = BM25(HAND).scores(query)
        print(f"  {' '.join(query)}: 우리 {[round(mine.get(i, 0.0), 4) for i in range(3)]} · bm25s {[round(float(s), 4) for s in theirs(HAND, query)]}")
    index = rag_index.current("rag-v6", rag_index.embedder_for("rag-v6"))
    docs = [tokens_of(config.RAG_TOKENS, c.embed_text) for c in index.chunks]
    ours, model = BM25(docs), bm25s.BM25(k1=1.2, b=0.75, method="lucene")
    model.index(docs, show_progress=False)
    known, same, ratios, cases = {t for d in docs for t in d}, 0, [], [c for c in load_search() if not c.holdout]
    for case in cases:
        query = [t for t in dict.fromkeys(tokens_of(config.RAG_TOKENS, case.text)) if t in known]
        a, b = ours.scores(query), model.get_scores(query)
        mine = np.array([a.get(i, 0.0) for i in range(len(docs))])
        ratios += list(mine[b > 0] / b[b > 0])
        same += bool(np.allclose(np.sort(mine)[-10:] / 2.2, np.sort(b)[-10:], rtol=1e-4))
    print(f"진짜 색인 {len(docs):,}조각: 앞 10개의 점수가 같은 비율로 맞는 문항 {same}/{len(cases)} · 우리 ÷ bm25s = {min(ratios):.4f}~{max(ratios):.4f}")


if __name__ == "__main__":
    main()
