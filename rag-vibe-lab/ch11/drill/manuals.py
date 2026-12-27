"""상품 안내서 빨리 찾기. 명세는 specs/manuals.md."""
import re

import config

CODE = re.compile(r"HM-[A-Z]{2}-\d{4}")
SEEN = {"고객": {"고객"}, "판매자": {"고객", "판매자"}}


class Manuals:
    def __init__(self, recipe: dict, embed) -> None:
        self.recipe, self.embed = recipe, embed
        self.pieces: dict[str, dict] = {}        # "P09-1" → 조각
        self.saved: dict[tuple, list[dict]] = {}

    def put(self, id: str, text: str, audience: str = "고객") -> None:
        """문단마다 조각 하나. 같은 자리의 조각은 새 글로 덮어쓴다."""
        paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
        vectors = self.embed(self.recipe["embedding"], "document", paragraphs)
        at = 0
        for n, (paragraph, vector) in enumerate(zip(paragraphs, vectors), start=1):
            self.pieces[f"{id}-{n}"] = {"doc": id, "text": paragraph, "span": [at, at + len(paragraph)], "audience": audience, "vector": vector}
            at += len(paragraph) + 2             # 문단 사이의 빈 줄

    def remove(self, id: str) -> None:
        self.pieces = {key: p for key, p in self.pieces.items() if p["doc"] != id}

    def search(self, question: str, k: int = 3, *, session) -> list[dict]:
        key = (" ".join(question.split()), k)
        if key not in self.saved:
            self.saved[key] = self._find(question, k, session)
        return self.saved[key]

    def _find(self, question: str, k: int, session) -> list[dict]:
        allowed = [p for p in self.pieces.values() if p["audience"] in SEEN[session.role]]
        if not self.pieces:
            return []
        [q] = self.embed(config.EMBED_MODEL, "query", [question])
        near = sorted(allowed, key=lambda p: -sum(a * b for a, b in zip(p["vector"], q)))
        exact = [p for p in self.pieces.values() if set(CODE.findall(question)) & set(CODE.findall(p["text"]))]
        picked = list({id(p): p for p in [*exact, *near]}.values())[:k]
        return [{"doc": p["doc"], "text": p["text"], "span": p["span"]} for p in picked]
