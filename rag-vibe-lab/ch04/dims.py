"""벡터를 줄이면 무엇을 잃나(RAG 4장 선택 실습, 교재 제공). qwen3-0.6b의 벡터를 잘라 보고, 숫자의 정밀도를 낮춰 본다.

uv run python -m rag04.dims
"""
from types import SimpleNamespace

import numpy as np

import config
from evalset import load_search
from rag import registry, split
from rag.evidence import Library, marks, piece
from rag.metrics import average, rank_metrics
from rag04.silent import EDITION, K, TASK, Vectors

unit = lambda v: v / np.linalg.norm(v, axis=1, keepdims=True)


def main() -> None:
    library = Library.load(edition=EDITION)
    docs = {d.id: d for d in registry.customer_docs(registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])[0])}
    chunks = [c for id in docs for c in split.split_doc(id, library.sources[id].text)]
    cases = [c for c in load_search() if c.docs.status == "근거 있음" and not c.holdout]
    print(f"| 모델 | 차원 | 정밀도 | 색인의 크기 | 모두@{K} | MRR | 앞의 10개가 원래와 같은 비율 |\n|---|---|---|---|---|---|---|")
    for model, before in (("qwen3-0.6b", TASK), ("bge-m3", "")):
        vectors = Vectors(model)
        q, d = vectors("query", before, [c.text for c in cases]), vectors("document", "", [c.text for c in chunks])
        first = None
        for dims, kind in ((1024, "float32"), (576, "float32"), (512, "float32"), (448, "float32"), (256, "float32"), (64, "float32"), (1024, "float16"), (1024, "int8")):
            a, b = unit(q[:, :dims]), unit(d[:, :dims])                      # 자른 뒤에는 길이를 다시 1로 맞춘다
            size = dims * {"float32": 4, "float16": 2, "int8": 1}[kind] * len(b)
            if kind == "float16":
                b = b.astype(np.float16).astype(np.float32)
            if kind == "int8":                                               # 가장 큰 값을 127에 맞춰 정수로 바꾼다
                b = np.round(b * (127 / abs(b).max())).astype(np.float32)
            order = np.argsort(-(a @ b.T), axis=1, kind="stable")[:, :10]
            first = order if first is None else first
            rows = []
            for case, top in zip(cases, order):
                hits = [SimpleNamespace(rank=n, score=0.0, chunk=chunks[i], doc={"sha": docs[chunks[i].doc].sha}) for n, i in enumerate(top, 1)]
                rows.append(rank_metrics(case.docs.required, marks([u for g in case.docs.required for u in g], [piece(h, library) for h in hits], library), K))
            m, same = average(rows), np.mean([len(set(x) & set(y)) / 10 for x, y in zip(first, order)])
            print(f"| {model} | {dims} | {kind} | {size / 1024 / 1024:.1f}MB | {m['all']:.2f} | {m['mrr']:.2f} | {same:.0%} |")


if __name__ == "__main__":
    main()
