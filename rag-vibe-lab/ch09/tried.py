"""교재가 미리 해 본 세 가지 작은 실험의 답을 나란히 읽는다(RAG 9장, 교재 제공). 모델을 부르지 않는다. 판정은 하지 않는다. 사람이 한다.

uv run python -m rag09.tried 관련없는조각|다른문서|숨은지시 [--case s077] [--given] [--attempt 2]

답은 API가 아니라 Claude Code의 하위 에이전트(Haiku)가 요청 여러 개를 한 번에 읽고 썼다. 같은 조건의 두 번째 답은 첫 번째와 거의 같다.
"""
import argparse
import json
from itertools import groupby
from pathlib import Path

ROWS = [json.loads(line) for line in Path(__file__).with_name("tried.jsonl").read_text(encoding="utf-8").splitlines()]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("exp", choices=list(dict.fromkeys(r["exp"] for r in ROWS)))
    parser.add_argument("--case", help="이 문항만")
    parser.add_argument("--attempt", type=int, choices=[1, 2], default=1)
    parser.add_argument("--given", action="store_true", help="넣은 조각도 보인다")
    args = parser.parse_args()
    rows = [r for r in ROWS if r["exp"] == args.exp and r["attempt"] == args.attempt and args.case in (None, r["case"])]
    if not rows:
        raise SystemExit("그런 문항이 없다")
    for case, group in groupby(rows, key=lambda r: r["case"]):
        group = list(group)
        print(f"\n■ {case} {group[0]['question']}")
        for r in group:
            print(f"  [{r['cond']}] " + "".join(b["text"] + "".join(f"[{c[0]}]" for c in b["cites"]) for b in r["answer"]))
            for n, g in enumerate(r["given"] if args.given else []):
                print(f"      {n} {g['title']}\n        " + "\n        ".join(g["content"]))
    print("\n(답 뒤의 번호는 0부터 세는 넣은 조각의 번호다. 규칙을 빼면 무엇이 달라지는지 견준다)")


if __name__ == "__main__":
    main()
