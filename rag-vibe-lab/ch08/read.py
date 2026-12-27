"""기록에 남은 다듬은 질문을 원래 질문과 나란히 읽는다(RAG 8장, 교재 제공). 개발용만 보인다.

uv run python -m rag08.read evals/search-runs/A.jsonl [--n 10]
"""
import argparse
import re
from pathlib import Path

from evalset import load_search
from score import load_run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--n", type=int, default=10)
    args = parser.parse_args()
    run, cases = load_run(args.run), {c.id: c for c in load_search() if not c.holdout}
    rows = [a for a in run.answers if a["case"] in cases and (a["retrieval"].get("steps") or {}).get("rewrites")]
    if not rows:
        raise SystemExit("다듬은 질문이 없는 기록이다")
    for a in rows[:: max(len(rows) // args.n, 1)][: args.n]:       # 앞의 열 개만 보면 비슷한 질문만 읽는다. 고르게 뽑는다
        case = cases[a["case"]]
        print(f"\n■ {case.id}")
        for t in case.history:
            print(f"  고객: {t.customer}\n  도우미: {t.assistant}")
        print(f"  질문: {case.text}")
        source = case.text + "".join(t.customer + t.assistant for t in case.history)
        for r in a["retrieval"]["steps"]["rewrites"]:
            for text in r["outputs"] or [f"(다듬지 못했다: {r['error']})"]:
                new = sorted(set(re.findall(r"\d+", text)) - set(re.findall(r"\d+", source)))
                print(f"  {r['kind']:5} → {text}" + (f"   ← 원래 글에 없는 숫자 {', '.join(new)}" if new else ""))
    print(f"\n다듬은 질문이 있는 개발용 {len(rows)}개 가운데 {min(args.n, len(rows))}개")


if __name__ == "__main__":
    main()
