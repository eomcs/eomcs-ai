"""k01: 질문과 가까운 조각 k개를 찾는다. 색인을 만들 때와 똑같이 임베딩해야 견줄 수 있다."""
import numpy as np


def search(embedder, matrix: np.ndarray, ids: list[str], question: str, k: int = 3) -> list[tuple[str, float]]:
    vector = embedder.embed([question], kind="document").vectors[0]
    scores = matrix @ vector
    order = np.argsort(-scores, kind="stable")[:k]
    return [(ids[i], round(float(scores[i]), 4)) for i in order]
