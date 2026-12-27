"""맞는 검색 셋과 일부러 틀리게 만든 검색 일곱 가지를 검색 평가셋(개발용)으로 잰다(RAG 4장, 교재 제공). 파일은 만들지 않는다.

uv run python -m rag04.silent
교재의 정제본(clean-ref)과 미리 계산한 벡터 셋을 쓴다. 어느 경로를 고른 사람이든 같은 숫자가 나온다.
"""
import hashlib
from types import SimpleNamespace

import numpy as np

import config
from evalset import load_search
from rag import registry, split
from rag.evidence import Library, marks, piece
from rag.metrics import average, rank_metrics

K, EDITION = 3, "clean-ref"
TAIL = '\n우주선은 2099년부터 팝니다. 달까지 가는 표는 따로 삽니다.'   # 가장 긴 조각의 1,000번째 글자 뒤를 이것으로 바꾼다
TASK = "Instruct: Given a customer question, retrieve store documents that answer the question\nQuery:"


class Vectors:
    """미리 계산한 벡터. 열쇠는 sha256("입력 유형\\n앞말+글")이다."""

    def __init__(self, model: str) -> None:
        with np.load(config.VECTOR_DIR / f"vectors-{model}.npz") as saved:
            self.at, self.all = {k: i for i, k in enumerate(saved["keys"].tolist())}, saved["vectors"]

    def __call__(self, kind: str, before: str, texts: list[str]) -> np.ndarray:
        rows = [self.at[hashlib.sha256(f"{kind}\n{before}{t}".encode()).hexdigest()] for t in texts]
        v = self.all[rows].astype(np.float32)
        return v / np.linalg.norm(v, axis=1, keepdims=True)


def main() -> None:
    library = Library.load(edition=EDITION)
    docs = {d.id: d for d in registry.customer_docs(registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])[0])}
    chunks = [c for id in docs for c in split.split_doc(id, library.sources[id].text)]
    cases = [c for c in load_search() if c.docs.status == "근거 있음" and not c.holdout]
    said, asked = [c.text for c in chunks], [c.text for c in cases]
    e5, qwen, bge = Vectors("e5-small"), Vectors("qwen3-0.6b"), Vectors("bge-m3")

    q, d = e5("query", "query: ", asked), e5("document", "passage: ", said)
    q_as_doc, d_as_q = e5("document", "passage: ", asked), e5("query", "query: ", said)
    Q, D, other = qwen("query", TASK, asked), qwen("document", "", said), bge("document", "", said)
    mixed = D.copy()
    mixed[::10] = other[::10]
    trials = [
        ("e5-small", "맞게", q, d),
        ("e5-small", "질문을 문서용으로 보냄", q_as_doc, d),
        ("e5-small", "문서를 질문용으로 보냄", q, d_as_q),
        ("e5-small", "둘을 뒤바꿈", q_as_doc, d_as_q),
        ("e5-small", "조각과 벡터가 한 칸 밀림", q, np.roll(d, 1, axis=0)),
        ("qwen3-0.6b", "맞게", Q, D),
        ("qwen3-0.6b", "질문의 지시문을 빠뜨림", qwen("query", "", asked), D),
        ("qwen3-0.6b", "색인의 10분의 1이 bge-m3의 벡터", Q, mixed),
        ("qwen3-0.6b", "질문만 bge-m3로 바꿈", bge("query", "", asked), D),
        ("bge-m3", "맞게", bge("query", "", asked), other),
    ]
    print(f"조각 {len(chunks):,}개 · 문항 {len(cases)}개\n\n| 모델 | 무엇을 틀렸나 | 오류 | 돌려준 조각 | 1위의 점수(평균) | hit@{K} | 모두@{K} | MRR |\n|---|---|---|---|---|---|---|---|")
    for model, name, questions, index in trials:
        rows, tops, given = [], [], 0
        for case, vector in zip(cases, questions):
            scores = index @ vector
            order = np.argsort(-scores, kind="stable")[:10]
            hits = [SimpleNamespace(rank=n, score=float(scores[i]), chunk=chunks[i], doc={"sha": docs[chunks[i].doc].sha})
                    for n, i in enumerate(order, 1)]
            given += len(hits[:K])
            tops.append(hits[0].score)
            rows.append(rank_metrics(case.docs.required, marks([u for g in case.docs.required for u in g], [piece(h, library) for h in hits], library), K))
        a = average(rows)
        print(f"| {model} | {name} | 없음 | {given}개 | {np.mean(tops):.2f} | {a['hit']:.2f} | {a['all']:.2f} | {a['mrr']:.2f} |")

    longest = max(said, key=len)
    changed = longest[:1000] + TAIL
    print(f"\n가장 긴 조각({len(longest):,}글자)과, 1,000번째 글자 뒤를 우주선 이야기로 바꾼 글의 유사도")
    for model, vectors, before in (("e5-small", e5, "passage: "), ("qwen3-0.6b", qwen, ""), ("bge-m3", bge, "")):
        a, b = vectors("document", before, [longest, changed])
        print(f"- {model}: {a @ b:.3f}")


if __name__ == "__main__":
    main()
