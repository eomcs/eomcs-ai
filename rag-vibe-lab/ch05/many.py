"""많이 시도하면 우연히 좋아진다(RAG 5장, 교재 제공). 교재가 미리 잰 고정 길이 스물네 가지의 기록만 읽는다.

uv run python -m rag05.many            스물네 가지의 표
uv run python -m rag05.many --halves   개발용을 반으로 나눠, 한쪽에서 고른 것을 다른 쪽에서 잰다
"""
import argparse
import json
import random
from pathlib import Path

BOOK = json.loads(Path(__file__).with_name("sweep-v1.json").read_text(encoding="utf-8"))
RUNS, CASES = BOOK["runs"], len(BOOK["ids"])
TURNS = 4_000   # 반으로 나누는 일을 이만큼 되풀이한다


def halves(tries: int, pool: list[dict], seed: int = 5) -> tuple[float, float]:
    """pool에서 tries가지를 골라 앞의 반에서 가장 좋은 것을 뽑는다. 그것이 앞의 반과 뒤의 반에서 맞은 비율의 평균."""
    dice, here, there, half = random.Random(seed), 0.0, 0.0, CASES // 2
    for _ in range(TURNS):
        order = dice.sample(range(CASES), CASES)
        a, b = order[:half], order[half:]
        best = max(dice.sample(pool, tries), key=lambda r: sum(r["dev"][i] == "1" for i in a))
        here += sum(best["dev"][i] == "1" for i in a) / len(a)
        there += sum(best["dev"][i] == "1" for i in b) / len(b)
    return here / TURNS, there / TURNS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--halves", action="store_true")
    parser.add_argument("--limit", type=int, default=998, help="넣는 글자가 이보다 적은 것만 고른다")
    args = parser.parse_args()
    if not args.halves:
        print(f"| 크기 | 겹침 | 조각 | 넣은 글자 | 개발용 {CASES} | 확인용 {BOOK['holdout_cases']} |\n|---|---|---|---|---|---|")
        for r in RUNS:
            print(f"| {r['size']} | {r['overlap']} | {r['chunks']:,} | {r['chars']:,} | {r['dev'].count('1')} | {r['holdout']} |")
        return
    pool = [r for r in RUNS if r["chars"] <= args.limit]
    print(f"넣는 글자가 {args.limit:,} 이하인 {len(pool)}가지\n\n| 시도한 수 | 고른 반에서 | 다른 반에서 | 부풀려진 만큼 |\n|---|---|---|---|")
    for tries in sorted({1, 2, 4, 8, len(pool)} & set(range(1, len(pool) + 1))):
        here, there = halves(tries, pool)
        print(f"| {tries} | {here:.3f} | {there:.3f} | {here - there:+.3f} |")


if __name__ == "__main__":
    main()
