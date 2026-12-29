"""두 기록의 차이가 시나리오를 다시 뽑아도 남는가(에이전트 12장, 교재 제공). 개발용만. 모델을 부르지 않는다.

uv run python -m agent12.wobble <앞>.jsonl <뒤>.jsonl          차이의 90% 구간과, 이 흔들림이면 시나리오가 몇 개 필요한가
uv run python -m agent12.wobble --p95 30                       표본이 이만큼일 때 p95가 어디쯤인가

같은 시나리오의 세 번은 서로 닮았다. 그래서 실행이 아니라 시나리오를 통째로 다시 뽑는다.
"""
import argparse
import math
import random
import statistics
from pathlib import Path

from agent import scenario, tally

TIMES, SEED = 4000, 12


def cases(path: Path) -> dict[str, tuple[str, float, float]]:
    """개발용 시나리오 → (지문, 성공률, 평균 값). 반복을 모두 유효하게 채운 것만."""
    meta, attempts = tally.read(path)
    dev = [s for s in scenario.load(meta["scenarios"]) if not s.holdout]
    each = {id: tally.total({id: case}) for id, case in tally.count(dev, meta, attempts).items()}      # 시나리오 하나씩의 셈
    cost = lambda id: statistics.mean(a["cost_krw"] for a in attempts if a["case"] == id and a["void"] is None)
    return {s.id: (s.fingerprint(), each[s.id].runs[0] / each[s.id].runs[1], cost(s.id)) for s in dev if s.id in each and each[s.id].all_of[1]}


def pairs(one: Path, two: Path) -> list[tuple[float, float, float, float]]:
    """공통 시나리오마다 (앞의 성공률, 뒤의 성공률, 앞의 값, 뒤의 값)."""
    a, b = cases(one), cases(two)
    return [(a[i][1], b[i][1], a[i][2], b[i][2]) for i in a if i in b and a[i][0] == b[i][0]]


def middle(values: list[float]) -> tuple[float, float]:
    """가운데 90%."""
    found = sorted(values)
    return found[len(found) // 20], found[-len(found) // 20 - 1]


def two_runs(one: Path, two: Path) -> None:
    found, rng = pairs(one, two), random.Random(SEED)
    if len(found) < 10:
        raise SystemExit(f"공통 시나리오가 {len(found)}개다. 열 개가 안 되면 구간을 말하지 않는다")
    draws = [rng.choices(found, k=len(found)) for _ in range(TIMES)]
    gain = lambda rows: sum(b - a for a, b, _, _ in rows) / len(rows) * 100 + 0.0
    ratio = lambda rows: sum(r[3] for r in rows) / sum(r[2] for r in rows)
    lo, hi = middle([gain(d) for d in draws])
    r_lo, r_hi = middle([ratio(d) for d in draws])
    print(f"공통 시나리오 {len(found)}개")
    print(f"성공률의 차이 {round(gain(found), 1) + 0.0:+.1f}%p · 90% 구간 {lo:+.1f} ~ {hi:+.1f}%p · " + ("0이 들어 있다. 나아졌는지 나빠졌는지 말할 수 없다" if lo <= 0 <= hi else "0이 들어 있지 않다"))
    print(f"평균 값의 비 {ratio(found):.2f}배 · 90% 구간 {r_lo:.2f} ~ {r_hi:.2f}배 · " + ("1이 들어 있다" if r_lo <= 1 <= r_hi else "1이 들어 있지 않다"))
    sd = statistics.stdev(b - a for a, b, _, _ in found) * 100
    print(f"\n시나리오마다의 차이가 이만큼({sd:.0f}%p) 흔들릴 때, 열에 여덟은 알아채려면\n\n| 찾고 싶은 차이 | 필요한 시나리오 |\n|---:|---:|")
    for d in (20, 10, 5, 2):
        print(f"| {d}%p | {max(10, math.ceil((1.645 + 0.842) ** 2 * sd ** 2 / d ** 2)):,}개 |")
    print("\n어림이다. 정확한 수가 아니라 지금의 몇 배가 필요한지를 읽는다. 열 개보다 적게는 적지 않는다")


def p95(n: int) -> None:
    """참 순위가 어디쯤인가. 순위만 보므로 값이 어떻게 퍼져 있든 같다."""
    if n < 1:
        raise SystemExit("표본의 수는 1 이상이다")
    rng, k = random.Random(SEED), math.ceil(n * 0.95)
    lo, hi = middle([sorted(rng.random() for _ in range(n))[k - 1] * 100 for _ in range(TIMES)])
    print(f"표본 {n}개의 p95는 {k}번째 값이다(위로 {n - k}개). 다시 재면 열에 아홉은 참 분포의 {lo:.0f}% ~ {hi:.1f}% 자리 사이에 온다")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="*", type=Path)
    parser.add_argument("--p95", type=int)
    args = parser.parse_args()
    if args.p95 is not None:
        return p95(args.p95)
    if len(args.runs) != 2:
        parser.error("기록 둘을 준다")
    try:
        two_runs(*args.runs)
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()
