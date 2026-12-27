"""색인을 여섯 가지로 망가뜨려, 내가 만든 점검(rag/selfcheck.py)이 알아채는지 본다(RAG 4장, 교재 제공). 파일은 바꾸지 않는다.

uv run python -m rag04.faults
"""
from dataclasses import replace

import numpy as np

import config
from rag import index as rag_index
from rag.embedding import make_embedder
from rag.selfcheck import selfcheck


def main() -> None:
    config.CLEAN_EDITION = "clean-ref"
    qwen, bge, docs = make_embedder("file/qwen3-0.6b"), make_embedder("file/bge-m3"), rag_index.docs_for("rag-v4")
    right = rag_index.build("rag-v4", docs, qwen)
    v, other = right.vectors, bge.embed([c.text for c in right.chunks], kind="document").vectors

    def mixed(part: float) -> np.ndarray:
        """조각의 part만큼을 무작위로 골라 bge-m3의 벡터로 바꾼다. 언제나 같은 조각이 뽑힌다."""
        return np.where(np.random.default_rng(1).random(len(v))[:, None] < part, other, v)

    one = v.copy()
    one[1000] = other[1000]
    faults = [("멀쩡함", v), ("벡터의 길이가 2", v * 2), ("조각과 벡터가 한 칸 밀림", np.roll(v, 1, axis=0)), ("모두 bge-m3의 벡터", other),
              ("10%가 bge-m3의 벡터", mixed(0.10)), ("1%가 bge-m3의 벡터", mixed(0.01)), ("하나만 bge-m3의 벡터", one)]
    print("| 색인 | 자기 자신이 1위 | 20개를 다시 임베딩 | 200개를 다시 임베딩 |\n|---|---|---|---|")
    for name, vectors in faults:
        scores = vectors @ vectors.T
        self_first = bool((scores.max(axis=1) <= np.diag(scores) + 1e-4).all())
        seen = ["문제를 찾음" if selfcheck(replace(right, vectors=vectors), qwen, n) else "지나감" for n in (20, 200)]
        print(f"| {name} | {'그렇다' if self_first else '아니다'} | {seen[0]} | {seen[1]} |")


if __name__ == "__main__":
    main()
