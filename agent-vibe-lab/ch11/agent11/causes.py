"""나누면 줄어들 실패가 있는가(에이전트 11장, 교재 제공). 시나리오 실행 기록만 읽는다. 개발용만 보여 준다.

uv run python -m agent11.causes evals/task-runs/<agent-v9>.jsonl

원인은 정하지 않는다. 사람이 읽고 표의 마지막 칸에 적는다. 코드가 세는 것은 "두 담당의 일에 걸친 작업인가"뿐이다.
"""
import sys
from pathlib import Path

from agent import scenario
from agent.grade import grade
from agent.tally import read

GOODS = ("search_docs", "search_notices")          # 상품·규정 담당의 도구. 나머지는 주문·반품 담당의 것이다


def seats_of(row: dict) -> str:
    """이 작업에서 부른 도구가 몇 담당의 것인가."""
    used = {"상품·규정" if t["name"] in GOODS else "주문·반품" for turn in row["turns"] for t in turn["tool_calls"]}
    return " + ".join(sorted(used)) or "도구 없음"


def main(path: Path) -> None:
    meta, attempts = read(path)
    dev = {s.id: s for s in scenario.load(meta["scenarios"]) if not s.holdout}
    rows = [a for a in attempts if a["case"] in dev and a["void"] is None]
    count, bad = {}, []
    for a in rows:
        g = grade(dev[a["case"]], a, meta)
        seat = seats_of(a)
        n, lost = count.get(seat, (0, 0))
        count[seat] = (n + 1, lost + (not g.success))
        if not g.success:
            bad.append((a, seat, g))
    print(f"{meta['target']} · {meta['run_id']} · 유효한 실행 {len(rows)}번 · 실패 {len(bad)}번\n\n| 부른 도구의 담당 | 실행 | 실패 |\n|---|---|---|")
    for seat, (n, lost) in sorted(count.items()):
        print(f"| {seat} | {n} | {lost} |")
    print("\n| 작업 | 유형 | 부른 도구의 담당 | 틀린 것 | 원인(사람이 적는다) | 나누면 줄어드나 |\n|---|---|---|---|---|---|")
    for a, seat, g in bad:
        print(f"| {a['case']} {a['round']}회차 | {dev[a['case']].kind} | {seat} | {' / '.join(p.text for p in (*g.violations, *g.problems))} | | |")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        main(Path(sys.argv[1]))
    except (OSError, ValueError) as e:
        sys.exit(str(e))
