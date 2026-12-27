"""대화의 마지막 질문을 찾는 세 방법을 견준다(RAG 8장, 교재 제공). rag-v7로 찾는다. 개발용만 보인다.

uv run python -m rag08.talk
"""
import json
from datetime import date

import config
from rag.evidence import Library, marks, piece
from rag.policy import POLICIES
from rag.search import open_search
from rag.widen import widen
from tools import Session


def main() -> None:
    search, who = open_search("rag-v7"), {"session": Session(None, date.today(), role="고객"), "policy": POLICIES["current"]}
    library = Library.of_run(search.settings())

    def read(*path: str) -> list[dict]:        # 평가셋에 앞 대화의 칸이 생기기 전(4절 앞)에도 돌도록 그대로 읽는다
        return [json.loads(line) for line in config.HERE.joinpath(*path).read_text(encoding="utf-8").split("\n") if line]
    rows = read("data", "rewrites", "talk.jsonl")
    ready = {r["input"]: r["output"]["question"] for r in rows}
    cases = [c for c in read("evals", "search-talk-v1.jsonl") if not c.get("holdout")]

    def before(c: dict) -> str:
        return "\n".join([line for t in c["history"] for line in (f"고객: {t['customer']}", f"도우미: {t['assistant']}")] + [f"마지막 질문: {c['text']}"])
    ways = {"마지막 질문만": lambda c: c["text"], "앞 질문을 그대로 붙임": lambda c: f"{c['history'][0]['customer']} {c['text']}", "다시 씀": lambda c: ready[before(c)]}
    found = {}
    for name, way in ways.items():
        for c in cases:
            given = {u for row in marks([u for g in c["docs"]["required"] for u in g], [piece(h, library) for h in widen(search.search(way(c), 50, **who).hits, 3)], library) for u in row}
            found[name, c["id"]] = all(set(g) & given for g in c["docs"]["required"])
    print("가 마지막 질문만 · 나 앞 질문을 그대로 붙임 · 다 다시 씀\n문항 가 나 다")
    for c in cases:
        print(c["id"], *("○" if found[n, c["id"]] else "×" for n in ways), f" {c['text']} → {ready[before(c)]}")
    print("\n넣은 것에 모두: " + " · ".join(f"{n} {sum(found[n, c['id']] for c in cases)}/{len(cases)}" for n in ways))


if __name__ == "__main__":
    main()
