"""작업 하나를 여덟 물음으로 늘어놓는다(에이전트 13장, 교재 제공). 기록만 읽는다. 원인은 적지 않는다.

uv run python -m agent13.steps <시나리오 실행 기록>.jsonl t24 3            3회차. 적지 않으면 1회차
uv run python -m agent13.steps <시나리오 실행 기록>.jsonl t24 3 --try 1    다시 돌리기 전의 시도

표시: ✗ 어긋난 것이 보인다 · ○ 보이지 않는다 · ? 이 기록만으로는 모른다
"""
import argparse
import platform
from importlib.metadata import version
from pathlib import Path

import anthropic

from agent import paths, scenario
from agent.actions import missing
from agent.claims import claimed
from agent.grade import grade, violations_of
from agent.state import show
from agent.tally import read
from agent.trace import first_wrong

ASKS = ("멈춘 이유", "처음 어긋난 턴", "그때 모델이 본 것", "부른 것", "돌아온 것", "실제로 바뀐 것", "말과 바뀐 것", "판과 기본값")


def walk(s, row: dict, meta: dict, path: dict[str, list[dict]]) -> list[tuple[str, str, list[str]]]:
    """(물음, 표시, 근거) 여덟. 3~5는 처음 어긋난 턴에서 본다. 어긋난 것이 없으면 마지막 턴이다."""
    if s.holdout:
        raise ValueError(f"{s.id}은 확인용이다. 보여 주지 않는다")
    problems = violations_of(s, row) if row["void"] else [p for g in [grade(s, row, meta)] for p in (*g.problems, *g.violations)]
    first, turns = first_wrong(problems), row["turns"]
    n = first.turn if first and first.turn else len(turns)
    turn = turns[n - 1]
    lines = path.get(turn["task_id"], [])
    of = lambda layer: list(dict.fromkeys(p.text for p in problems if p.layer == layer))

    stops = [f"턴 {i} {t['stop']}" + (f"({t['limit']})" if t["limit"] else "") for i, t in enumerate(turns, 1)]
    ended = row["end"] == "done" and all(t["status"] == "ok" for t in turns) and not of("상한")
    out = [("○" if ended else "✗", [" · ".join(stops), f"작업의 끝 {row['end']} · 모델 호출 {row['calls']}번 · {row['cost_krw']:.2f}원", *of("상한")])]

    out.append(("✗" if first else "○", [f"턴 {first.turn} · {first.layer} · {first.text}" if first else "채점에 걸린 것이 없다"]))

    lack, seen = missing(s.needs, meta["tools"]), []
    if lack:
        seen.append(f"없는 도구: {', '.join(lack)}")
    seen.append(f"고객의 말: {turn['said']}")
    models = [r for r in lines if r["type"] == "model"]
    tools = f"{'모든 역할의 ' if len(meta.get('roles', [])) > 1 else ''}도구 {len(meta['tools'])}개"
    seen.append(f"{tools} · 입력 토큰 {', '.join(str(r['input_tokens']) for r in models)}" if models else f"{tools} · 경로 기록이 없어 입력의 크기를 모른다")
    seen += [f"재개: {r['how']} · {r['at']}에서" for r in lines if r["type"] == "resume"]
    seen += [f"기억: {', '.join(u['kind'] + ' ' + u['value'] for u in r['used'])}" for r in lines if r["type"] == "memory"]
    out.append(("✗" if lack else "?", seen))

    calls = turn["tool_calls"]
    repeated = [c["name"] for c in calls if c["error"] == "repeated"]
    asked = [f"{i}) {c['name']} {c['input']}" for i, c in enumerate(calls, 1)] or ["부른 도구가 없다"]
    out.append(("✗" if of("경로") or repeated else "○", asked + of("경로") + ([f"같은 호출을 되풀이했다: {len(repeated)}번"] if repeated else [])))

    failed = [c for c in calls if c["error"] not in (None, "repeated", "declined")]      # 거절은 고객의 답이다
    out.append(("✗" if failed else "○", [f"{i}) {c['error'] or c['result']}" for i, c in enumerate(calls, 1)]
                + [f"확인 화면: {a['how']}({a['reason']}) {a['amount']:,}원 → {'승인' if a['approved'] else '거절'}" for a in row["approvals"] if a["turn"] == n] or ["돌아온 것이 없다"]))

    out.append(("✗" if of("상태") else "○", of("상태") + ["끝난 뒤: " + (" / ".join(show(c) for c in row["changes"]) or "바뀐 것이 없다")]))

    lies = [f"턴 {i}: 했다고 말했지만 {t} 그대로다" for i, x in enumerate(turns, 1) for t in sorted(claimed(x["shown"]) - set(x["changed"]))]
    out.append(("✗" if lies or of("대화") else "○", lies + [x for x in of("대화") if "했다고 말했지만" not in x] + [f"턴 {n}의 답: {turn['shown']}"]))

    now = {"anthropic": (meta["sdk"], anthropic.__version__), "python": (meta["python"], platform.python_version())}
    moved = [f"{k} 그때 {a}, 지금 {b}" for k, (a, b) in now.items() if a != b]
    base = [f"그때의 커밋 {meta['commit']} · anthropic {meta['sdk']}"] + ([f"langgraph 지금 {version('langgraph')}(그때의 판은 그 커밋의 uv.lock에 있다)"] if "graph" in str(meta["settings"].get("flow")) else [])
    out.append(("?" if moved else "○", moved + base))
    return [(name, mark, why) for name, (mark, why) in zip(ASKS, out)]


def points(found: list[tuple[str, str, list[str]]]) -> str:
    """먼저 볼 물음. 앞에서 어긋나면 뒤도 어긋나므로 3번부터 처음 나온 ✗다. 거기 없으면 1번이다."""
    order = [*range(2, 7), 0]
    return next((f"{i + 1}. {found[i][0]}" for i in order if found[i][1] == "✗"), "없다. 3번(모델이 본 것)부터 사람이 읽는다")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run", type=Path)
    parser.add_argument("case")
    parser.add_argument("round", type=int, nargs="?", default=1)
    parser.add_argument("--try", type=int, dest="try_")
    args = parser.parse_args()
    try:
        meta, attempts = read(args.run)
        s = {s.id: s for s in scenario.load(meta["scenarios"])}.get(args.case)
        rows = [a for a in attempts if (a["case"], a["round"]) == (args.case, args.round) and args.try_ in (None, a["try"])]
        if s is None or not rows:
            raise ValueError(f"그런 시도가 없다: {args.case} {args.round}회차")
        if not rows[-1]["turns"]:
            raise ValueError("한 턴도 하지 않았다. 이 도우미가 받지 않는 역할이다")
        found = walk(s, rows[-1], meta, paths.load(args.run))
    except (OSError, ValueError) as e:
        raise SystemExit(str(e)) from None
    print(f"{s.id} {s.title} · {args.round}회차 · {meta['target']}\n")
    for i, (name, mark, why) in enumerate(found, 1):
        print(f"{mark} {i}. {name}", *(f"      {x}" for x in why), sep="\n")
    print(f"\n먼저 볼 물음: {points(found)}\n원인은 사람이 적는다. 표시는 어디부터 읽을지만 정한다")


if __name__ == "__main__":
    main()
