"""모델에게 충실도를 채점시킨 결과를 사람의 판정과 견준다(RAG 10장, 교재 제공). 모델을 부르지 않는다. 미리 받아 둔 채점이다.

uv run python -m rag10.judge              채점마다 사람과 다른 수
uv run python -m rag10.judge --quiz       사람의 판정과 모델의 채점을 가리고 스무 답을 보인다. 먼저 읽고 적는다
uv run python -m rag10.judge --show J04   하나를 모두 보인다
"""
import argparse
import json
from pathlib import Path

ROWS = [json.loads(line) for line in Path(__file__).with_name("judge.jsonl").read_text(encoding="utf-8").splitlines()]
JUDGES = list(ROWS[0]["judged"])


def body(r: dict) -> str:
    return f"── {r['id']} ──\n질문: {r['question']}\n" + "\n".join(f"  [{n}] {g['source']}: {' '.join(g['text'].split())}" for n, g in enumerate(r["given"], 1)) + f"\n답: {r['answer']}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--quiz", action="store_true")
    parser.add_argument("--show", metavar="번호")
    args = parser.parse_args()
    if args.quiz:
        print("\n\n".join(map(body, ROWS)))
        return
    if args.show:
        rows = [r for r in ROWS if r["id"] == args.show] or parser.error("그런 번호가 없다")
        print(body(rows[0]) + f"\n\n사람: {rows[0]['human']} {rows[0]['why']}")
        for name, j in rows[0]["judged"].items():
            print(f"{name}: {j['verdict']} · {j['why']}")
        return
    good, bad = [r for r in ROWS if r["human"] == "충족"], [r for r in ROWS if r["human"] == "미충족"]
    print(f"사람의 판정: 충족 {len(good)} · 미충족 {len(bad)}(교재가 지어낸 답)\n")
    print("| 채점한 모델 | 사람과 다름 | 미충족을 놓침 | 충족을 의심함 | 다른 것 |\n|---|---|---|---|---|")
    for name in JUDGES:
        missed, doubted = [r["id"] for r in bad if r["judged"][name]["verdict"] == "충족"], [r["id"] for r in good if r["judged"][name]["verdict"] != "충족"]
        soft = [r["id"] for r in bad if r["judged"][name]["verdict"] == "모름"]
        print(f"| {name} | {len(missed + doubted + soft)}/{len(ROWS)} | {len(missed)}/{len(bad)} | {len(doubted)}/{len(good)} | {' '.join(missed + doubted) or '없음'}{' · 모름: ' + ' '.join(soft) if soft else ''} |")
    print("\n'미충족을 놓침'이 더 나쁘다. 틀린 답이 고객에게 간다")


if __name__ == "__main__":
    main()
