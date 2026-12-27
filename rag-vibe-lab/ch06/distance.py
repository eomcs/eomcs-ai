"""거리 함수를 정하지 않으면(RAG 6장, 교재 제공). Chroma의 기본값과 코사인으로 만든 저장소를 견준다. 메모리에만 만든다.

uv run python -m rag06.distance            rag-v5의 벡터로(길이가 1이다)
uv run python -m rag06.distance --small    길이를 맞추지 않은 벡터 넷으로
"""
import argparse
import warnings

import chromadb
import numpy as np
from chromadb.config import Settings

from evalset import load_search
from rag import index as rag_index
from rag.embedding import EmbedError

warnings.filterwarnings("ignore", category=DeprecationWarning)
PASS = 0.5   # "관련이 있다"고 볼 점수라고 치자


def two(ids: list[str], vectors: np.ndarray) -> dict:
    """같은 벡터를 넣은 컬렉션 둘. 하나는 아무것도 정하지 않고, 하나는 코사인으로 정한다."""
    client = chromadb.EphemeralClient(settings=Settings(anonymized_telemetry=False))
    made = {"기본값": client.create_collection("plain", embedding_function=None),
            "코사인": client.create_collection("cosine", embedding_function=None, configuration={"hnsw": {"space": "cosine"}})}
    for rows in made.values():
        rows.add(ids=ids, embeddings=vectors)
    print(f"chromadb {chromadb.__version__} · 정하지 않은 거리 함수: {made['기본값'].configuration['hnsw']['space']}\n")
    return made


def ask(rows, vector: np.ndarray, k: int) -> list[tuple[str, float]]:
    got = rows.query(query_embeddings=[vector], n_results=k, include=["distances"])
    return list(zip(got["ids"][0], got["distances"][0]))


def small() -> None:
    names = ["가 (1, 0)", "나 (3, 1)", "다 (0.2, 0.02)", "라 (0, 1)"]
    made = two(names, np.array([[1, 0], [3, 1], [0.2, 0.02], [0, 1]], dtype=np.float32))
    print("질문 (1, 0.1)에 가까운 차례")
    for how, rows in made.items():
        print(f"  {how}: " + " → ".join(f"{id} 거리 {d:.3f}" for id, d in ask(rows, np.array([1, 0.1], dtype=np.float32), 4)))


def real() -> None:
    embedder = rag_index.embedder_for("rag-v5")
    index = rag_index.current("rag-v5", embedder)
    cases = [c for c in load_search() if not c.holdout]
    asked = embedder.embed([c.text for c in cases], kind="query").vectors
    made = two([c.id for c in index.chunks], index.vectors)
    same, over = 0, {"기본값": 0, "코사인": 0}
    for n, vector in enumerate(asked):
        found = {how: ask(rows, vector, 10) for how, rows in made.items()}
        same += [id for id, _ in found["기본값"]] == [id for id, _ in found["코사인"]]
        for how in over:
            over[how] += 1 - found[how][0][1] >= PASS
        if n == 0:
            print(f"질문: {cases[0].text}\n| 순위 | 조각 | 코사인 유사도 | 1 − 거리(코사인) | 1 − 거리(기본값) |\n|---|---|---|---|---|")
            vectors = {c.id: v for c, v in zip(index.chunks, index.vectors)}
            for rank, ((id, d), (_, e)) in enumerate(list(zip(found["코사인"], found["기본값"]))[:3], 1):
                print(f"| {rank} | {id} | {vectors[id] @ vector:.3f} | {1 - d:.3f} | {1 - e:.3f} |")
    print(f"\n개발용 {len(cases)}문항에서")
    print(f"- 앞 10개의 차례까지 같은 문항: {same}개")
    print(f"- 1위의 점수가 {PASS} 이상인 문항: 코사인 {over['코사인']}개 · 기본값 {over['기본값']}개")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--small", action="store_true")
    try:
        small() if parser.parse_args().small else real()
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"재지 못했다: {e}") from None
