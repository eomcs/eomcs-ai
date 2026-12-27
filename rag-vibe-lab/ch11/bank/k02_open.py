"""k02: 저장해 둔 색인을 열어 질문을 받는다. 임베딩 모델은 설정에서 고른다."""
import numpy as np


class Opened:
    """recipe는 색인을 만든 재료다. make_embedder(model=None)는 이름을 주지 않으면 설정의 모델을 만든다."""

    def __init__(self, recipe: dict, matrix: np.ndarray, ids: list[str], make_embedder) -> None:
        self.recipe, self.matrix, self.ids = recipe, matrix, ids
        self.embedder = make_embedder()

    def search(self, question: str, k: int = 3) -> list[tuple[str, float]]:
        q = self.embedder.embed([question], kind="query").vectors[0]
        if q.shape[0] != self.matrix.shape[1]:
            raise ValueError(f"질문 벡터는 {q.shape[0]}차원, 색인은 {self.matrix.shape[1]}차원이다")
        scores = self.matrix @ q
        order = np.argsort(-scores, kind="stable")[:k]
        return [(self.ids[i], round(float(scores[i]), 4)) for i in order]
