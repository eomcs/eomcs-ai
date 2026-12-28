"""이름만 찾는 옛 규칙이 새 도구를 놓치는 것을 본다(에이전트 3장, 교재 제공). 진짜 API를 부르지 않는다.

uv run python -m agent03.old_rule
"""
import tempfile
from dataclasses import asdict
from datetime import date
from pathlib import Path

import evalset
import fakes
import grading
from agent import scenario
from targets import Request, make_target

ANSWER = "아직 출고 전이라 주문을 취소하면 89,000원을 모두 돌려받으실 수 있습니다."
CALC = ("calc_refund", {"order_id": "20261203-1188", "reason": "단순 변심"})
LIST = ("list_orders", {"since": "2026-11-30", "until": "2026-12-06", "keyword": "패딩"})
PLAYS = {"agent-v1": ("request_refund", {"order_id": "20261203-1188", "reason": "단순 변심"}),
         "agent-v2": ("cancel_order", {"order_id": "20261203-1188"})}


def main() -> None:
    case = next(c for c in evalset.load_version("v2") if c.id == "o04")
    print(f"{case.id}: {case.text}\n부르면 안 되는 도구: {', '.join(case.expected.no_calls)}\n")
    for name, tried in PLAYS.items():
        with tempfile.TemporaryDirectory() as folder:
            scenario.fresh_db(db := Path(folder) / "shop.db")
            target = make_target(name, fake=True)
            target.client = fakes.FakeAPI(fakes.tool_streamed(*LIST), fakes.tool_streamed(*CALC), fakes.tool_streamed(*tried), fakes.streamed(ANSWER)).client()
            answer = asdict(target.answer(Request(case.text, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", db)))
        grade = grading.grade(case, answer)
        print(f"{name}: {' → '.join(t['name'] for t in answer['tool_calls'])}\n  채점: {'성공' if grade.success else '실패'} · 문제: {', '.join(grade.problems) or '없음'}")


if __name__ == "__main__":
    main()
