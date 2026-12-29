"""같은 행동을 담당에게 나누어 시키면 호출과 글자가 얼마나 느나(에이전트 11장, 교재 제공). 가짜 모델로 돈다. API를 부르지 않는다.

uv run python -m agent11.bill [t05,t12]       개발용 시나리오를 한 번씩. 약 15초

도우미마다 행동을 똑같이 정해 두었다. 그러니 이 표는 "나눈 모양만으로 더 드는 것"이다. 성공률은 말해 주지 않는다.
"""
import json
import sys
import tempfile
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import config
from agent import customer, plays, scenario
from agent.task_run import Attempt
from targets import TARGETS, make_target

NAMES = tuple(n for n in ("agent-v9", "agent-v10-handoff", "agent-v10-supervisor") if n in TARGETS)      # 만들어 등록한 것만 센다
size = lambda x: len(json.dumps(x, ensure_ascii=False))


def walk(name: str, scenarios) -> list[dict]:
    """모델 호출마다 한 줄: 작업, 담당, 앞부분(도구와 지시)과 메시지의 글자."""
    config.LOG_PATH = config.LOG_PATH.with_name(f"fake-{name}.jsonl")          # 프로세스마다 따로 적는다
    config.MAX_CALLS_PER_RUN = 10_000
    target, play, out = make_target(name), plays.player(name), []
    with tempfile.TemporaryDirectory() as folder:
        for s in scenarios:
            target.client = play(s, 1)
            sent = target.client._client._transport.handler.requests
            attempt = Attempt(target, s, customer.Script(s), Path(folder) / "shop.db")
            attempt.run()
            lines = [row for row in attempt.path if row["type"] == "model"]
            if len(lines) != len(sent):
                raise SystemExit(f"{name} {s.id}: 보낸 요청 {len(sent)}개와 경로의 호출 {len(lines)}개가 다르다")
            for request, line in zip(sent, lines):
                body = json.loads(request.content)
                head = {"tools": body.get("tools", []), "system": body.get("system")}
                out.append({"case": s.id, "seat": line.get("seat") or ("옮겨 적기" if not body.get("tools") else "단일"), "head": json.dumps(head, ensure_ascii=False), "messages": size(body["messages"])})
    return out


def main() -> None:
    wanted = sys.argv[1].split(",") if len(sys.argv) > 1 else None
    scenarios = [s for s in scenario.load() if not s.holdout and (wanted is None or s.id in wanted)]
    if not scenarios:
        raise SystemExit("개발용에 없는 시나리오다. 확인용은 12장까지 돌리지 않는다")
    with ProcessPoolExecutor(len(NAMES)) as pool:
        walked = dict(zip(NAMES, pool.map(partial(walk, scenarios=scenarios), NAMES)))
    base = walked[NAMES[0]]
    print(f"개발용 시나리오 {len(scenarios)}개 × 1번 · 정해 둔 같은 행동\n\n| | 모델 호출 | 보낸 글자 | 앞부분을 캐시에서 읽으면 | 서로 다른 앞부분 |\n|---|---|---|---|---|")
    times = lambda f, rows: f"{f(rows):,.0f}({f(rows) / f(base):.2f}배)"
    total = lambda rows: sum(len(r["head"]) + r["messages"] for r in rows)
    cached = lambda rows: sum(len(r["head"]) * config.PRICES[config.MODEL].get("cache_read", 1.0) + r["messages"] for r in rows)
    for name, rows in walked.items():
        heads = {r["head"] for r in rows if r["seat"] != "옮겨 적기"}
        print(f"| {name} | {times(len, rows)} | {times(total, rows)} | {times(cached, rows)} | {len(heads)} |")
    print("\n| 도우미 | 자리 | 호출 | 호출마다의 앞부분 | 호출마다의 메시지 |\n|---|---|---|---|---|")
    for name, rows in walked.items():
        for seat, n in Counter(r["seat"] for r in rows).items():
            mine = [r for r in rows if r["seat"] == seat]
            print(f"| {name} | {seat} | {n} | {sum(len(r['head']) for r in mine) // n:,} | {sum(r['messages'] for r in mine) // n:,} |")
    sat = {name: len({r["case"] for r in rows if r["seat"] not in ("옮겨 적기", "단일")}) for name, rows in walked.items() if name != NAMES[0]}
    print("\n팀이 한 번이라도 앉은 작업: " + " · ".join(f"{k} {v}/{len(scenarios)}" for k, v in sat.items()))


if __name__ == "__main__":
    main()
