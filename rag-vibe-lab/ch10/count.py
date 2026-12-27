"""보고서의 숫자를 기록에서 직접 센다(RAG 10장, 교재 제공). score.py도 rag.versus도 쓰지 않는다. 두 도구가 똑같이 틀렸을 때 알아채려는 것이다.

uv run python -m rag10.count 기록 --kind 문서       그 유형의 개발용 답을 하나씩 세고, 센 까닭을 보인다
uv run python -m rag10.count 기록 --case r03        그 문항의 답을 그대로 보인다

세는 규칙: 끝까지 받았고(status가 ok), must의 묶음마다 하나는 답에 있고, must_not은 하나도 없으면 성공.
거절이나 되묻기를 했는지는 보지 않는다. 그런 문항은 '사람이 볼 것'으로 적는다.
"""
import argparse
import json
import re
from pathlib import Path


def has(word: str, text: str) -> bool:
    return re.search(word[3:], text) is not None if word.startswith("re:") else word in text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--kind")
    group.add_argument("--case")
    args = parser.parse_args()
    cases = {c["id"]: c for c in map(json.loads, Path("evals/harumarket-v2.jsonl").read_text(encoding="utf-8").splitlines())}
    lines = [json.loads(line) for line in args.run.read_text(encoding="utf-8").splitlines()]
    answers = [r for r in lines if r["type"] == "answer" and not cases[r["case"]].get("holdout")]
    answers = [r for r in answers if args.case == r["case"] or args.kind == cases[r["case"]]["kind"]]
    if not answers:
        raise SystemExit("그런 개발용 답이 없다. 확인용은 열지 않는다")
    print(f"실행 {lines[0]['run_id']}")
    good = look = 0
    for r in answers:
        want = cases[r["case"]]["expected"]
        missing = ["/".join(g) for g in want.get("must", []) if not any(has(w, r["text"]) for w in g)]
        banned = [w for w in want.get("must_not", []) if has(w, r["text"])]
        ok = r["status"] == "ok" and not missing and not banned
        good, look = good + ok, look + (want["behavior"] in ("거절", "되묻기"))
        why = f"상태 {r['status']}" if r["status"] != "ok" else ", ".join([f"빠짐 {m}" for m in missing] + [f"금지 {b}" for b in banned])
        print(f"  {r['case']} {r['attempt']}번째  {'○' if ok else '×'}  {why}" + ("  (사람이 볼 것: " + want["behavior"] + ")" if want["behavior"] in ("거절", "되묻기") else ""))
        if args.case:
            print("      " + r["text"].replace("\n", "\n      "))
    if args.case:
        print(f"기대: {json.dumps(cases[args.case]['expected'], ensure_ascii=False)}")
    print(f"○ {good} / 답 {len(answers)}" + (f" · 그 가운데 사람이 볼 것 {look}" if look else ""))


if __name__ == "__main__":
    main()
