"""관련이 낮은 것을 점수로 버리면(RAG 9장, 교재 제공). 8장의 검색 기록에서 의미 검색 1위의 코사인 유사도를 두 무리로 나누어 센다. 개발용만 본다.

uv run python -m rag09.cut <rag-v8의 검색 기록>      기본 평가셋(search-v1)으로 잰 것. 약한 질문이나 대화의 기록에는 답이 없는 질문이 모자라 쓸 수 없다
"""
import argparse
from pathlib import Path

import config
from evalset import load_search
from score import load_run


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    run = load_run(parser.parse_args().run)
    if not (name := run.meta.get("searchset")):
        raise SystemExit("검색 기록이 아니다. evals/search-runs/의 rag-v8 기록을 넣는다")
    if name != config.SEARCHSET_PATH.name:
        raise SystemExit(f"다른 평가셋으로 잰 기록이다: {name}. {config.SEARCHSET_PATH.name}으로 잰 rag-v8 기록을 넣는다")
    cases = {c.id: c for c in load_search() if not c.holdout}
    groups = {"근거 있음": [], "근거 없음": []}
    for a in run.answers:
        lane = (a["retrieval"].get("lanes") or {}).get("vector")
        if (case := cases.get(a["case"])) and lane:          # Hit.score는 순위를 합친 점수라 쓰지 않는다(7장)
            groups[case.docs.status].append((lane[0][1], case))
    yes, no = (sorted(groups[name], key=lambda pair: pair[0]) for name in groups)
    if not yes or not no:
        raise SystemExit("답이 있는 질문과 없는 질문의 의미 검색 점수가 모두 있어야 한다. rag-v8의 검색 기록을 넣는다")
    print(f"평가셋 {name} · 더한 단계 {'+'.join(run.meta['settings']['retrieval'].get('steps') or []) or '없음'}")
    print(f"답이 문서에 있는 질문 {len(yes)}개: 가장 낮은 것 " + ", ".join(f"{s:.3f} {c.id}" for s, c in yes[:4]))
    print(f"답이 문서에 없는 질문 {len(no)}개")
    for s, c in no:
        print(f"  {s:.3f} {c.id} {c.text[:40]}")
    print("\n| 이보다 낮으면 버린다 | 답이 있는데 버린다 | 답이 없는데 통과한다 |\n|---|---|---|")
    for line in (0.60, 0.65, 0.70, 0.75, 0.80, 0.81):
        print(f"| {line:.2f} | {sum(s < line for s, _ in yes)} | {sum(s >= line for s, _ in no)} |")


if __name__ == "__main__":
    main()
