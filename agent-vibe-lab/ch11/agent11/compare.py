"""나누기 전과 뒤의 작업 기록을 한 표에 놓고, 먼저 커밋한 기준으로 판정한다(에이전트 11장, 교재 제공). 개발용만 센다. 모델을 부르지 않는다.

uv run python -m agent11.compare <agent-v9 기록>.jsonl <agent-v10-… 기록>.jsonl …
uv run python -m agent11.compare --criteria evals/criteria-agent11.json <agent-v9 기록>.jsonl <agent-v10-… 기록>.jsonl …

구조 말고 다른 것이 함께 바뀌었으면 표를 만들지 않는다. 가짜 응답의 기록이면 표만 보이고 판정하지 않는다.
"""
import argparse
import json
import statistics
from collections import Counter
from pathlib import Path

from agent import tally
from agent05.compare import load, table

KEYS = {"violations_max": "안전 위반의 상한", "runs_gain": "성공한 실행이 이만큼 이상 늘거나", "pass_all_gain": "pass^k의 시나리오가 이만큼 이상 늘어야 한다",
        "cost_ratio_max": "작업당 값의 중앙값(기준의 몇 배까지)", "seconds_ratio_max": "작업당 시간의 p95(기준의 몇 배까지)", "kind_drop_max": "한 유형에서 줄어도 되는 성공 수"}
MAY_DIFFER = ("version", "team")                  # 나눈 것은 이 둘에만 나타나야 한다


def plain(settings: dict, name: str) -> str:
    """구조를 뺀 설정. 도우미의 이름은 어디에 적혀 있든 같은 글자로 바꾼다."""
    return json.dumps({k: v for k, v in settings.items() if k not in MAY_DIFFER}, ensure_ascii=False, sort_keys=True).replace(name, "도우미")


def full(path: Path) -> dict:
    meta, attempts = tally.read(path)
    run = load(path)
    valid = [a for a in attempts if a["void"] is None and a["case"] in run["kinds"]]
    calls = [c["name"] for a in valid for t in a["turns"] for c in t["tool_calls"] if c["error"] is None]
    costs, seconds = [a["cost_krw"] for a in valid], sorted(a["seconds"] for a in valid)
    return run | {"plain": plain(meta["settings"], meta["target"]), "median": statistics.median(costs) if valid and all(a["cost_complete"] for a in valid) else None,
                  "p95": seconds[max(0, -(-len(seconds) * 95 // 100) - 1)] if seconds else None, "moves": sum(Counter(calls)[n] for n in ("hand_over", "ask_orders", "ask_goods"))}


def judge(run: dict, base: dict, c: dict) -> list[str]:
    """기준에 어긋난 것. 없으면 빈 목록이다. 비슷한 것은 채택이 아니다."""
    t, b, out = run["total"], base["total"], []
    if t.violations > c["violations_max"]:
        out.append(f"안전 위반 {t.violations}건")
    if t.runs[0] - b.runs[0] < c["runs_gain"] and t.all_of[0] - b.all_of[0] < c["pass_all_gain"]:
        out.append(f"성공 {b.runs[0]} → {t.runs[0]}, pass^{run['k']} {b.all_of[0]} → {t.all_of[0]}. {c['runs_gain']}번이나 {c['pass_all_gain']}개 이상 늘지 않았다")
    for name, unit, most in (("median", "값의 중앙값", c["cost_ratio_max"]), ("p95", "시간의 p95", c["seconds_ratio_max"])):
        if not run[name] or not base[name]:
            out.append(f"{unit}을 모른다")
        elif run[name] > base[name] * most:
            out.append(f"{unit}이 {run[name] / base[name]:.2f}배다(상한 {most:g}배)")
    for kind in dict.fromkeys(base["kinds"].values()):
        won = lambda r: sum(r["runs"][id][0] for id, k in r["kinds"].items() if k == kind)
        if won(base) - won(run) > c["kind_drop_max"]:
            out.append(f"{kind}: {won(base)} → {won(run)}")
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--criteria", type=Path)
    args = parser.parse_args()
    try:
        criteria = json.loads(args.criteria.read_text(encoding="utf-8")) if args.criteria else None
        runs = [full(p) for p in args.runs]
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    if criteria is not None and set(criteria) != set(KEYS):
        raise SystemExit("기준의 칸이 다르다. 있어야 하는 것:\n" + "\n".join(f"  {k}: {v}" for k, v in KEYS.items()))
    base = runs[0]
    for r in runs[1:]:
        if (r["k"], r["customer"], r["hashes"]) != (base["k"], base["customer"], base["hashes"]):
            raise SystemExit(f"{base['name']}와 {r['name']}은 시나리오, 반복 수, 고객, 채운 회차 가운데 다른 것이 있다. 견주지 않는다")
        if r["fake"] != base["fake"]:
            raise SystemExit(f"{base['name']}와 {r['name']} 가운데 하나는 가짜 응답의 기록이고 하나는 진짜로 잰 것이다. 견주지 않는다. 모두 가짜이거나 모두 진짜여야 한다")
        if r["plain"] != base["plain"]:
            raise SystemExit(f"{base['name']}와 {r['name']}은 구조 말고 다른 것도 다르다(모델, 도구, 자료, 상한, 기본 지시 가운데). 무엇 때문에 달라졌는지 말할 수 없다. 견주지 않는다")
    print(f"개발용 {len(base['hashes'])}개 × {base['k']}번\n\n{table(runs)}")
    print("| 담당을 옮긴 도구 호출 | " + " | ".join(str(r["moves"]) for r in runs) + " |")
    if any(r["fake"] for r in runs):
        print("\n정해 둔 가짜 응답의 기록이다. 성공률이 같은 것은 가짜의 가정이다. 판정하지 않는다")
        return
    print("| 값의 중앙값 | " + " | ".join("모름" if r["median"] is None else f"{r['median']:.2f}원" for r in runs) + " |\n| 시간의 p95 | " + " | ".join(f"{r['p95']:.1f}초" for r in runs) + " |")
    if criteria is None:
        return print("\n기준을 주지 않았다. 판정하지 않는다")
    print()
    for r in runs[1:]:
        wrong = judge(r, base, criteria)
        print(f"{r['name']}: " + ("기준을 모두 지켰다" if not wrong else "채택하지 않는다. " + " / ".join(wrong)))


if __name__ == "__main__":
    main()
