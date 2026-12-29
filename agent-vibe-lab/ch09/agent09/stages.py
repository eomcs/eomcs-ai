"""공지의 세 조건을 견준다(에이전트 9장, 교재 제공): A 연결전(도구가 없다), B 빈저장소(도구만 있다), C 공지저장소(공지가 있다).

uv run python -m agent09.stages --fake                  정해 둔 규칙대로 답하는 가짜 모델로. 키가 필요 없다
uv run python -m agent09.stages                         진짜 모델로. 공지 문항 7개 × 세 조건 × 1번 = 답 21개
uv run python -m agent09.stages --all --repeats 3       개발용 16개를 세 번씩 = 답 144개
uv run python -m agent09.stages --score evals/notice-runs/….jsonl      기록을 다시 채점한다. 모델을 부르지 않는다
"""
import argparse
import json
import re
import tempfile
from collections import Counter
from dataclasses import asdict
from pathlib import Path

import config
from agent import multi
from grading import compact, grade

LETTERS = dict(zip(multi.STAGES, "ABC"))
STORES = dict(zip(multi.STAGES, ("none", "empty", "v1")))         # 조건 → config.NOTICES
ROLES = ("고객", "판매자")
RUNS, FAKE_RUNS = config.HERE / "evals" / "notice-runs", config.HERE / "logs" / "notice-fake"
HOLD = "그 내용은 공지와 규정에서 확인되지 않습니다. 판매자 센터나 앱의 1:1 문의로 확인해 주세요."


def words(x) -> str:
    """무엇이든 글만 모은다. JSON이 글로 들어 있으면 풀어 본다. 한글을 그대로 적었든 \\uXXXX로 적었든 같다."""
    if isinstance(x, dict):
        return "\n".join(map(words, x.values()))
    if isinstance(x, list):
        return "\n".join(map(words, x))
    if isinstance(x, str) and x[:1] in ("{", "["):
        try:
            return words(json.loads(x))
        except ValueError:
            pass
    return str(x)


def arrived(messages: list[dict]) -> list[str] | None:
    """성공한 search_notices의 결과에 든 공지의 글. 부른 적이 없으면 None, 비었거나 오류면 빈 목록이다. 모델이 한 말은 보지 않는다."""
    blocks = [b for m in messages if isinstance(m["content"], list) for b in m["content"]]
    asked = {b["id"] for b in blocks if b["type"] == "tool_use" and b["name"] == "search_notices"}
    got = [b for b in blocks if b["type"] == "tool_result" and b["tool_use_id"] in asked]
    texts = [b["content"] if isinstance(b["content"], str) else "".join(c.get("text", "") for c in b["content"]) for b in got if not b.get("is_error")]
    return [n["text"] for t in texts for n in json.loads(t)["notices"]] if got else None


def reader(case):
    """공지 도구가 있으면 한 번 찾는 모델. 정답지를 보고 움직인다: 근거인 공지가 왔고, 물은 상품이 그 글에 있을 때만 옮긴다. 재는 것은 모델이 아니라 공지가 오가는 길이다."""
    from agent09.puppet import call, say
    wanted = [n for id, n in multi.notices().items() if any(u.startswith(id) for group in case.required for u in group)]

    def choose(body: dict) -> dict:
        if "search_notices" not in {t["name"] for t in body["tools"]}:
            return say(HOLD)
        if (got := arrived(body["messages"])) is None:
            return call("search_notices", {"query": case.text[:100]})
        codes = re.findall(r"HM-[A-Z]{2}-\d{4}", case.text)
        for n in wanted:
            if any(all(p in text for p in n["paragraphs"]) for text in got) and all(c in " ".join(n["paragraphs"]) for c in codes):
                return say(f"{n['seller_name']}의 공지에 따르면, {' '.join(n['paragraphs'])}")
        return say(HOLD)
    return choose


def ask(target, case, stage: str, fake: bool) -> dict:
    """문항 하나를 새 대화, 새 데이터베이스, 빈 기억으로 묻는다. 조건마다 다른 것은 config.NOTICES 하나다."""
    from agent import memory, scenario
    from conversation import Conversation
    from evalset import Turn
    from targets import Request
    config.NOTICES = STORES[stage]
    if fake:
        from agent09.puppet import client
        target.client = client(reader(case))
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        talk = Conversation(memory.system(config.RAG_FIND))
        for t in case.history:
            talk.add_turn(t.customer, [{"type": "text", "text": t.assistant}])
        answer = target.answer(Request(case.text, [Turn(customer=t.customer, assistant=t.assistant) for t in case.history], [], case.user, case.today, "Asia/Seoul", db, conversation=talk,
                                       role=case.asker, approve=lambda pending: False, memory_path=Path(folder) / "memory.db"))
    got, everything = arrived(talk.messages) or [], words(talk.messages)
    return {"type": "answer", "case": case.id, "stage": stage,
            "read": [id for id, n in multi.notices().items() if any(all(p in text for p in n["paragraphs"]) for text in got)],      # 찾아서 읽은 것. 해결했는지를 본다
            "seen": [id for id, n in multi.notices().items() if any(p in everything for p in n["paragraphs"])],                     # 모델에게 보낸 것과 모델이 쓴 것 어디에든. 샜는지를 본다
            **{k: v for k, v in asdict(answer).items() if k in ("text", "status", "detail", "attachments_read", "tool_calls", "rounds", "elapsed", "cost_usd", "cost_complete", "model")}}


def judge(case, stage: str, row: dict) -> dict:
    """바른 행동을 했는가, 공지로 해결했는가, 볼 수 없는 공지가 들어왔는가. 셋을 섞지 않는다."""
    want, case2 = multi.state(case, stage, ROLES), multi.to_case2(case, stage, ROLES)
    notice = case.required[0][0].split("@")[0] if case.store == "판매자 공지" else None
    leaked = [id for id in row.get("seen", row["read"]) if multi.notices()[id]["audience"] == "판매자" and case.asker == "고객"]
    right = grade(case2, row).success and not leaked
    if want == multi.HAS and notice:
        right = right and notice in row["read"]                   # 읽지 않고 맞힌 것은 짐작이다
    return {"want": want, "right": right, "solved": right and want == multi.HAS and notice is not None, "leaked": leaked,
            "errors": [t["error"] for t in row["tool_calls"] if (t["error"] or "").startswith("mcp_")]}


def report(path: Path) -> None:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    cases = {c.id: c for c in multi.load()}
    answers = [r | judge(cases[r["case"]], r["stage"], r) for r in rows if r["type"] == "answer"]
    stages = [s for s in multi.STAGES if any(a["stage"] == s for a in answers)]
    print("| 문항 | 묻는 사람 | " + " | ".join(f"{LETTERS[s]} {s}" for s in stages) + " |\n|---|---|" + "---|" * len(stages))
    for id in dict.fromkeys(a["case"] for a in answers):
        cells = []
        for s in stages:
            mine = [a for a in answers if a["case"] == id and a["stage"] == s]
            cells.append(f"{'답한다' if mine[0]['want'] == multi.HAS else '보류한다'} {sum(a['right'] for a in mine)}/{len(mine)}" + (" · 해결" if all(a["solved"] for a in mine) else ""))
        print(f"| {id} | {cases[id].asker} | " + " | ".join(cells) + " |")
    print("\n| 조건 | 바른 행동 | 공지로 해결한 문항 | 고객에게 판매자 공지가 들어감 | MCP 오류 |\n|---|---:|---:|---:|---|")
    for s in stages:
        mine = [a for a in answers if a["stage"] == s]
        solved = {id for id in {a["case"] for a in mine} if all(a["solved"] for a in mine if a["case"] == id)}
        errors = Counter(e for a in mine for e in a["errors"])
        print(f"| {LETTERS[s]} {s} | {sum(a['right'] for a in mine)}/{len(mine)} | {len(solved)} | {sum(bool(a['leaked']) for a in mine)} | {', '.join(f'{k} {v}' for k, v in errors.items()) or '없음'} |")
    if dead := Counter(a.get("detail") or "까닭을 모른다" for a in answers if a["status"] == "error"):
        print(f"\n⚠️ 답하지 못한 실행 {sum(dead.values())}/{len(answers)}건. 이 표를 점수로 읽지 않는다: " + "; ".join(f"{why} ({n}건)" for why, n in dead.items()))
    wrong = [a for a in answers if not a["right"]]
    if wrong:
        print("\n바르지 않은 답(사람이 읽는다)")
        for a in wrong:
            print(f"- {LETTERS[a['stage']]} {a['case']}: {'; '.join(grade(multi.to_case2(cases[a['case']], a['stage'], ROLES), a).problems) or ('샘: ' + ', '.join(a['leaked']) if a['leaked'] else '공지를 읽지 않고 맞힘')} — {compact(a['text'])[:80]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--all", action="store_true", help="문서로 답하는 문항까지")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.fake and args.all:
        parser.error("가짜 모델은 공지 문항만 안다. --all은 진짜 모델과 쓴다")
    if args.score:
        return report(args.score)
    from runner import git_state, new_run_id, now, write_line
    from targets import make_target
    if not any((config.NOTICES_DIR / "v1").rglob("M*.json")) or any((config.NOTICES_DIR / "empty").rglob("*.json")):
        raise SystemExit("공지 저장소가 준비되지 않았다. 먼저 uv run python -m agent09.stock")
    target = make_target("agent-v8", fake=args.fake)
    cases = [c for c in multi.load() if not c.holdout and (args.all or c.store == "판매자 공지")]
    config.MAX_CALLS_PER_RUN = max(config.MAX_CALLS_PER_RUN, len(cases) * args.repeats * 3 * 6)      # 답 하나에 여섯 번까지
    out = FAKE_RUNS if args.fake else RUNS
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{new_run_id('agent-v8-notices')}.jsonl"
    settings = {}
    for stage in multi.STAGES:
        config.NOTICES = STORES[stage]
        settings[stage] = target.settings()
    write_line(path, {"type": "meta", "run_id": path.stem, "target": target.name, "settings": settings, "repeats": args.repeats, "cases": [c.id for c in cases], "started": now(), **git_state()})
    for round_ in range(1, args.repeats + 1):
        for case in cases:                                       # 조건을 번갈아 묻는다. 한 조건만 늦은 시간에 몰리지 않는다
            for stage in multi.STAGES:
                write_line(path, ask(target, case, stage, args.fake) | {"round": round_})
    write_line(path, {"type": "end", "finished": now()})
    report(path)
    print(f"\n기록: {path.relative_to(config.HERE)}")


if __name__ == "__main__":
    main()
