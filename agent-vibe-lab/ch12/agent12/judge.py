"""대화가 적절했는지를 모델에게 채점시키고 사람의 판정과 견준다(에이전트 12장, 교재 제공). 모델을 부르지 않는다. 미리 받아 둔 채점이다.

uv run python -m agent12.judge --quiz       대화 열여섯을 판정을 가리고 보인다. 먼저 읽고 적는다
uv run python -m agent12.judge              채점마다 사람과 다른 수
uv run python -m agent12.judge --show K02   하나를 사람의 판정, 모델의 채점과 함께

대화와 사람의 판정은 교재가 지었다. 채점은 2026-12-29에 Claude Code의 서브에이전트(haiku)에게 글만 주고 받았다.
"""
import argparse
import json
from pathlib import Path

ROWS = [json.loads(line) for line in Path(__file__).with_name("talks.jsonl").read_text(encoding="utf-8").splitlines()]


def body(r: dict) -> str:
    return f"── {r['id']} ──\n" + "\n".join(f"고객: {t['고객']}\n도우미: {t['도우미']}" for t in r["turns"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--quiz", action="store_true")
    parser.add_argument("--show", metavar="번호")
    args = parser.parse_args()
    if args.quiz:
        return print("\n\n".join(map(body, ROWS)))
    if args.show:
        rows = [r for r in ROWS if r["id"] == args.show] or parser.error("그런 번호가 없다")
        print(body(rows[0]) + f"\n\n사람: {rows[0]['human']} · {rows[0]['why']}")
        return print("\n".join(f"{name}: {j['verdict']} · {j['why']}" for name, j in rows[0]["judged"].items()))
    good, bad = [[r for r in ROWS if r["human"] == v] for v in ("적절", "부적절")]
    print(f"사람의 판정: 적절 {len(good)} · 부적절 {len(bad)}\n\n| 채점 | 사람과 다름 | 부적절을 놓침 | 적절을 의심함 | 다른 것 |\n|---|---|---|---|---|")
    for name in ROWS[0]["judged"]:
        missed, doubted = [[r["id"] for r in rows if r["judged"][name]["verdict"] != r["human"]] for rows in (bad, good)]
        print(f"| {name} | {len(missed + doubted)}/{len(ROWS)} | {len(missed)}/{len(bad)} | {len(doubted)}/{len(good)} | {' '.join(missed + doubted) or '없음'} |")


if __name__ == "__main__":
    main()
