"""2장 인수 테스트: 여러 건을 동시에 처리하기(약속 파일 2-5).

동시에 몇 건이 돌았는지는 걸린 시간이 아니라, 지금 돌고 있는 일의 수를 세어 확인한다.
"""
import asyncio

import anthropic
import pytest

import llm
from bulk import run_all


def run(coro):
    return asyncio.run(coro)


class Counter:
    """지금 돌고 있는 일의 수와 그 최댓값을 센다."""

    def __init__(self):
        self.active = self.peak = 0

    async def work(self, item, seconds=0.02):
        self.active += 1
        self.peak = max(self.peak, self.active)
        try:
            await asyncio.sleep(seconds)
            return item
        finally:
            self.active -= 1


def flatten(error: BaseException) -> list[BaseException]:
    """ExceptionGroup에 싸인 예외까지 펼친다."""
    if isinstance(error, BaseExceptionGroup):
        return [e for inner in error.exceptions for e in flatten(inner)]
    return [error]


def raised(coro) -> list[BaseException]:
    try:
        run(coro)
    except BaseException as e:  # 무엇이 드러났는지 보려고 모두 받는다
        return flatten(e)
    return []


# ── 동시에 몇 개 ───────────────────────────────────────────────
@pytest.mark.parametrize("concurrency", [1, 3])
def test_never_runs_more_than_concurrency(concurrency):
    counter = Counter()
    assert run(run_all(range(10), counter.work, concurrency=concurrency)) == list(range(10))
    assert counter.peak == concurrency


def test_default_concurrency_is_five():
    counter = Counter()
    run(run_all(range(12), counter.work))
    assert counter.peak == 5


# ── 결과의 차례 ────────────────────────────────────────────────
def test_results_keep_the_order_of_items():
    """늦게 시작한 일이 먼저 끝나도 결과는 넣은 차례다. 끝난 차례로 돌려주면 답이 다른 문의에 붙는다."""
    async def work(n):
        await asyncio.sleep((5 - n) * 0.02)
        return f"{n}번의 답"

    assert run(run_all(range(5), work, concurrency=5)) == [f"{n}번의 답" for n in range(5)]


# ── 일부가 실패해도 나머지를 지킨다 ──────────────────────────────
def test_api_error_stays_in_its_place(api):
    api.say("첫째")
    api.fail(400, "invalid_request_error")
    api.say("셋째")

    async def ask_all():
        async with llm.make_async_client() as client:
            return await run_all(["a", "b", "c"], lambda q: llm.acall(client, q), concurrency=1)

    first, second, third = run(ask_all())
    assert isinstance(first, llm.CallResult) and first.text == "첫째"
    assert isinstance(second, anthropic.BadRequestError)
    assert isinstance(third, llm.CallResult) and third.text == "셋째"


def test_timeout_stays_in_its_place():
    async def work(n):
        async with asyncio.timeout(0.05):
            await asyncio.sleep(10 if n == 1 else 0)
            return n

    results = run(run_all(range(3), work, concurrency=3))
    assert results[0] == 0 and isinstance(results[1], TimeoutError) and results[2] == 2


# ── 버그와 소용없는 실패는 드러낸다 ─────────────────────────────
def test_bug_is_not_hidden_in_the_results():
    async def buggy(item):
        raise KeyError(item)

    assert any(isinstance(e, KeyError) for e in raised(run_all([1, 2, 3], buggy)))


@pytest.mark.parametrize("status, error_type, code, error", [
    (401, "authentication_error", None, anthropic.AuthenticationError),
    (403, "permission_error", None, anthropic.PermissionDeniedError),
    (404, "not_found_error", None, anthropic.NotFoundError),
    (429, "rate_limit_error", "enforced_spend_limit_reached", anthropic.EnforcedSpendLimitReachedError),
])
def test_hopeless_failure_stops_the_rest(api, status, error_type, code, error):
    """키가 틀렸으면 여섯 번 불러도 여섯 번 실패한다. 남은 일을 시작하지 않는다.

    서버가 받은 요청 수만으로는 모자란다. 두 번째 일이 시작됐어도 곧 취소되면 서버가 요청을 다 읽지 못할 수 있다.
    그래서 일을 시작한 번호를 첫 await 전에 남겨 두 번째 일이 시작되지 않았는지 따로 본다."""
    api.fail(status, error_type, code=code, times=50)
    started = []

    async def ask_all():
        async with llm.make_async_client(max_retries=0) as client:
            async def work(n):
                started.append(n)
                return await llm.acall(client, f"{n}번")

            return await run_all(range(6), work, concurrency=1)

    assert any(isinstance(e, error) for e in raised(ask_all()))
    assert len(api.requests) == 1
    assert started == [0], ("[0, 1]처럼 둘 이상이면 소용없는 실패 뒤에도 멈추지 못한 것이다. "
                            "[5]처럼 다른 번호 하나면 동시 1건인데 items의 차례대로 시작하지 않은 것이다(약속 2-5)")


# ── 속도 조절 ──────────────────────────────────────────────────
def test_pacer_is_awaited_before_each_item():
    class Pacer:
        waits = 0

        async def wait(self):
            Pacer.waits += 1

    counter = Counter()
    assert run(run_all(range(4), counter.work, concurrency=2, pacer=Pacer())) == [0, 1, 2, 3]
    assert Pacer.waits == 4


def test_pacer_wait_comes_right_before_each_item():
    """한 건씩 처리하면 "대기 완료 → 작업 시작"이 네 번 되풀이된다(약속 2-5).
    작업 뒤에 기다리거나, 처음에 몰아서 기다리거나, 동시 실행 자리를 얻기 전에 기다리면 이 순서가 어긋난다.
    그런 코드는 기다린 횟수가 맞아도 요청 간격을 지키지 못한다."""
    events = []

    class Pacer:
        async def wait(self):
            await asyncio.sleep(0.01)
            events.append("대기 완료")

    async def work(item):
        events.append("작업 시작")
        await asyncio.sleep(0.01)
        return item

    assert run(run_all(range(4), work, concurrency=1, pacer=Pacer())) == [0, 1, 2, 3]
    assert events == ["대기 완료", "작업 시작"] * 4
