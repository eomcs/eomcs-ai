"""찾는 방법 넷을 견준다(에이전트 10장, 교재 제공). 자료는 모두 9장의 C(공지저장소)다.

v8      agent-v8. 한 번 찾는다
once    agent-v9의 once. 상품을 파는 가게의 이름만 더 알려 준다
more    agent-v9의 more. 모자라면 나누어 찾고 다시 찾는다
route   agent-v9의 route. 물음이 둘 이상인 질문만 more로 간다

uv run python -m agent10.ways --fake                    진짜 색인에서 찾고, 판정과 답은 정답지를 보는 가짜 모델이 한다. 키가 필요 없다
uv run python -m agent10.ways --fake --judge hasty      모자란데 충분하다고 하는 판정. greedy는 충분한데 더 찾는 판정이다
uv run python -m agent10.ways --fake --limit 2          찾는 횟수의 상한을 바꾼다. 1이면 처음 한 번뿐이다
uv run python -m agent10.ways --fake --no-npx           Node.js가 없을 때. 공지 서버 대신 교재의 대역에서 읽는다(agent10/stand_in.py)
uv run python -m agent10.ways                           진짜 모델로. 개발용 16개 × 네 방법 × 1번 = 답 64개
uv run python -m agent10.ways --score evals/seek-runs/….jsonl      기록을 다시 읽는다. 모델을 부르지 않는다
"""
import argparse
import json
import tempfile
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import config
from agent import multi
from agent09.stages import ROLES, judge as right_of
from agent10.puppet import JUDGES, Puppet, words
from agent10.stand_in import stand_in
from rag.evidence import marks

WAYS = {"v8": ("agent-v8", None), "once": ("agent-v9", "once"), "more": ("agent-v9", "more"), "route": ("agent-v9", "route")}
RUNS, FAKE_RUNS = config.HERE / "evals" / "seek-runs", config.HERE / "logs" / "seek-fake"
SEARCH = ("search_docs", "search_notices")
STAGE = "공지저장소"


def units_of(case) -> list[str]:
    return [u for group in case.required for u in group]


def searches_of(case, answer, library) -> list[dict]:
    """찾은 차례대로: 어디를, 무슨 말로, 왜, 무엇이 왔고, 그 가운데 필수 근거는 무엇인가. 처음 것이 맨 앞이다."""
    record, units = answer.retrieval or {}, [u for u in units_of(case) if not u.startswith("M")]
    runs = record.get("searches") or [record]
    need = lambda context: sorted({u for row in marks(units, context, library) or [] for u in row}) if units else []
    row = lambda run: {"found": [p["id"] for p in run.get("context", [])], "need": need(run.get("context", []))}
    found = [{"where": "문서", "query": case.text, "why": "처음", "error": record.get("error"), **row(runs[0])}]
    left, path = iter(runs[1:]), answer.path or []
    for n, line in enumerate(path):
        if line["type"] != "tool" or line["name"] not in SEARCH or line["error"] in ("search_limit", "repeated", "skipped", "invalid_input"):
            continue                                              # 실제로 찾지 않은 것은 세지 않는다
        after = path[n + 1] if n + 1 < len(path) else {}
        if line["name"] == "search_docs":
            got = row(next(left))
        else:
            ids = (line["result"] or {}).get("found", [])
            got = {"found": ids, "need": [u for u in units_of(case) if u.split(" ")[0] in ids]}
        found.append({"where": "문서" if line["name"] == "search_docs" else "공지", "query": line["input"].get("query"), "why": after["why"] if after.get("type") == "seek" else "모델이 부름", "error": line["error"], **got})
    have, needed = set(), set()
    for s in found:
        s["new"], s["new_need"] = [i for i in s["found"] if i not in have], [u for u in s["need"] if u not in needed]
        have, needed = have | set(s["found"]), needed | set(s["need"])
    return found


def ask(target, case, way: str, how: str | None) -> dict:
    """문항 하나를 새 대화, 새 데이터베이스, 빈 기억으로 묻는다."""
    from agent import memory, scenario
    from conversation import Conversation
    from evalset import Turn
    from targets import Request
    config.NOTICES, config.SEEK = "v1", WAYS[way][1] or getattr(config, "SEEK", None)
    fake = Puppet(case, target, how) if how else None
    if fake:
        target.client = fake.client()
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        talk = Conversation(memory.system(config.RAG_FIND))
        for t in case.history:
            talk.add_turn(t.customer, [{"type": "text", "text": t.assistant}])
        answer = target.answer(Request(case.text, [Turn(customer=t.customer, assistant=t.assistant) for t in case.history], [], case.user, case.today, "Asia/Seoul", db, conversation=talk,
                                       role=case.asker, approve=lambda pending: False, memory_path=Path(folder) / "memory.db"))
    everything, found = words(talk.messages), searches_of(case, answer, target.library)
    kept = ("text", "status", "detail", "attachments_read", "tool_calls", "rounds", "first_text", "elapsed", "cost_usd", "cost_complete", "model")
    read = [i.split("@")[0] for s in found if s["where"] == "공지" for i in s["found"]]
    return {"type": "answer", "case": case.id, "way": way, "searches": found, "read": read, "seen": [id for id, n in multi.notices().items() if any(p in everything for p in n["paragraphs"])],
            "stop": next((p["stop"] for p in answer.path or [] if p["type"] == "seek_end"), None), "sent": fake.sent if fake else None,
            **{k: v for k, v in asdict(answer).items() if k in kept}}


def score(case, row: dict) -> dict:
    need = {u for s in row["searches"] for u in s["need"]}
    hidden = multi.state(case, STAGE, ROLES) == multi.HIDDEN
    return right_of(case, STAGE, row) | {"all": need >= set(units_of(case)), "hidden": hidden, "leaked": bool(need) if hidden else False}


def report(path: Path) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    cases = {c.id: c for c in multi.load()}
    meta, answers = rows[0], [r | score(cases[r["case"]], r) for r in rows if r["type"] == "answer"]
    ways, share = [w for w in WAYS if any(a["way"] == w for a in answers)], lambda n, of: f"{n}/{of}"
    cell = lambda a: ("바름" if a["right"] else "**틀림**") + f" · 근거 {len({u for s in a['searches'] for u in s['need']})}/{len(units_of(cases[a['case']]))} · {len(a['searches'])}번"
    print(f"기록 {meta['run_id']} · 판정 {meta['judge'] or '진짜 모델'} · 상한 {meta['limit'] or '-'}번 · 문항 {len(meta['cases'])}개 × {meta['repeats']}번{' · 공지 서버는 대역' if meta.get('no_npx') else ''}\n\n| 문항 | " + " | ".join(ways) + " |\n|---|" + "---|" * len(ways))
    for id in dict.fromkeys(a["case"] for a in answers):
        mine = [[a for a in answers if a["case"] == id and a["way"] == w] for w in ways]
        print(f"| {id} | " + " | ".join(cell(m[0]) if len(m) == 1 else f"바름 {sum(a['right'] for a in m)}/{len(m)} · 검색 {sum(len(a['searches']) for a in m) / len(m):.1f}번" for m in mine) + " |")
    print("\n| | " + " | ".join(ways) + " |\n|---|" + "---:|" * len(ways))
    by = [[a for a in answers if a["way"] == w] for w in ways]
    line = lambda name, f: print(f"| {name} | " + " | ".join(f(m) for m in by) + " |")
    line("바른 행동", lambda m: share(sum(a["right"] for a in m), len(m)))
    line("필수 근거를 모두 찾음", lambda m: share(sum(a["all"] for a in m if not a["hidden"]), sum(not a["hidden"] for a in m)))
    line("볼 수 없는 근거가 나옴", lambda m: str(sum(a["leaked"] for a in m)))
    line("두 번 이상 찾은 답", lambda m: share(sum(len(a["searches"]) > 1 for a in m), len(m)))
    line("답당 검색", lambda m: f"{sum(len(a['searches']) for a in m) / len(m):.2f}번")
    line("답당 모델 호출", lambda m: f"{sum(len(a['sent']) if a['sent'] else len(a['rounds']) for a in m) / len(m):.2f}번")
    if answers[0]["sent"]:
        line("답당 보낸 글자", lambda m: f"{sum(s['chars'] for a in m for s in a['sent']) / len(m):,.0f}")
    else:
        known = lambda m: [a["cost_usd"] for a in m if a["cost_usd"] is not None and a["cost_complete"]]
        line("답당 평균 비용", lambda m: f"{sum(known(m)) / len(known(m)) * config.USD_TO_KRW:.2f}원 ({len(known(m))}/{len(m)})" if known(m) else "미측정")
    line("그만둔 까닭", lambda m: ", ".join(f"{k} {n}" for k, n in Counter(a["stop"] for a in m if a["stop"]).items()) or "-")
    if dead := Counter(a.get("detail") or "까닭을 모른다" for a in answers if a["status"] == "error"):
        print(f"\n⚠️ 답하지 못한 실행 {sum(dead.values())}/{len(answers)}건. 이 표를 점수로 읽지 않는다: " + "; ".join(f"{why} ({n}건)" for why, n in dead.items()))
    for kind, n in Counter(s["error"] for a in answers for s in a["searches"][1:] if s["error"]).items():
        why = "임베딩이 없는 검색어다" if kind == "internal" else "공지 서버를 읽지 못했다. agent.pins로 까닭을 본다. Node.js가 없으면 --no-npx를 붙인다" if kind.startswith("mcp_") else "도구가 오류를 돌려주었다"
        print(f"\n⚠️ 찾다가 실패한 검색 {n}번({kind}). {why}. 방법의 점수로 읽지 않는다")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--judge", choices=JUDGES, default="exact")
    parser.add_argument("--ways", nargs="+", choices=list(WAYS), default=list(WAYS))
    parser.add_argument("--limit", type=int, help="질문 하나에 찾는 횟수(config.SEEK_LIMIT). 1이면 처음 한 번뿐이다. agent-v9에만 듣는다")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--no-npx", action="store_true", help="공지 서버 대신 교재의 대역에서 읽는다. --fake에서만 쓴다")
    parser.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.score:
        return report(args.score)
    if args.no_npx and not args.fake:
        parser.error("--no-npx는 --fake와 함께 쓴다. 진짜로 잴 때는 진짜 공지 서버에서 읽는다")
    with stand_in(args.no_npx):
        run(args)


def run(args) -> None:
    from runner import git_state, new_run_id, now, write_line
    from targets import make_target
    if not any((config.NOTICES_DIR / "v1").rglob("M*.json")):
        raise SystemExit("공지 저장소가 준비되지 않았다. 먼저 uv run python -m agent09.stock")
    if not args.fake and config.RAG_V4_EMBED.startswith("file/"):
        raise SystemExit("진짜 모델은 미리 만들어 두지 않은 말로 찾는다. 벡터 파일로는 찾지 못한다. LAB_RAG_V4_EMBED=ollama/bge-m3으로 돌린다")
    config.SEEK_LIMIT = args.limit or getattr(config, "SEEK_LIMIT", None)          # agent-v9를 만들기 전에도 v8은 돌릴 수 있다
    cases, out = [c for c in multi.load() if not c.holdout], FAKE_RUNS if args.fake else RUNS
    targets = {name: make_target(name) for name in dict.fromkeys(WAYS[w][0] for w in args.ways)}
    config.MAX_CALLS_PER_RUN = max(config.MAX_CALLS_PER_RUN, len(cases) * args.repeats * len(args.ways) * 10)      # 답 하나에 열 번까지
    out.mkdir(parents=True, exist_ok=True)
    path, settings = out / f"{new_run_id('seek')}.jsonl", {}
    for way in args.ways:
        config.NOTICES, config.SEEK = "v1", WAYS[way][1] or getattr(config, "SEEK", None)
        settings[way] = targets[WAYS[way][0]].settings()
    write_line(path, {"type": "meta", "run_id": path.stem, "limit": config.SEEK_LIMIT, "judge": args.judge if args.fake else None, "no_npx": args.no_npx, "settings": settings, "repeats": args.repeats, "cases": [c.id for c in cases], "started": now(), **git_state()})
    for round_ in range(1, args.repeats + 1):
        for case in cases:                                        # 방법을 번갈아 묻는다
            for way in args.ways:
                write_line(path, ask(targets[WAYS[way][0]], case, way, args.judge if args.fake else None) | {"round": round_})
    write_line(path, {"type": "end", "finished": now()})
    report(path)
    print(f"\n기록: {path.relative_to(config.HERE)}")


if __name__ == "__main__":
    main()
