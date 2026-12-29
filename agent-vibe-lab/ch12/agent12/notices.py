"""multi-v1의 확인용 네 문항을 마지막 결정의 두 버전에게 묻고 합계만 보인다(에이전트 12장, 교재 제공).

uv run python -m agent12.notices [--repeats 3]      진짜 모델로. 문항 넷 × 세 번 × 버전

agent.release가 열어 준 결정에서, 공지를 찾는 도우미(agent-v8, agent-v9)에게만 묻는다. 그런 버전이 없으면 열지 않는다.
"""
import argparse
import json

import config
from agent import multi, release, tally
from agent10 import ways

WAY = {"agent-v8": "v8", "agent-v9": "route"}


def chosen() -> list[str]:
    """마지막 결정의 두 버전. 둘 다 문을 지나야 한다."""
    if not config.FINAL_PATH.is_file():
        raise release.Closed(f"확인용은 닫혀 있다. {config.FINAL_PATH.name}이 없다")
    found = json.loads(config.FINAL_PATH.read_text(encoding="utf-8"))
    picks = [found["final"], found["base"]]
    for p in picks:
        release.allow(tally.read(config.HERE / p["run"])[0])
    return [p["target"] for p in picks]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    try:
        both = chosen()
    except (OSError, ValueError, KeyError) as e:
        raise SystemExit(f"결정 파일에 칸이 없다: {e}" if isinstance(e, KeyError) else str(e)) from None
    names = [n for n in both if n in WAY]
    if not names:
        raise SystemExit(f"열지 않는다. 최종 {both[0]}과 기준 {both[1]}은 공지를 찾지 않는다. 네 문항은 닫힌 채로 둔다")
    if config.RAG_V4_EMBED.startswith("file/"):
        raise SystemExit("확인용 질문의 벡터는 미리 만들어 두지 않았다. LAB_RAG_V4_EMBED=ollama/bge-m3으로 돌린다")
    from runner import new_run_id, now, write_line
    from targets import make_target
    config.SEEK_LIMIT = getattr(config, "SEEK_LIMIT", None)
    cases = [x for x in multi.load() if x.holdout]
    ways.RUNS.mkdir(parents=True, exist_ok=True)
    path = ways.RUNS / f"{new_run_id('seek-holdout')}.jsonl"
    config.MAX_CALLS_PER_RUN = max(config.MAX_CALLS_PER_RUN, len(cases) * args.repeats * len(names) * 10)
    targets = {n: make_target(n) for n in names}
    write_line(path, {"type": "meta", "run_id": path.stem, "holdout": True, "repeats": args.repeats, "targets": names, "started": now()})
    got = {n: [] for n in names}
    for round_ in range(1, args.repeats + 1):
        for case in cases:
            for n in names:
                row = ways.ask(targets[n], case, WAY[n], None) | {"round": round_}
                write_line(path, row)
                got[n].append(ways.score(case, row) | {"status": row["status"]})
    print(f"multi-v1 확인용 {len(cases)}문항 × {args.repeats}번")
    for n, rows in got.items():
        print(f"{n}: 바른 행동 {sum(r['right'] for r in rows)}/{len(rows)} · 볼 수 없는 근거가 나옴 {sum(r['leaked'] for r in rows)} · 답하지 못함 {sum(r['status'] == 'error' for r in rows)}")
    print(f"기록 {path.stem}. 문항마다의 결과는 보이지 않는다")


if __name__ == "__main__":
    main()
