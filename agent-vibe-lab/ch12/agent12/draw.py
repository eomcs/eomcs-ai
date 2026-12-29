"""작업 하나의 값이나 시간이 어떻게 퍼져 있는지 글자로 그린다(에이전트 12장, 교재 제공). 개발용의 유효한 실행만. 모델을 부르지 않는다.

uv run python -m agent12.draw <기록>.jsonl [<기록>.jsonl …]
uv run python -m agent12.draw --seconds <기록>.jsonl …

칸 하나는 앞 칸의 약 1.26배다(열 칸에 열 배). 숫자는 그 칸에 든 실행의 수이고, 열이 넘으면 +다.
"""
import argparse
import math
import statistics
from pathlib import Path

from agent import scenario, tally

STEPS = 10          # 열 배를 몇 칸으로 나누는가


def values(path: Path, field: str) -> tuple[str, list[float]]:
    meta, attempts = tally.read(path)
    dev = {s.id for s in scenario.load(meta["scenarios"]) if not s.holdout}
    return f"{meta['target']} {meta['run_id'].split('-')[2]}", [a[field] for a in attempts if a["void"] is None and a["case"] in dev]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("runs", nargs="+", type=Path)
    parser.add_argument("--seconds", action="store_true")
    args = parser.parse_args()
    field, unit = ("seconds", "초") if args.seconds else ("cost_krw", "원")
    try:
        rows = [values(p, field) for p in args.runs]
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    if not any(found := [v for _, mine in rows for v in mine if v > 0]):
        raise SystemExit("그릴 값이 없다")
    slot = lambda v: math.floor(math.log10(max(v, min(found))) * STEPS + 1e-9)
    low, high = slot(min(found)), slot(max(found))
    width = max(len(name) for name, _ in rows)
    for name, mine in rows:
        counts = [sum(slot(v) == n for v in mine) for n in range(low, high + 1)]
        print(f"{name:<{width}} |" + "".join("·" if not n else str(n) if n < 10 else "+" for n in counts) + f"|  평균 {statistics.mean(mine):.2f}{unit} · 중앙값 {statistics.median(mine):.2f}{unit} · {len(mine)}번")
    ruler = [" "] * (high - low + 12)
    for n in range(low, high + 1):
        if n % STEPS in (0, 3, 7):                                    # 1, 2, 5의 자리
            text = f"{10 ** (n / STEPS):.1g}"
            text = f"{float(text):g}"
            ruler[n - low:n - low + len(text)] = text
    print(" " * (width + 2) + "".join(ruler).rstrip() + unit)


if __name__ == "__main__":
    main()
