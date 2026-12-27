"""10장에서 "두 배 이내"를 판정할 기준을 기록에서 센다(에이전트 1장, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent01.baseline evals/runs/<rag-v9>.jsonl                          기준의 세 숫자와 조건
uv run python -m agent01.baseline evals/runs/<rag-v9>.jsonl evals/runs/<agent>.jsonl  두 기록에 함께 있는 문항으로 몇 배인지

세는 법: 개발용 문항만. 값은 답당 평균, 첫 글자는 캐시를 읽은 답의 중앙값, 검색은 근거가 있는데 한 번이라도 찾지 않은 문항의 수.
"""
import statistics
import sys
from pathlib import Path

import config
from evalset import load_version
from score import load_run


def measure(run, cases: dict) -> dict:
    """세 숫자와 각각의 분모. 모르는 값은 0으로 채우지 않고 분모에서 빼서 따로 센다."""
    rows = [a for a in run.answers if a["case"] in cases]
    known = [a["cost_usd"] for a in rows if a["cost_usd"] is not None and a["cost_complete"]]
    first = [a["first_text"] for a in rows if a["first_text"] is not None and a.get("cache_read_tokens")]
    needed = {a["case"] for a in rows if cases[a["case"]].expected.docs.status == "근거 있음"}
    skipped = {a["case"] for a in rows if a["case"] in needed and (a.get("retrieval") or {}).get("skipped", True)}
    return {"answers": len(rows), "cost": statistics.mean(known) if known else None, "cost_n": len(known),
            "first": statistics.median(first) if first else None, "first_n": len(first), "needed": len(needed), "skipped": sorted(skipped)}


def main() -> None:
    if not 2 <= len(sys.argv) <= 3:
        sys.exit(__doc__)
    runs = [load_run(Path(p)) for p in sys.argv[1:]]
    if wrong := [r.path.name for r in runs if r.meta.get("evalset_version") != "v2" or r.problems]:
        sys.exit(f"2판을 끝까지 돌린 기록이 아니다: {', '.join(wrong)}")
    both = set.intersection(*({a["case"] for a in r.answers} for r in runs))
    cases = {c.id: c for c in load_version("v2") if not c.holdout and c.id in both}
    found = [measure(r, cases) for r in runs]
    for run, m in zip(runs, found):
        s = run.meta["settings"].get("retrieval") or {}
        read = [a.get("cache_read_tokens") for a in run.answers]
        cache = "켬" if any(read) else "모름" if None in read else "끔"
        print(f"실행 {run.meta['run_id']}\n조건 찾는 때 {s.get('find', '-')} · 색인 {s.get('index', '-')} {s.get('version', '-')} · 캐시 {cache} · 개발용 {len(cases)}문항, 답 {m['answers']}개")
        print("답당 평균 비용  " + ("미측정" if m["cost"] is None else f"{m['cost'] * config.USD_TO_KRW:.3f}원") + f" ({m['cost_n']}/{m['answers']}개)")
        print("첫 글자 중앙값  " + ("미측정" if m["first"] is None else f"{m['first']:.2f}초") + f" (캐시를 읽은 답 {m['first_n']}/{m['answers']}개)")
        print("검색 생략      " + (f"{len(m['skipped'])}/{m['needed']}문항" + (f": {' '.join(m['skipped'])}" if m["skipped"] else "") if s else "해당 없음(찾지 않는 도우미)") + "\n")
    if len(found) == 2:
        old, new = found
        for name, key in (("비용", "cost"), ("첫 글자", "first")):
            ok = old[key] and new[key] is not None
            print(f"{name}: " + (f"{new[key] / old[key]:.2f}배 → {'두 배 이내' if new[key] <= 2 * old[key] else '두 배를 넘는다'}" if ok else "미측정이 있어 판정하지 않는다"))
        print(f"검색 생략: {len(new['skipped'])}문항 → {'0건이다' if not new['skipped'] else '0건이 아니다'}")


if __name__ == "__main__":
    main()
