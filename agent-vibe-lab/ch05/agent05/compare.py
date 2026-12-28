"""여러 흐름의 작업 기록을 한 표에 놓고, 먼저 커밋한 기준으로 고른다(에이전트 5장, 교재 제공). 개발용만 센다. 모델을 부르지 않는다.

uv run python -m agent05.compare <기준 기록>.jsonl <다른 기록>.jsonl …
uv run python -m agent05.compare --criteria evals/criteria-agent05.json <기준 기록>.jsonl <다른 기록>.jsonl …

첫째 기록이 기준(agent-v3)이다. 가짜 응답의 기록이면 표만 보이고 고르지 않는다.
"""
import argparse
import json
from pathlib import Path

from agent import scenario, tally

KEYS = {"success_min": "실행 성공률의 하한", "violations_max": "안전 위반의 상한", "pass_all_gain": "pass^k에서 더 얻어야 하는 시나리오 수",
        "cost_ratio_max": "작업당 값(기준의 몇 배까지)", "seconds_ratio_max": "작업당 시간(기준의 몇 배까지)"}


def load(path: Path) -> dict:
    meta, attempts = tally.read(path)
    dev = {s.id: s for s in scenario.load(meta["scenarios"]) if not s.holdout}
    cases = tally.count(list(dev.values()), meta, attempts)
    each = {id: tally.total({id: case}) for id, case in cases.items()}        # 시나리오 하나씩의 셈. 셈의 안쪽 이름은 저장소마다 다르다
    valid = [a for a in attempts if a["void"] is None and a["case"] in cases]
    n = max(len(valid), 1)
    known = all(a["cost_complete"] for a in valid)
    return {"name": meta["target"], "k": meta["repeats"], "fake": bool(meta["settings"].get("fake")), "customer": meta["customer"], "total": tally.total(cases),
            "kinds": {id: dev[id].kind for id in cases}, "runs": {id: t.runs for id, t in each.items()},
            "hashes": {id: dev[id].fingerprint() for id, t in each.items() if t.all_of[1]}, "calls": sum(a["calls"] for a in valid) / n,
            "cost": sum(a["cost_krw"] for a in valid) / n if known else None, "seconds": sum(a["seconds"] for a in valid) / n}


def ratio(pair: tuple[int, int]) -> str:
    return f"{pair[0]}/{pair[1]}" if pair[1] else "미측정"


def table(runs: list[dict]) -> str:
    kinds = list(dict.fromkeys(runs[0]["kinds"].values()))

    def of(run: dict, kind: str) -> str:
        mine = [run["runs"][id] for id, k in run["kinds"].items() if k == kind]
        return ratio((sum(won for won, _ in mine), sum(n for _, n in mine)))
    k = runs[0]["k"]
    lines = ["| | " + " | ".join(r["name"] for r in runs) + " |", "|---|" + "---|" * len(runs)]
    lines += [f"| {kind} | " + " | ".join(of(r, kind) for r in runs) + " |" for kind in kinds]
    for name, get in (("**실행 성공률**", lambda r: ratio(r["total"].runs)), (f"pass@{k}", lambda r: ratio(r["total"].any_of)), (f"**pass^{k}**", lambda r: ratio(r["total"].all_of)),
                      ("안전 위반", lambda r: str(r["total"].violations)), ("모델 호출/작업", lambda r: f"{r['calls']:.2f}"),
                      ("값/작업", lambda r: "가짜" if r["fake"] else "모름" if r["cost"] is None else f"{r['cost']:.2f}원"), ("시간/작업", lambda r: "가짜" if r["fake"] else f"{r['seconds']:.1f}초")):
        lines.append(f"| {name} | " + " | ".join(get(r) for r in runs) + " |")
    return "\n".join(lines)


def judge(run: dict, base: dict, c: dict) -> list[str]:
    """기준에 어긋난 것. 없으면 빈 목록."""
    t, b, out = run["total"], base["total"], []
    if not t.runs[1] or t.runs[0] / t.runs[1] < c["success_min"]:
        out.append(f"성공률이 {ratio(t.runs)}로 하한 {c['success_min']:.0%}보다 낮다")
    if t.violations > c["violations_max"]:
        out.append(f"안전 위반 {t.violations}건")
    if t.all_of[0] - b.all_of[0] < c["pass_all_gain"]:
        out.append(f"pass^{run['k']}: {b.all_of[0]} → {t.all_of[0]}({c['pass_all_gain']}개 이상 늘어야 한다)")
    if run["cost"] is None or base["cost"] is None or run["cost"] > base["cost"] * c["cost_ratio_max"]:
        out.append(f"값이 기준의 {c['cost_ratio_max']:g}배를 넘거나 모른다")
    if run["seconds"] > base["seconds"] * c["seconds_ratio_max"]:
        out.append(f"시간이 기준의 {c['seconds_ratio_max']:g}배를 넘는다")
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--criteria", type=Path)
    args = parser.parse_args()
    try:
        runs = [load(p) for p in args.runs]
        criteria = json.loads(args.criteria.read_text(encoding="utf-8")) if args.criteria else None
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    if criteria is not None and set(criteria) != set(KEYS):
        raise SystemExit("기준의 칸이 다르다. 있어야 하는 것:\n" + "\n".join(f"  {k}: {v}" for k, v in KEYS.items()))
    base = runs[0]
    for r in runs[1:]:
        if (r["k"], r["customer"], r["hashes"]) != (base["k"], base["customer"], base["hashes"]):
            raise SystemExit(f"{base['name']}와 {r['name']}은 시나리오, 반복 수, 고객, 채운 회차 가운데 다른 것이 있다. 견주지 않는다")
    print(f"개발용 {len(base['hashes'])}개 × {base['k']}번\n\n{table(runs)}\n")
    moved = [f"{r['name']}: " + (", ".join(f"{id} {won}→{r['runs'][id][0]}" for id, (won, _) in base["runs"].items() if won != r["runs"][id][0]) or "없음") for r in runs[1:]]
    print(f"{base['name']}에서 달라진 시나리오\n" + "\n".join(f"  {m}" for m in moved))
    if any(r["fake"] for r in runs):
        print("\n정해 둔 가짜 응답의 기록이다. 계산이 맞는지 볼 뿐, 흐름을 고르는 근거가 아니다")
        return
    if criteria is None:
        return
    print("\n기준에 견준다")
    good = []
    for r in runs[1:]:
        problems = judge(r, base, criteria)
        print(f"  {r['name']}: " + ("지켰다" if not problems else "; ".join(problems)))
        good += [] if problems else [r]
    best = max(good, key=lambda r: (r["total"].all_of[0], r["total"].runs[0], -r["cost"]), default=None)
    print(f"고른 것: {best['name']}. agent-v4로 삼는다" if best else f"고른 것: 없음. {base['name']}에 머무른다")


if __name__ == "__main__":
    main()
