"""우리 search_docs가 교재의 기록과 같은 것을 찾나(RAG 9장, 교재 제공). 기록에 있는 검색어를 우리 도구로 다시 찾아 견준다. 생성 모델을 부르지 않는다.

uv run python -m rag09.same [--show]
"""
import argparse
import json
from datetime import date
from pathlib import Path

import config
from rag.desk import Desk
from rag.policy import POLICIES
from rag.result_cache import CachedSearch
from rag.search import open_search
from tools import Session


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", action="store_true", help="검색어마다 찾은 것을 보인다")
    args = parser.parse_args()
    [path] = Path(__file__).with_name("runs").glob("*-tool.jsonl")
    answers = [r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["type"] == "answer"]
    config.RAG_CACHE_SIZE = 200
    search, same, total, kept = CachedSearch(open_search("rag-v9")), 0, 0, 0
    for a in answers:
        for s in a["retrieval"]["searches"]:
            desk = Desk(search, POLICIES["current"])
            desk.run("search_docs", {k: s[k] for k in ("query", "kind", "product")}, "toolu_same", Session(None, date(2026, 12, 9)))
            [(_, found, given, _)] = desk.runs
            if isinstance(found, Exception):
                raise SystemExit(f"찾지 못했다: {found}\n0절 ④의 벡터와 다듬은 글을 더했는지, 환경 변수가 있는지 본다")
            ours, theirs = [h.chunk.id for h in given], [p["id"] for p in s["context"]]
            same, total, kept = same + (ours == theirs), total + 1, kept + found.cached
            if args.show or ours != theirs:
                print(f"{'같다  ' if ours == theirs else '다르다'} {a['case']} {s['query']}" + (f" · {s['product']}" if s["product"] else "") + f"\n         {ours}" + ("" if ours == theirs else f"\n    기록 {theirs}"))
    print(f"검색 {total}번 가운데 {same}번이 기록과 같다 · 캐시에서 꺼냄 {kept}번")


if __name__ == "__main__":
    main()
