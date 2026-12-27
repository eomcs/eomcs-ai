"""작업 하나의 값을 도구 왕복의 수로 어림한다(에이전트 1장, 교재 제공). 잰 것이 아니라 계산한 것이다. 아무것도 부르지 않는다.

uv run python -m agent01.estimate                  도구 왕복 0, 1, 3, 5, 10번
uv run python -m agent01.estimate --plan           평가 한 번과 과정 전체의 값
uv run python -m agent01.estimate --per-char 0.7   글자 하나를 몇 토큰으로 볼지 바꾼다

rag-v9가 실제로 만드는 요청(지시, 도구 설명, 찾은 문서, 도구 결과)의 글자 수를 재고 토큰으로 바꾼다.
"""
import argparse
import json
import tempfile
from datetime import date
from pathlib import Path

import config
import fakes
import shop
from targets import Request, make_target

PER_CHAR = 21_380 / 33_589          # LLM API 활용 8장의 규정집: 33,589글자가 21,380토큰이었다
ASK = "지난주에 산 패딩 환불하면 얼마 받아요? 다른 주문도 하나씩 봐 주세요."
ORDERS = ("20261203-1188", "20261125-0317", "20261110-0756")
STEPS = [("list_orders", {"since": None, "until": None, "keyword": None}),
         *[(name, {"order_id": o} | more) for o in ORDERS for name, more in (("get_order", {}), ("calc_refund", {"reason": "단순 변심"}), ("calc_refund", {"reason": "불량·오배송"}))]]
ROUNDS = (0, 1, 3, 5, 10)
CASES, REPEATS, SCENARIOS = 41, 3, 30          # 2판의 문항, 되풀이, 2장에서 만들 시나리오


def requests_of(target, rounds: int, folder: Path) -> list[dict]:
    """도구를 rounds번 왕복하는 작업의 요청 본문. 도구는 진짜로 실행하고 모델만 가짜다."""
    shop.reset_db(folder / "shop.db")
    api = fakes.FakeAPI(*[fakes.tool_streamed(name, value) for name, value in STEPS[:rounds]], fakes.streamed("가짜 답"))
    target.client = api.client()
    config.MAX_TOOL_ROUNDS, config.TURN_SECONDS = max(rounds, 1), 999      # 이 프로그램 안에서만 푼다. 실제 상한은 4다
    target.answer(Request(text=ASK, history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=folder / "shop.db"))
    return [json.loads(r.content) for r in api.requests]


def size(body: dict) -> tuple[int, int]:
    """(지시와 도구 설명, 메시지)의 글자 수."""
    letters = lambda value: len(json.dumps(value, ensure_ascii=False))
    return letters(body["system"]) + letters(body["tools"]), letters(body["messages"])


def price(bodies: list[dict], per_char: float, out: int, cache: bool) -> tuple[float, float]:
    """(입력 토큰의 합, 값의 합). 캐시를 쓰면 앞 호출이 보낸 것은 읽고, 새로 붙은 것은 쓴다. 지시와 도구 설명은 앞의 고객이 이미 써 두었다고 본다."""
    p, total, usd = config.PRICES[config.MODEL], 0.0, 0.0
    sent = size(bodies[0])[0] * per_char
    for body in bodies:
        now = sum(size(body)) * per_char
        usd += (sent * p["cache_read"] + (now - sent) * config.CACHE_WRITE if cache else now) * p["input"] / 1_000_000 + out * p["output"] / 1_000_000
        total, sent = total + now, now
    return total, usd


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-char", type=float, default=PER_CHAR)
    parser.add_argument("--out", type=int, default=150, help="호출 하나의 출력 토큰. 저장된 기록의 평균이 150쯤이다")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    won = lambda usd: usd * config.USD_TO_KRW
    target = make_target("rag-v9", fake=True)      # 색인도 그 자리에서 가짜 임베딩으로 만든다
    with tempfile.TemporaryDirectory() as folder:
        found = {n: requests_of(target, n, Path(folder)) for n in ROUNDS}
    print(f"⚠️ 어림이다. 글자 하나 = {args.per_char:.2f}토큰, 호출마다 출력 {args.out}토큰, 단가는 {config.PRICES_CHECKED_ON}에 확인한 {config.MODEL}, 1달러 = {config.USD_TO_KRW:,}원\n")
    costs = {n: (len(b), *price(b, args.per_char, args.out, True), price(b, args.per_char, args.out, False)[1]) for n, b in found.items()}
    if not args.plan:
        fixed, first = size(found[0][0])
        print(f"첫 호출: 지시와 도구 설명 {fixed * args.per_char:,.0f}토큰 + 찾은 문서와 질문 {first * args.per_char:,.0f}토큰\n")
        print("| 도구 왕복 | 모델 호출 | 입력 토큰의 합 | 캐시 없이 | 캐시 켜고 |\n|---|---|---|---|---|")
        for n, (calls, tokens, cached, plain) in costs.items():
            print(f"| {n}번 | {calls}번 | {tokens:,.0f} | {won(plain):.2f}원 | {won(cached):.2f}원 |")
        return
    one, three = won(costs[1][2]), won(costs[3][2])
    print("| 돌릴 것 | 셈 | 어림 |\n|---|---|---|")
    print(f"| 2판 한 번 | {CASES}문항 × {REPEATS}번 × 왕복 1번({one:.2f}원) | {CASES * REPEATS * one:,.0f}원 |")
    turns, simulator = 4, 0.2
    task = turns * (three + simulator)
    print(f"| 시나리오 한 번(2장부터) | {SCENARIOS}개 × {REPEATS}번 × {turns}턴 × (왕복 3번 {three:.2f}원 + 고객 역할의 모델 {simulator}원) | {SCENARIOS * REPEATS * task:,.0f}원 |")
    every = CASES * REPEATS * one + SCENARIOS * REPEATS * task
    print(f"| 버전 10개를 모두 | 위의 둘 × 10 | {every * 10:,.0f}원 |")
    big = config.PRICES[config.FALLBACK_MODEL]["input"] / config.PRICES[config.MODEL]["input"]
    print(f"| 같은 것을 {config.FALLBACK_MODEL}로 | 단가가 {big:.0f}배 | {every * 10 * big:,.0f}원쯤 |")


if __name__ == "__main__":
    main()
