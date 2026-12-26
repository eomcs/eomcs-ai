"""rag 도우미의 틀린 답을 "찾지 못했다"와 "찾았지만 잘못 답했다"로 처음 나눈다(교재 제공). API를 부르지 않는다.

uv run python -m rag01.misses evals/runs/실행기록.jsonl      확인용 문항은 보여 주지 않는다
"""
import re
import sys
from collections import Counter
from pathlib import Path

from evalset import load_cases
from score import grade_run, load_run

RULE = re.compile(r"D\d+ (제\d+조|\[별표 \d+\])")  # 근거 가운데 규정집의 조항과 표만 본다


def missing(sources: list[str], hits: list[str]) -> list[str]:
    """기대 근거 가운데 넣은 조각에 없는 것. 표는 어느 행이든 있으면 있는 것으로 본다(거친 판정이다)."""
    return [s for s in sources if RULE.fullmatch(s) and not any(h == s or h.startswith(s + " ") for h in hits)]


def kind_of(answer: dict, lost: list[str]) -> str:
    if "error" in (answer.get("retrieval") or {}):
        return "검색 실패"
    if answer["status"] != "ok":
        return f"끝나지 않은 답({answer['status']})"
    return "찾지 못했다" if lost else "찾았지만 잘못 답했다"


def main() -> None:
    run = load_run(Path(sys.argv[1]))
    rows, _ = grade_run(run, load_cases(), reviews=False)
    if "retrieval" not in run.meta["settings"]:
        raise SystemExit("검색 기록이 없는 실행이다")
    wrong = [r for r in rows if not r.case.holdout and not r.grade.success]
    print(f"{run.meta['run_id']} · 틀린 개발용 답 {len(wrong)}개")
    tally = Counter()
    for row in wrong:
        hits = (row.answer.get("retrieval") or {}).get("hits", [])
        lost = missing(row.case.expected.sources, [h["id"] for h in hits])
        kind = kind_of(row.answer, lost)
        tally[kind] += 1
        print(f"\n[{row.case.id} {row.answer['attempt']}번째] {kind}\n  코드의 채점: {'; '.join(row.grade.problems) or '-'}")
        print("  넣은 조각: " + " · ".join(f"{h['rank']}. {h['id']} {h['score']:.3f}" for h in hits))
        print(f"  없는 근거: {', '.join(lost) or '없음'}\n  답: {row.answer['text'][:140]}")
    print("\n" + " · ".join(f"{kind} {n}" for kind, n in tally.most_common()))


if __name__ == "__main__":
    main()
