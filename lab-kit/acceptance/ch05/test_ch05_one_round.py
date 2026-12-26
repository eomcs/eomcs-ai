"""5장 인수 테스트: v3의 왕복은 한 번뿐이다(약속 파일 5-3). 6장의 루프가 이 자리를 잇고, 이 파일은 은퇴한다."""
import json

import assistant
import config
import tools
from failures import UNUSABLE

MINE, OTHERS = "20261203-1188", "20261204-0911"


def test_auto_first_and_none_after_the_result(api, ask, asks_tool):
    """결과가 오류여도 길은 같다. 호출은 기본 모델 두 번, 대신 쓸 모델이 턴을 다시 하면 두 번 더다."""
    for order_id in (MINE, OTHERS):
        api.reset()
        asks_tool({"order_id": order_id})
        ask()
        first, second = api.requests
        assert first["tool_choice"] == {"type": "auto", "disable_parallel_tool_use": True}
        assert second["tool_choice"] == {"type": "none"}
        assert first["tools"] == second["tools"] == json.loads(json.dumps(tools.TOOLS))  # 결과를 보낼 때도 정의가 있어야 한다
    assert config.EVAL_CALLS_PER_ANSWER == 4


def test_second_request_for_a_tool_is_not_run(api, ask, asks_tool):
    """왕복은 한 번뿐이다. 오류를 받은 모델이 또 부르려 해도 여기서 끝난다."""
    asks_tool({"order_id": "1188"})
    asks_tool({"order_id": MINE})
    api.stream("셋째 답")
    _, reply, talk = ask()
    assert len(api.requests) == 2 and len(reply.tool_calls) == 1
    assert (reply.source, reply.text, reply.failure) == ("notice", assistant.NOTICES[UNUSABLE], "unusable: tool_use")
    assert talk.messages == []
