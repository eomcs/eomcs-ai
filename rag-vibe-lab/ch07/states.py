"""상태로 거르면 무엇이 빠지나(RAG 7장, 교재 제공). 찾아 보지 않고 등록부와 평가셋의 근거만 대 본다.

uv run python -m rag07.states                     규칙마다 빠지는 문서와, 근거를 잃는 문항(개발용)
uv run python -m rag07.states 검색기록.jsonl       그 실행이 넣으려던 글 가운데 대체된 옛 글
"""
import sys
from collections import defaultdict
from pathlib import Path

import config
from evalset import load_search, load_version
from rag import registry
from rag.evidence import parse

NOW, OVER = {"시행 중", "게시 중"}, {"종료"}
RULES = {"가. 지금인 것만": NOW, "나. 지금인 것과, 끝났지만 대신하는 글이 없는 것": NOW | OVER}


def main() -> None:
    docs = registry.customer_docs(registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])[0])
    if len(sys.argv) > 1:
        from score import load_run
        old = {d.id: d for d in docs if d.status not in NOW | OVER}
        cases = {c.id: c for c in load_search() if not c.holdout}
        for a in load_run(Path(sys.argv[1])).answers:
            if a["case"] in cases and (bad := [p["id"] for p in a["retrieval"]["context"] if p["doc"] in old]):
                print(f"{a['case']} {cases[a['case']].text}\n     넣으려던 것: {', '.join(p['id'] for p in a['retrieval']['context'])}  ← 옛 글 {', '.join(bad)}")
        return
    groups = defaultdict(list)
    for d in docs:
        groups[d.status].append(d.id)
    print("고객용 문서의 상태")
    for status, ids in groups.items():
        print(f"  {status}: {len(ids)}개{' (' + ' '.join(ids) + ')' if len(ids) < 15 else ''}")
    asked = [(c.id, c.docs, c.holdout) for c in load_search()] + [(c.id, c.expected.docs, c.holdout) for c in load_version("v2")]
    for name, keep in RULES.items():
        gone = {d.id for d in docs if d.status not in keep}
        lost = [id for id, want, holdout in asked if not holdout and want.status == "근거 있음"
                and any(all(parse(u).doc in gone for u in group) for group in want.required)]
        print(f"\n{name}: 문서 {len(gone)}개가 빠진다 · 근거를 잃는 문항 {len(lost)}개{' (' + ' '.join(lost) + ')' if lost else ''}")


if __name__ == "__main__":
    main()
