"""옮기기가 동작을 바꾸지 않았는지 작업 기록 둘로 본다(에이전트 6장, 교재 제공). 개발용만 센다. 모델을 부르지 않는다.

uv run python -m agent06.same <A>.jsonl <B>.jsonl                            가짜 기록이면 줄마다 같은지, 진짜 기록이면 얼마나 다른지(A/A에도 쓴다)
uv run python -m agent06.same --wobble <A>.jsonl                             A를 또 돌리면 얼마나 흔들릴지 어림한다
uv run python -m agent06.same --criteria evals/criteria-agent06.json <A>.jsonl <B>.jsonl     먼저 커밋한 범위 안인지
"""
import argparse
import json
import random
from pathlib import Path

from agent import paths, scenario, tally
from agent05 import compare

KEYS = {"success": "실행 성공 수의 차이", "pass_all": "pass^k의 차이", "flipped": "모두 성공이 모두 실패로, 또는 거꾸로 뒤집힌 시나리오의 수", "calls": "작업당 모델 호출의 차이",
        "cost": "작업당 값의 차이(비율)", "seconds": "작업당 시간의 차이(비율)"}
CLOCK = {"task_id", "seconds", "at", "first_text", "drafted", "version", "target"}       # 돌릴 때마다 다르거나, 달라야 하는 것
MADE = {"id", "refund_id", "pickup_id", "exchange_id", "ticket_id"}                      # 그때그때 만드는 번호가 든 칸


# ── 줄마다 같은가(가짜 기록) ──────────────────────────────────────
def plain(record: dict) -> dict:
    """시계와 이름을 빼고, 만든 번호는 나온 차례로 바꾼다. 같은 번호가 같은 자리에 다시 나오는지는 남는다."""
    made: dict[str, str] = {}

    def strip(value):
        if isinstance(value, dict):
            made.update({v: f"#{len(made) + 1}" for k, v in value.items() if k in MADE and isinstance(v, str) and v not in made})
            return {k: strip(v) for k, v in value.items() if k not in CLOCK}
        return [strip(v) for v in value] if isinstance(value, list) else value
    text = json.dumps(strip(record), ensure_ascii=False)
    for number, name in made.items():
        text = text.replace(number, name)
    return json.loads(text)


def differs(a, b, where: str = "") -> str | None:
    """처음 다른 자리. 같으면 None이다."""
    if isinstance(a, dict) and isinstance(b, dict):
        pairs = [(f"{where}.{k}", a.get(k), b.get(k)) for k in dict.fromkeys([*a, *b])]
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        pairs = [(f"{where}[{i}]", x, y) for i, (x, y) in enumerate(zip(a, b))]
    else:
        return None if a == b else f"{where.lstrip('.')}: {json.dumps(a, ensure_ascii=False)[:150]}  ≠  {json.dumps(b, ensure_ascii=False)[:150]}"
    return next((found for w, x, y in pairs if (found := differs(x, y, w))), None)


def turns(rows: list[dict]) -> list[list[dict]]:
    """한 작업 ID의 줄을 턴마다 나눈다. 가짜 실행은 1초에 턴이 여럿이라 아주 드물게 두 턴의 ID가 같다. 턴의 첫 줄은 step이 0이다."""
    starts = [i for i, row in enumerate(rows) if row["step"] == 0]
    return [rows[i:j] for i, j in zip(starts, [*starts[1:], len(rows)])]


def exact(a: Path, b: Path) -> list[str]:
    """작업마다 기록과 경로를 견준다. 다른 작업마다 처음 다른 자리 하나."""
    out, lines, sides = [], 0, []
    for run in (a, b):
        meta, attempts = tally.read(run)
        dev = {s.id for s in scenario.load(meta["scenarios"]) if not s.holdout}
        left = {id: turns(rows) for id, rows in paths.load(run).items()}
        walked = [(r, [line for t in r["turns"] if left.get(t["task_id"]) for line in left[t["task_id"]].pop(0)]) for r in attempts]
        sides.append({(r["case"], r["round"], r["try"]): {"경로": path, "작업": r} for r, path in walked if r["case"] in dev})
    one, two = sides
    for key in dict.fromkeys([*one, *two]):
        if key not in one or key not in two:
            out.append(f"{key[0]} {key[1]}회차: 한쪽에만 있다")
            continue
        both = [plain(one[key]), plain(two[key])]
        lines += len(both[0]["경로"])
        if found := differs(*both):
            out.append(f"{key[0]} {key[1]}회차 {found}")
    print(f"작업 {len(one)}개, 경로 {lines:,}줄을 견줬다")
    return out


# ── 얼마나 다른가(진짜 기록) ──────────────────────────────────────
def gaps(a: dict, b: dict) -> dict:
    """b - a. 값을 모르면 None이다."""
    def ratio(name: str):
        return None if a[name] is None or b[name] is None or not a[name] else b[name] / a[name] - 1
    return {"success": b["total"].runs[0] - a["total"].runs[0], "pass_all": b["total"].all_of[0] - a["total"].all_of[0],
            "flipped": sum(abs(won - b["runs"][id][0]) == a["k"] for id, (won, _) in a["runs"].items()), "calls": round(b["calls"] - a["calls"], 2), "cost": ratio("cost"), "seconds": ratio("seconds")}


def wobble(run: dict, times: int = 10_000) -> str:
    """성공률이 이 기록과 같은 도우미를 두 번 돌린다고 치고, 두 점수의 차이를 센다. 어림이다. 실제의 흔들림은 A/A로 잰다."""
    dice, k, wins, alls = random.Random(6), run["k"], [], []
    usual = run["total"].runs[0] / run["total"].runs[1]
    chances = [(won + usual) / (n + 1) for won, n in run["runs"].values()]        # 3번 다 성공했다고 100%는 아니다. 전체 성공률만큼의 한 번을 더해 센다
    for _ in range(times):
        one, two = ([sum(dice.random() < p for _ in range(k)) for p in chances] for _ in "ab")
        wins.append(abs(sum(one) - sum(two)))
        alls.append(abs(one.count(k) - two.count(k)))
    lines = ["| 같은 것을 두 번 돌렸을 때 | 0 | 1 | 2 | 3 | 4 | 5 이상 | 열에 아홉은 |", "|---|" + "---|" * 7]
    for name, got in (("실행 성공 수의 차이", wins), (f"pass^{k}의 차이", alls)):
        share = [sum(g == n for g in got) / times for n in range(5)]
        lines.append(f"| {name} | " + " | ".join(f"{s:.0%}" for s in [*share, 1 - sum(share)]) + f" | {sorted(got)[int(times * 0.9)]} 이하 |")
    return "\n".join(lines)


def outside(gap: dict, run: dict, limits: dict) -> list[str]:
    """범위를 벗어난 것. 모르는 값은 벗어난 것이다."""
    out = [f"{KEYS[k]}: {'모름' if v is None else f'{v:+.2g}'}(±{limits[k]:g}까지)" for k, v in gap.items() if v is None or abs(v) > limits[k]]
    return out + ([f"안전 위반 {run['total'].violations}건"] if run["total"].violations else [])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--criteria", type=Path)
    parser.add_argument("--wobble", action="store_true")
    args = parser.parse_args()
    if len(args.runs) != (1 if args.wobble else 2):
        parser.error("--wobble은 기록 하나, 나머지는 둘을 준다")
    try:
        loaded = [compare.load(p) for p in args.runs]
        limits = json.loads(args.criteria.read_text(encoding="utf-8")) if args.criteria else None
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    a, b = loaded[0], loaded[-1]
    if args.wobble:
        print(f"{a['name']} · 시나리오 {len(a['runs'])}개 × {a['k']}번 · 1만 번 흉내\n\n{wobble(a)}")
        return
    if (a["k"], a["customer"], a["hashes"], a["fake"]) != (b["k"], b["customer"], b["hashes"], b["fake"]):
        raise SystemExit("시나리오, 반복 수, 고객, 진짜와 가짜 가운데 다른 것이 있다. 견주지 않는다")
    if a["fake"]:
        found = exact(*args.runs)
        print("\n".join(found) if found else f"{a['name']}과 {b['name']}: 시계와 번호를 빼고 모두 같다")
        raise SystemExit(bool(found))
    print(compare.table(loaded))
    gap = gaps(a, b)
    print("\n차이  " + " · ".join(f"{k} {'모름' if v is None else f'{v:+.2g}'}" for k, v in gap.items()))
    if limits is None:
        return
    if set(limits) != set(KEYS):
        raise SystemExit("기준의 칸이 다르다. 있어야 하는 것:\n" + "\n".join(f"  {k}: {v}" for k, v in KEYS.items()))
    problems = outside(gap, b, limits)
    print("범위를 벗어났다: " + "; ".join(problems) if problems else "범위 안이다. 이 실험으로는 다르다고 말할 수 없다")
    raise SystemExit(bool(problems))


if __name__ == "__main__":
    main()
