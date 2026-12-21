"""2장 인수 테스트: 실패를 네 종류로 나누기(약속 파일 2-3).

예외는 진짜 SDK가 가짜 서버의 응답을 보고 만든 것을 쓴다. 학습자가 만든 fakes.py에는 기대지 않는다.
"""
import anthropic
import pytest

import failures
import llm
from failures import LIMIT, OURS, TEMPORARY, UNUSABLE, kind_of

SPEND_LIMIT = "enforced_spend_limit_reached"


def raised(api_setup) -> Exception:
    """가짜 서버를 api_setup으로 준비하고, 재시도를 끈 클라이언트로 한 번 불러 난 예외를 돌려준다."""
    api_setup()
    with pytest.raises(anthropic.APIError) as caught:
        llm.call("질문", client=llm.make_client(max_retries=0, timeout=0.5))
    return caught.value


def test_names():
    assert (OURS, TEMPORARY, LIMIT, UNUSABLE) == ("ours", "temporary", "limit", "unusable")
    assert failures.kind_of is kind_of


@pytest.mark.parametrize("status, error_type, code, kind", [
    (400, "invalid_request_error", None, OURS),
    (401, "authentication_error", None, OURS),
    (403, "permission_error", None, OURS),
    (404, "not_found_error", None, OURS),
    (429, "rate_limit_error", SPEND_LIMIT, OURS),     # 429지만 기다려도 풀리지 않는다
    (429, "rate_limit_error", None, LIMIT),
    (500, "api_error", None, TEMPORARY),
    (529, "overloaded_error", None, TEMPORARY),
    (418, "teapot_error", None, OURS),                # 모르는 오류는 사람이 봐야 한다
])
def test_kind_of_status_errors(api, status, error_type, code, kind):
    error = raised(lambda: api.fail(status, error_type, code=code))
    assert kind_of(error) == kind


def test_spend_limit_is_told_apart_from_rate_limit(api):
    """같은 429다. 클래스로 가르고, 자식인 월 지출 상한을 먼저 확인해야 한다."""
    spend = raised(lambda: api.fail(429, "rate_limit_error", code=SPEND_LIMIT, wait_ms=None))
    assert isinstance(spend, anthropic.RateLimitError)
    assert kind_of(spend) == OURS


def test_connection_failure_is_temporary(api):
    assert kind_of(raised(lambda: api.drop())) == TEMPORARY


def test_sdk_timeout_is_temporary(api):
    error = raised(lambda: api.hang(3))
    assert isinstance(error, anthropic.APITimeoutError)
    assert kind_of(error) == TEMPORARY


def test_our_deadline_is_temporary():
    """asyncio.timeout()이 내는 파이썬의 TimeoutError. SDK의 APITimeoutError와 다른 예외다."""
    assert kind_of(TimeoutError()) == TEMPORARY


@pytest.mark.parametrize("status, error_type, message, kind", [
    (400, "invalid_request_error", "rate limit exceeded, overloaded, try again later", OURS),
    (529, "overloaded_error", "invalid api key", TEMPORARY),
    (429, "rate_limit_error", "spend limit reached", LIMIT),
])
def test_message_text_does_not_decide(api, status, error_type, message, kind):
    """메시지의 글자가 아니라 예외의 클래스로 나눈다. 제공사는 문구를 언제든 고친다."""
    assert kind_of(raised(lambda: api.fail(status, error_type, message))) == kind


@pytest.mark.parametrize("bug", [KeyError("오타"), TypeError("인자"), llm.CallLimitError("한도"),
                                 ValueError("단가가 없다")])
def test_bug_is_raised_again(bug):
    """버그를 "서버가 붐벼서"로 포장하면 영영 찾지 못한다."""
    with pytest.raises(type(bug)):
        kind_of(bug)
