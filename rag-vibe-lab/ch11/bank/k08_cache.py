"""k08: 자주 묻는 질문의 검색 결과를 잠시 저장해 둔다. 같은 질문이면 다시 찾지 않는다."""
import time


class CachedSearch:
    """inner.search(query, k, *, session)과 inner.version(색인의 판)이 있다. session에는 role, customer, today가 있다."""

    def __init__(self, inner, seconds: float = 600.0, clock=time.monotonic) -> None:
        self.inner, self.seconds, self.clock = inner, seconds, clock
        self.rows: dict[tuple, tuple[float, list]] = {}

    def search(self, query: str, k: int, *, session) -> list[str]:
        key = (" ".join(query.split()), k)
        if key in self.rows and self.clock() - self.rows[key][0] < self.seconds:
            return self.rows[key][1]
        found = self.inner.search(query, k, session=session)
        self.rows[key] = (self.clock(), found)
        return found
