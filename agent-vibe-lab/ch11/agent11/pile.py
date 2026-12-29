"""문의를 한 대화로 다 할 때와 문의마다 따로 할 때의 입력(에이전트 11장, 교재 제공). 셈만 한다. API를 부르지 않는다.

uv run python -m agent11.pile
"""
import config
import llm

FIXED, ONE, CALLS = 1_200, 500, 2      # 호출마다 붙는 것(지시와 양식), 문의 하나가 더하는 것(글, 주문, 초안), 문의마다의 호출. 앞의 둘은 어림한 토큰이다
won = lambda tokens: llm.cost_usd("claude-haiku-5-5", tokens, 0) * config.USD_TO_KRW


def pile(n: int) -> tuple[int, int, float]:
    """한 대화: 앞의 문의가 모두 쌓인 채 다음 문의를 한다."""
    sizes = [FIXED + ONE * (done + 1) for done in range(n) for _ in range(CALLS)]
    return max(sizes), sum(sizes), sum(map(won, sizes))


if __name__ == "__main__":
    print("| 문의 | 한 대화: 가장 큰 입력 | 한 대화: 입력 합 | 한 대화: 값 | 따로: 입력 합 | 따로: 값 | 따로 + 배치 |\n|---|---|---|---|---|---|---|")
    for n in (12, 50, 300):
        top, total, krw = pile(n)
        each = n * CALLS * won(FIXED + ONE)
        print(f"| {n} | {top:,} | {total:,} | {krw:,.1f}원 | {n * CALLS * (FIXED + ONE):,} | {each:.1f}원 | {each * config.BATCH_RATE:.1f}원 |")
