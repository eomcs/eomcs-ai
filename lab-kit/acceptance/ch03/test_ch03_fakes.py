"""3장 인수 테스트: 스트림 도중의 실패 나누기와 학습자의 가짜 스트림(약속 파일 3-4, 3-5)."""
import asyncio
import time

import anthropic
import pytest

import fakes
import llm
from failures import LIMIT, OURS, TEMPORARY, kind_of

TEXT = "단순 변심 반품은 14일 안에 됩니다."


def collect(fake, **options) -> tuple[list[str], llm.CallResult | None, Exception | None]:
    """(조각, 결과, 예외)"""
    pieces, result = [], None
    try:
        for item in llm.stream("질문", client=fake.client(**options)):
            if isinstance(item, str):
                pieces.append(item)
            else:
                result = item
    except anthropic.APIError as e:
        return pieces, None, e
    return pieces, result, None


# ── 실패 나누기 ────────────────────────────────────────────────
@pytest.mark.parametrize("error_type, kind", [
    ("overloaded_error", TEMPORARY), ("api_error", TEMPORARY), ("rate_limit_error", LIMIT),
    ("invalid_request_error", OURS), ("brand_new_error", OURS),
])
def test_error_event_is_sorted_by_its_type(api, error_type, kind):
    """상태 코드는 모두 200이다. 클래스로만 나누면 붐빈 것을 '우리 쪽 문제'로 읽는다."""
    api.stream("받은 글", error=error_type)
    with pytest.raises(anthropic.APIStatusError) as caught:
        list(llm.stream("질문"))
    assert caught.value.status_code == 200 and kind_of(caught.value) == kind


# ── 가짜 스트림 ────────────────────────────────────────────────
def test_streamed_goes_through_the_real_sdk(api):
    fake = fakes.FakeAPI(fakes.streamed(TEXT, size=4))
    pieces, result, _ = collect(fake)
    assert pieces == [TEXT[i:i + 4] for i in range(0, len(TEXT), 4)]
    assert (result.text, result.status) == (TEXT, "ok") and result.output_tokens > 0
    assert [block.type for block in result.message.content] == ["thinking", "text"]
    assert result.message.content[0].thinking == "" and result.message.content[0].signature
    assert len(fake.requests) == 1 and api.requests == []  # 네트워크로 나가지 않았다


def test_streamed_options():
    _, result, _ = collect(fakes.FakeAPI(fakes.streamed(TEXT, "max_tokens", thinking=False)))
    assert result.status == "truncated"
    assert [block.type for block in result.message.content] == ["text"]


@pytest.mark.parametrize("failure, error, kind", [
    ("overloaded_error", anthropic.APIStatusError, TEMPORARY),
    (fakes.DISCONNECTED, anthropic.APIConnectionError, TEMPORARY),
    (fakes.TIMEOUT, anthropic.APITimeoutError, TEMPORARY),
    (None, anthropic.APIConnectionError, TEMPORARY),
], ids=["오류 이벤트", "끊김", "시간 초과", "message_stop 없음"])
@pytest.mark.parametrize("fail_at", [0, 2, 1000])
def test_streamed_breaks_where_told(failure, error, kind, fail_at):
    fake = fakes.FakeAPI(fakes.streamed(TEXT, size=3, fail_at=fail_at, failure=failure), fakes.streamed(TEXT))
    pieces, _, caught = collect(fake)
    assert "".join(pieces) == TEXT[:3 * fail_at]
    assert isinstance(caught, error) and kind_of(caught) == kind
    assert len(fake.requests) == 1  # 열린 뒤의 실패는 다시 보내지 않는다


def test_json_replies_still_work_beside_streams():
    fake = fakes.FakeAPI(fakes.OVERLOADED, fakes.streamed("흐르는 답"), fakes.ok("한 번에 온 답"))
    _, result, _ = collect(fake)
    assert (result.text, result.retries) == ("흐르는 답", 1)
    assert llm.call("질문", client=fake.client()).text == "한 번에 온 답"


def test_gap_spaces_out_the_pieces():
    fake = fakes.FakeAPI(fakes.streamed("가나다라마", size=1), gap=0.05)
    start = time.perf_counter()
    items = llm.stream("질문", client=fake.client())
    next(items)
    first = time.perf_counter() - start
    list(items)
    assert time.perf_counter() - start - first >= 0.2  # 남은 조각 넷 사이에 쉬었다


def test_async_client_streams_too():
    async def one(client) -> llm.CallResult:
        async for item in llm.astream(client, "질문"):
            last = item
        return last

    async def go():
        fake = fakes.FakeAPI(fakes.streamed("가나다라마", size=1), gap=0.05)
        async with fake.async_client() as client:
            return await asyncio.gather(one(client), one(client))

    start = time.perf_counter()
    results = asyncio.run(go())
    assert [r.text for r in results] == ["가나다라마"] * 2
    assert time.perf_counter() - start < sum(r.elapsed for r in results) * 0.8
