"""네트워크 없이 쓰는 가짜 임베딩(교재 제공). 뜻은 모르고 글자만 본다. 검색의 품질을 재는 데 쓰지 않는다."""
import hashlib

import numpy as np

from rag.embedding import Embedded

DIMS = 1024


class HashEmbedder:
    """글자를 두 개씩 묶어 1,024칸에 나눠 센다. 같은 글자가 많이 겹치면 가깝다. 언제나 같은 값이 나온다."""

    def __init__(self, model: str = "hash-bigram") -> None:
        self.model = model

    def settings(self) -> dict:
        return {"provider": "fake", "model": self.model, "normalize": True}

    def embed(self, texts: list[str], *, kind: str) -> Embedded:
        rows = np.zeros((len(texts), DIMS), dtype=np.float32)
        for row, text in zip(rows, texts):
            letters = "".join(text.split())  # 띄어쓰기는 보지 않는다
            for i in range(max(len(letters) - 1, 1)):
                row[int(hashlib.md5(letters[i:i + 2].encode()).hexdigest(), 16) % DIMS] += 1
        rows /= np.linalg.norm(rows, axis=1, keepdims=True)
        return Embedded(vectors=rows, tokens=sum(map(len, texts)), cost_usd=0.0, seconds=0.0)
