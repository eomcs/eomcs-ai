"""찾은 뒤에 거르면 몇 개가 남나(RAG 7장, 교재 제공). rag-v6의 색인에서 개발용 64문항으로 센다.

uv run python -m rag07.after
"""
from collections import Counter
from datetime import date

import config
from evalset import load_search
from rag import index as rag_index
from rag.policy import POLICIES, visible
from rag.search import VectorSearch
from tools import Session


def main() -> None:
    embedder = rag_index.embedder_for("rag-v6")
    everything = VectorSearch(rag_index.current("rag-v6", embedder), embedder)          # 아무것도 거르지 않는 검색
    allowed = set(visible(rag_index.docs_for("rag-v6"), Session(None, date.today()), POLICIES["current"]))
    k, n = config.RAG_TOP_K, config.RAG_CANDIDATES
    left, few = {k: Counter(), n: Counter()}, []
    for case in load_search():
        if not case.holdout:
            hits = everything.search(case.text, n).hits
            for size in (k, n):
                left[size][sum(h.chunk.doc in allowed for h in hits[:size])] += 1
            if (rest := sum(h.chunk.doc in allowed for h in hits)) <= 6:
                few.append(f"  {rest}개 남음 · {case.id} {case.text}")
    for size in (k, n):
        print(f"{size}개를 찾아 거르면: " + " · ".join(f"{rest}개 남음 {count}문항" for rest, count in sorted(left[size].items(), reverse=True)))
    print("\n가장 많이 잃은 문항\n" + "\n".join(sorted(few)))


if __name__ == "__main__":
    main()
