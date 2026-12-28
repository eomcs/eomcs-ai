"""고객이 첫 글을 언제 보는가(에이전트 4장, 교재 제공). 진짜 API를 부르지 않는다.

uv run python -m agent04.when agent-v2
uv run python -m agent04.when agent-v3      agent-v3을 만든 뒤

가짜 모델이 세 글자마다 0.03초씩 쉰다. 초는 모양을 보려는 것이지 진짜 모델의 속도가 아니다.
"""
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import fakes
from agent import scenario
from agent04.shared import system_of
from conversation import Conversation
from targets import Request, make_target

ORDER = "20261128-3305"
RETURN = ("create_return", {"order_id": ORDER, "reason": "단순 변심"})
TALKS = [      # 이름, 고객의 말, 모델이 차례로 할 일
    ("묻고 답하기", "반품하면 얼마 받아요?", [fakes.streamed("반품 배송비 3,000원을 뺀 49,000원을 돌려받으실 수 있습니다. 접수해 드릴까요?")]),
    ("먼저 말하고 부르기", "반품해 주세요.", [fakes.tool_streamed(*RETURN, text="반품을 접수했습니다."), fakes.streamed("49,000원을 돌려드립니다.")]),
]


def main() -> None:
    target = make_target(sys.argv[1] if len(sys.argv) > 1 else "agent-v2", fake=True)
    print(f"{target.name}\n\n| 이야기 | 모델의 첫 글자 | 고객이 본 첫 글 | 확인 화면이 뜬 때 | 고객이 본 글 |\n|---|---|---|---|---|")
    with tempfile.TemporaryDirectory() as folder:
        for name, said, steps in TALKS:
            db, asked = Path(folder) / "shop.db", []
            scenario.fresh_db(db)
            target.client = fakes.FakeAPI(*steps, gap=0.03).client()
            start = time.perf_counter()
            answer = target.answer(Request(said, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", db, conversation=Conversation(system_of(target.name)),
                                           approve=lambda pending: asked.append(time.perf_counter() - start) or True))
            stop = answer.path[-1]
            seen, drafted = stop["first_text"], stop.get("drafted", stop["first_text"])
            print(f"| {name} | {drafted:.1f}초 | {f'{seen:.1f}초' if seen is not None else '-'} | {f'{asked[0]:.1f}초' if asked else '-'} | {answer.text.replace(chr(10), ' / ')} |")


if __name__ == "__main__":
    main()
