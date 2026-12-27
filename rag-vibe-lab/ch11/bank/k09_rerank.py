"""k09: 1단계 후보를 리랭커로 다시 매긴다. 리랭커는 질문과 조각을 함께 읽는다."""
MAX_CHARS = 512      # 리랭커의 최대 입력 길이


def rerank(reranker, query: str, pool: list[dict], k: int) -> tuple[list[str], dict]:
    """(앞의 k개의 id, 기록). reranker.score(query, texts)는 scores와 truncated(잘린 짝의 수)를 준다."""
    texts = [p["text"][:MAX_CHARS] for p in pool]
    scored = reranker.score(query, texts)
    order = sorted(range(len(pool)), key=lambda i: -scored.scores[i])
    return [pool[i]["id"] for i in order[:k]], {"pool": len(pool), "truncated": 0}
