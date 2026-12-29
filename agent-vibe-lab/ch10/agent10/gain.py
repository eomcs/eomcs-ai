"""두 번째 이후의 검색이 무엇을 더했는지 센다(에이전트 10장, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent10.gain logs/seek-fake/….jsonl                 방법마다 더한 것이 없는 검색의 비율
uv run python -m agent10.gain logs/seek-fake/….jsonl --show more     그 방법에서 두 번 이상 찾은 답을 앞에서부터 열 개. 사람이 읽고 판단한다

"새 조각"은 처음 보는 번호가 하나라도 왔다는 뜻이고, "새 필수 근거"는 정답지에 적힌 근거가 새로 왔다는 뜻이다. 둘은 다르다.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from agent import multi


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("path", type=Path)
    parser.add_argument("--show", metavar="방법")
    args = parser.parse_args()
    answers = [r for r in map(json.loads, args.path.read_text(encoding="utf-8").splitlines()) if r["type"] == "answer"]
    if args.show:
        cases = {c.id: c for c in multi.load()}
        for a in [a for a in answers if a["way"] == args.show and len(a["searches"]) > 1][:10]:
            print(f"\n{a['case']} {cases[a['case']].text} · 그만둔 까닭 {a['stop'] or '-'}")
            for n, s in enumerate(a["searches"], 1):
                what = s["error"] or ", ".join(f"{'+' if i in s['new'] else ' '}{i}" for i in s["found"]) or "없음"
                print(f"  {n} [{s['why']}] {s['where']}: {s['query']}\n      {what}" + (f"\n      → 필수 근거 {', '.join(s['new_need'])}" if s["new_need"] else ""))
        return
    print("| 방법 | 두 번째 이후 검색 | 새 조각이 없음 | 새 필수 근거가 없음 | 까닭마다(필수 근거를 더함/찾음) |\n|---|---:|---:|---:|---|")
    for way in dict.fromkeys(a["way"] for a in answers):
        later = [s for a in answers if a["way"] == way for s in a["searches"][1:]]
        if not later:
            print(f"| {way} | 0 | - | - | - |")
            continue
        rate = lambda n: f"{n}/{len(later)} ({n / len(later):.0%})"
        why, good = Counter(s["why"] for s in later), Counter(s["why"] for s in later if s["new_need"])
        print(f"| {way} | {len(later)} | {rate(sum(not s['new'] for s in later))} | {rate(sum(not s['new_need'] for s in later))} | {', '.join(f'{k} {good[k]}/{n}' for k, n in why.items())} |")


if __name__ == "__main__":
    main()
