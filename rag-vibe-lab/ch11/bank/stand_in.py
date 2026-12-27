"""문제 은행의 대역들. show.py와 check_bank.py가 함께 쓴다. 고장은 여기에 없다."""
from dataclasses import dataclass, field
from datetime import date
from types import SimpleNamespace as NS

import numpy as np

from tools import Session

TODAY = date(2026, 12, 9)


def unit(*v) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    return v / np.linalg.norm(v)


def who(role: str = "고객", customer: str | None = "C-1001", today: date = TODAY) -> Session:
    return Session(customer if role == "고객" else None, today, role=role)


class TableEmbedder:
    """(kind, 글)마다 정해 둔 벡터를 준다. 받은 것을 calls에 남긴다."""

    def __init__(self, table: dict, model: str = "bge-m3") -> None:
        self.table, self.model, self.calls = table, model, []

    def settings(self) -> dict:
        return {"model": self.model, "normalize": True}

    def embed(self, texts, *, kind):
        self.calls += [(kind, t) for t in texts]
        return NS(vectors=np.stack([self.table[(kind, t)] for t in texts]))


def maker(models: dict[str, dict], default: str):
    """make_embedder의 대역. 이름을 주지 않으면 설정의 모델(default)이다. 만든 이름을 made에 남긴다."""
    def make(model: str | None = None) -> TableEmbedder:
        make.made.append(model or default)
        return TableEmbedder(models[model or default], model or default)
    make.made = []
    return make


@dataclass(frozen=True)
class Row:
    id: str
    text_hash: str
    meta_hash: str
    meta: dict = field(default_factory=dict)


class DictStore:
    def __init__(self, *rows: Row) -> None:
        self.rows = {r.id: r for r in rows}

    def keys(self) -> dict:
        return {id: (r.text_hash, r.meta_hash) for id, r in self.rows.items()}

    def upsert(self, rows) -> None:
        self.rows |= {r.id: r for r in rows}

    def delete(self, ids) -> None:
        for id in ids:
            del self.rows[id]


CHUNKS = [{"id": "N22 ¶1", "text": "연말 상담과 회수 일정 안내", "audience": "고객"},
          {"id": "S03 ¶4", "text": "판매 수수료 정산 일정", "audience": "판매자"}]


class WhereStore:
    """의미 검색의 대역. where를 지킨다."""

    def search(self, query, k, where=None) -> list[str]:
        return [c["id"] for c in CHUNKS if not where or c["audience"] in where["audience"]][:k]


class ScopedSearch:
    """권한을 지키는 검색기의 대역. 부른 횟수를 센다."""

    def __init__(self) -> None:
        self.version, self.calls = "4ca0b9011271", 0

    def search(self, query, k, *, session) -> list[str]:
        self.calls += 1
        seen = ("고객", "판매자") if session.role == "판매자" else ("고객",)
        return [f"{c['id']} ({self.version[:4]}, {session.today})" for c in CHUNKS if c["audience"] in seen][:k]


class Reranker:
    """질문과 조각을 이어 limit 글자까지 읽는다. '제외'를 읽으면 1점, 아니면 0점."""

    def __init__(self, limit: int = 1024) -> None:
        self.limit = limit

    def score(self, query, texts):
        room = self.limit - len(query)
        return NS(scores=[float("제외" in t[:room]) for t in texts], truncated=sum(len(t) > room for t in texts))


LONG_RULE = "② " + "적립금으로 결제한 금액은 적립금으로 돌려준다. " * 20 + "다만 이벤트로 받은 적립금은 제외한다."
HITS = [{"id": "D2 제8조", "text": "14일째 되는 날까지"}, {"id": "D2 제10조", "text": "반품 배송비 3,000원"}, {"id": "N07 ¶1", "text": "강원 1~2일 지연"}]
