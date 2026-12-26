"""9장 인수 테스트: 공통 모양과 Responses API의 형식(약속 파일 9-2, 9-3). 네트워크를 쓰지 않는다."""
import copy
import json
from pathlib import Path

import pytest

import config
import tools
from portable import ModelTurn, Note, Results, Said, Step, ToolCall, ToolResult, User
from responses_format import to_input, to_step, to_tool

EXAMPLE = json.loads((Path(config.HERE) / "data" / "responses-roundtrip-example.json").read_text(encoding="utf-8"))
MINE = "20261203-1188"


def step_of(data, **options) -> Step:
    return to_step(data, **{"provider": "openai", "model": "gpt-6-luna"} | options)


# ── 교재의 왕복 하나 ──────────────────────────────────────────────
def test_tools_keep_their_words():
    """도구의 설명은 프롬프트다. 제공사를 바꾸면서 고치면 무엇이 점수를 바꿨는지 모른다."""
    for tool in tools.TOOLS:
        assert to_tool(tool) == {"type": "function", "name": tool["name"], "description": tool["description"],
                                 "parameters": tool["input_schema"], "strict": True}


def test_first_response_is_a_tool_request():
    step = step_of(EXAMPLE["first_response"])
    assert step.status == "tool_use" and step.text == "" and not step.usable
    assert step.tool_calls == (ToolCall("call_7Hq2LmXk9Rv4", "get_order", '{"order_id":"20261203-1188"}'),), \
        "call_id와 인자의 글을 그대로 담아야 한다. 항목의 id(fc_…)가 아니다"
    assert "completed" in step.stop_reason


def test_second_request_is_what_the_textbook_shows():
    """질문, 앱 알림, 받은 두 항목, 도구 결과. 호출 ID가 이어져야 한다."""
    asked, wanted = EXAMPLE["first_request"]["input"], EXAMPLE["second_request"]["input"]
    items = [User(asked[1]["content"]), Note(asked[2]["content"]), ModelTurn(step_of(EXAMPLE["first_response"])),
             Results((ToolResult("call_7Hq2LmXk9Rv4", wanted[-1]["output"]),))]
    assert to_input(items, "openai") == wanted[1:]


def test_second_response_is_the_answer():
    step = step_of(EXAMPLE["second_response"])
    assert step.usable and step.status == "ok" and step.text.startswith("주문하신 겨울 패딩 점퍼") and step.tool_calls == ()


@pytest.mark.parametrize("which, tokens, usd", [
    ("first_response", (24861, 46, 24576, 0), 0.0031235), ("second_response", (24930, 58, 0, 24576), 0.00031016)])
def test_cached_tokens_are_not_counted_twice(which, tokens, usd):
    step = step_of(EXAMPLE[which])
    assert (step.input_tokens, step.output_tokens, step.cache_write_tokens, step.cache_read_tokens) == tokens
    assert step.cost_usd == pytest.approx(usd)


# ── 어떻게 끝났는가 ───────────────────────────────────────────────
@pytest.mark.parametrize("status, reason, wanted", [
    ("completed", None, "ok"), ("incomplete", "max_output_tokens", "truncated"), ("incomplete", "content_filter", "refused"),
    ("incomplete", "처음 보는 까닭", "unknown"), ("failed", None, "unknown"), ("cancelled", None, "unknown")])
def test_status(openai_api, status, reason, wanted):
    step = step_of(openai_api.body(openai_api.text("글"), status=status, reason=reason))
    assert step.status == wanted and status in step.stop_reason and (reason or "") in step.stop_reason
    assert step.text == "글"


def test_refusal_is_not_an_answer(openai_api):
    said = {"id": "m", "type": "message", "role": "assistant", "status": "completed",
            "content": [{"type": "refusal", "refusal": "도와드릴 수 없습니다"}]}
    assert step_of(openai_api.body(said)).status == "refused"


def test_cut_off_tool_request_is_truncated(openai_api):
    """인자가 반쯤 쓰였을 수 있다. 도구 요청이 아니라 잘린 답이다."""
    step = step_of(openai_api.body(openai_api.call("get_order", '{"order_id": "2026'), status="incomplete", reason="max_output_tokens"))
    assert step.status == "truncated"


# ── 모르는 것은 None ─────────────────────────────────────────────
def test_no_usage_is_unknown_not_zero(openai_api):
    for free in (False, True):
        step = step_of(openai_api.body(openai_api.text("글"), usage=None), free=free)
        assert (step.input_tokens, step.output_tokens, step.cache_write_tokens, step.cache_read_tokens, step.cost_usd) == (None,) * 5


def test_server_that_does_not_tell_the_cache(openai_api):
    step = step_of(openai_api.body(openai_api.text("글"), usage={"input_tokens": 1000, "output_tokens": 200}), model="내모델", free=True)
    assert (step.input_tokens, step.cache_read_tokens, step.cost_usd) == (1000, None, 0)


# ── 대화를 옮긴다 ─────────────────────────────────────────────────
def test_failed_result_says_so():
    """Responses에는 is_error 칸이 없다. 적지 않으면 모델은 실패를 결과로 읽는다."""
    [item] = to_input([Results((ToolResult("call_1", "확인되는 주문이 없다.", True),))], "openai")
    assert (item["type"], item["call_id"]) == ("function_call_output", "call_1")
    assert json.loads(item["output"]) == {"error": "확인되는 주문이 없다."}


def test_every_call_gets_its_result(openai_api):
    step = step_of(openai_api.body(openai_api.thought(), openai_api.text("확인할게요."), openai_api.call("get_order", {"order_id": MINE}, "a"),
                                   openai_api.call("get_order", {"order_id": MINE}, "b")))
    sent = to_input([User("둘 다요"), ModelTurn(step), Results((ToolResult("a", "{}"), ToolResult("b", "{}")))], "openai")
    assert [c.id for c in step.tool_calls] == ["a", "b"] and step.text == "확인할게요."
    assert [i.get("type", i.get("role")) for i in sent] == ["user", "reasoning", "message", "function_call", "function_call",
                                                           "function_call_output", "function_call_output"]
    assert [i["call_id"] for i in sent if "call_id" in i] == ["a", "b", "a", "b"]


def test_other_providers_thoughts_are_left_behind():
    """다른 회사의 모델이 한 생각은 읽지 못한다. 글과 호출만 옮긴다."""
    step = Step(provider="anthropic", model="claude-haiku-5-5", text="확인할게요.", status="tool_use",
                tool_calls=(ToolCall("toolu_1", "get_order", '{"order_id": "20261203-1188"}'),),
                native=({"type": "thinking", "thinking": "비밀", "signature": "서명"},
                        {"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": MINE}}))
    said, call = to_input([ModelTurn(step)], "openai")
    assert said == {"role": "assistant", "content": "확인할게요."}
    assert {k: call[k] for k in ("type", "call_id", "name", "arguments")} == {
        "type": "function_call", "call_id": "toolu_1", "name": "get_order", "arguments": '{"order_id": "20261203-1188"}'}


def test_empty_thought_is_dropped(openai_api):
    step = step_of(openai_api.body(openai_api.thought(None), openai_api.call("get_order", {"order_id": MINE})), provider="local")
    assert [i["type"] for i in to_input([ModelTurn(step)], "local")] == ["function_call"]


def test_conversion_does_not_touch_what_it_was_given():
    data = copy.deepcopy(EXAMPLE["first_response"])
    step = step_of(data)
    first = to_input([Said("네"), ModelTurn(step)], "openai")
    assert to_input([Said("네"), ModelTurn(step)], "openai") == first and data == EXAMPLE["first_response"]
