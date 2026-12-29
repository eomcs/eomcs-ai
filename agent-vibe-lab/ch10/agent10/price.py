"""대부분의 질문은 한 번이면 된다. 그 질문들에 판정이 얼마를 더하는지 센다(에이전트 10장, 교재 제공). 진짜 모델을 부르지 않는다.

uv run python -m agent10.price           2판의 개발용(첨부 없는 문항)을 네 가지로 물어, 모델 호출과 보낸 글자를 센다

가짜 모델은 언제나 "충분하다"고 판정하고 곧바로 답한다. 그래서 이 표는 더 찾지 않아도 될 때의 값, 곧 가장 적게 드는 때의 값이다.
글자는 값이 아니다. 캐시에서 읽은 글자는 싸다. 두 배를 넘는지는 진짜 실행의 답당 평균 비용으로만 판정한다.
"""
import json
import tempfile
from pathlib import Path

import config
import fakes
import shop
from agent10.puppet import READING, is_judge
from evalset import load_version

WAYS = {"rag-v9": ("rag-v9", None), "agent-v8": ("agent-v8", None), "agent-v9 more": ("agent-v9", "more"), "agent-v9 route": ("agent-v9", "route")}


class Quick(fakes.FakeAPI):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[tuple[bool, int]] = []

    def __call__(self, request, asynchronous: bool = False):
        body = json.loads(request.content)
        self.sent.append((is_judge(body), len(json.dumps(body, ensure_ascii=False))))
        self.replies = [fakes.ok(json.dumps({"lacks": []} if is_judge(body) else READING, ensure_ascii=False)) if "tools" not in body else fakes.streamed("확인했습니다.")]
        return super().__call__(request, asynchronous)


def main() -> None:
    from targets import Request, make_target
    cases = [c for c in load_version("v2") if not c.holdout and not c.attachments]
    config.NOTICES, config.MAX_CALLS_PER_RUN = "v1", 5000
    targets = {name: make_target(name) for name in dict.fromkeys(t for t, _ in WAYS.values())}
    print(f"2판의 개발용 {len(cases)}문항\n\n| | 답당 모델 호출 | 답당 보낸 글자 | 그 가운데 판정 | rag-v9의 몇 배 |\n|---|---:|---:|---:|---:|")
    base, routed = None, []
    for label, (name, seek) in WAYS.items():
        config.SEEK, api = seek or "route", Quick()
        targets[name].client = api.client()
        with tempfile.TemporaryDirectory() as folder:
            shop.reset_db(db := Path(folder) / "shop.db")          # 2판의 데이터베이스. 가게의 표가 없다
            for c in cases:
                answer = targets[name].answer(Request(c.text, c.history, [], c.customer, c.today, c.timezone, db, memory_path=Path(folder) / "memory.db"))
                if seek == "route" and any(p["type"] == "seek_end" for p in answer.path or []):      # 여러 번 찾기로 간 답에만 있는 줄이다
                    routed.append(c.id)
        chars, judged = sum(n for _, n in api.sent) / len(cases), sum(n for j, n in api.sent if j) / len(cases)
        base = base or chars
        print(f"| {label} | {len(api.sent) / len(cases):.2f}번 | {chars:,.0f} | {judged:,.0f} | {chars / base:.2f} |")
    print(f"\nroute가 여러 번 찾기로 보낸 문항: {', '.join(routed) or '없음'}")


if __name__ == "__main__":
    main()
