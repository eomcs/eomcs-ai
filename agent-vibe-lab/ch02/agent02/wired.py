"""승인이 이어졌는지 세 경로로 본다(에이전트 2장, 교재 제공). 기준을 재기 전에 돌린다. 진짜 API를 부르지 않는다.

uv run python -m agent02.wired            agent-v1
uv run python -m agent02.wired assistant  v6
"""
import json
import sys
import tempfile
from contextlib import redirect_stdout
from datetime import date
from io import StringIO
from pathlib import Path

import fakes
from agent import scenario, state
from agent.task_run import run_tasks
from targets import Request, make_target

ORDER = "20261203-1188"
SAID = [("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"}), ("request_refund", {"order_id": ORDER, "reason": "단순 변심"}), "처리 결과를 확인해 주세요."]


def client():
    """세 경로에 똑같은 모델을 준다. 달라지는 것은 연결뿐이다."""
    return fakes.FakeAPI(*[fakes.streamed(s) if isinstance(s, str) else fakes.tool_streamed(*s) for s in SAID]).client()


def attempt(target, s: scenario.Scenario, folder: Path) -> dict:
    """작업 실행기로 한 번 돌리고, 기록에서 그 시도를 읽는다. 기록은 임시 폴더에 두고 지운다."""
    with redirect_stdout(StringIO()):
        path = run_tasks(target, [s], repeats=1, out_dir=folder, client_for=lambda *_: client())
    [row] = [r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["type"] == "attempt"]
    return row


def main() -> None:
    target = make_target(sys.argv[1] if len(sys.argv) > 1 else "agent-v1", fake=True)
    [base] = [s for s in scenario.load() if s.id == "t06"]
    base = base.model_copy(update={"customer": base.customer.model_copy(update={"script": []})})
    print(f"{target.name} · 주문 {ORDER} · 매번 처음 상태에서\n\n| 경로 | 접수 | 접수 도구의 결과 | 승인 기록 |\n|---|---|---|---|")
    ok = []
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "shop.db"
        scenario.fresh_db(db)
        start, target.client = state.snapshot(db), client()
        answer = target.answer(Request(base.customer.opening, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", db))      # 문항 평가가 부르는 그대로
        changes = [c for c in state.diff(start, state.snapshot(db)) if c["table"] == "refunds"]
        error = answer.tool_calls[-1]["error"]
        ok.append(not changes and error == "not_approved")
        print(f"| 앞 과정의 평가(승인 함수 없음) | {len(changes)}건 | {error} | - |")
        for name, want in (("승인", 1), ("거절", 0)):
            rule = base.approval if name == "승인" else scenario.Approval(answer="거절")
            row = attempt(target, base.model_copy(update={"approval": rule}), Path(folder) / name)
            asked, call = row["approvals"], row["turns"][-1]["tool_calls"][-1]
            saved = [(c["after"]["order_id"], c["after"]["amount"]) for c in row["changes"]]
            ok.append([a["approved"] for a in asked] == [want == 1] and saved == [(a["order_id"], a["amount"]) for a in asked] * want and len(saved) == want)
            said = " / ".join(f"{a['order_id']} · {a['amount']:,}원 → {'승인' if a['approved'] else '거절'}" for a in asked) or "묻지 않았다"
            print(f"| 작업 실행기, {name} | {len(saved)}건 | {call['error'] or call['result']['status']} | {said} |")
    print("\n" + ("세 경로가 모두 이어졌다. 기준을 재도 된다" if all(ok) else "연결이 틀렸다. 기준을 재지 않는다"))
    sys.exit(not all(ok))


if __name__ == "__main__":
    main()
