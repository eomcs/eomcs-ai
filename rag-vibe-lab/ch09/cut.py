"""관련이 낮은 것을 점수로 버리면(RAG 9장, 교재 제공). 8장의 검색 기록에서 의미 검색 1위의 코사인 유사도를 두 무리로 나누어 센다. 개발용만 본다.

uv run python -m rag09.cut <rag-v8의 검색 기록>
"""
import argparse
from pathlib import Path

from evalset import load_search
from score import load_run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    run = load_run(parser.parse_args().run)
    cases = {c.id: c for c in load_search() if not c.holdout}
    groups = {"근거 있음": [], "근거 없음": []}
    for a in run.answers:
        lane = (a["retrieval"].get("lanes") or {}).get("vector")
        if (case := cases.get(a["case"])) and lane:          # Hit.score는 순위를 합친 점수라 쓰지 않는다(7장)
            groups[case.docs.status].append((lane[0][1], case))
    yes, no = (sorted(groups[name], key=lambda pair: pair[0]) for name in groups)
    if not yes or not no:
        raise SystemExit("의미 검색의 점수가 없는 기록이다. rag-v8의 검색 기록을 넣는다")
    print(f"답이 문서에 있는 질문 {len(yes)}개: 가장 낮은 것 " + ", ".join(f"{s:.3f} {c.id}" for s, c in yes[:4]))
    print(f"답이 문서에 없는 질문 {len(no)}개")
    for s, c in no:
        print(f"  {s:.3f} {c.id} {c.text[:40]}")
    print("\n| 이보다 낮으면 버린다 | 답이 있는데 버린다 | 답이 없는데 통과한다 |\n|---|---|---|")
    for line in (0.60, 0.65, 0.70, 0.75, 0.80, 0.81):
        print(f"| {line:.2f} | {sum(s < line for s, _ in yes)} | {sum(s >= line for s, _ in no)} |")


if __name__ == "__main__":
    main()
