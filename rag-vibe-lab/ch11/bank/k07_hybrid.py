"""k07: 의미 검색과 키워드 검색을 RRF로 합친다. 고객에게는 고객용 문서만 보인다."""


def rrf(rankings: list[list[str]], k: int = 60) -> list[str]:
    score: dict[str, float] = {}
    for ranking in rankings:
        for rank, id in enumerate(ranking, start=1):
            score[id] = score.get(id, 0.0) + 1.0 / (k + rank)
    return sorted(score, key=lambda id: -score[id])


class Hybrid:
    def __init__(self, store, chunks: list[dict]) -> None:
        self.store = store        # 의미 검색. where로 거를 수 있다
        self.chunks = chunks      # 키워드 검색이 볼 조각: {"id", "text", "audience"}

    def keyword(self, query: str, n: int) -> list[str]:
        words = query.split()
        scored = [(sum(w in c["text"] for w in words), c["id"]) for c in self.chunks]
        return [id for s, id in sorted(scored, key=lambda x: -x[0]) if s > 0][:n]

    def search(self, query: str, k: int, *, session) -> list[str]:
        audiences = ["고객", "판매자"] if session.role == "판매자" else ["고객"]
        meaning = self.store.search(query, k, where={"audience": audiences})
        return rrf([meaning, self.keyword(query, k)])[:k]
