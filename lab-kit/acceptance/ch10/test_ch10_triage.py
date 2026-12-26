"""10장 인수 테스트: 호출 기록 한 줄을 여섯 단계로 읽는다(약속 파일 10-2). 읽기만 한다."""
import json

QUESTION = {"role": "user", "content": "20261203-1188 언제 와요?"}
TOOLS = [{"name": "get_order", "input_schema": {"type": "object"}}]


def use(id: str = "toolu_A") -> dict:
    return {"type": "tool_use", "id": id, "name": "get_order", "input": {"order_id": "20261203-1188"}}


def result(id: str = "toolu_A", **more) -> dict:
    return {"type": "tool_result", "tool_use_id": id, "content": '{"status": "배송 준비 중"}'} | more


def trip(*asked: dict, back: list[dict]) -> list[dict]:
    return [QUESTION, {"role": "assistant", "content": list(asked)}, {"role": "user", "content": back}]


def read(record: dict) -> list[str]:
    """여섯 단계마다 줄을 이어 붙인 글."""
    from triage import triage
    steps = triage(record)
    assert [name[0] for name, _ in steps] == list("①②③④⑤⑥")
    assert all(lines and all(isinstance(line, str) for line in lines) for _, lines in steps)  # 볼 것이 없어도 없다고 적는다
    return ["\n".join(lines) for _, lines in steps]


def test_six_steps_for_a_good_answer(record):
    stop, request, _, _, version, inquiry = read(record(
        params={"tools": TOOLS, "output_config": {"effort": "low"}}, input_tokens=24_181, cache_write_tokens=131, cache_read_tokens=24_050))
    assert "end_turn" in stop and "아직 출고 전입니다." in stop
    assert "get_order" in request and "effort" in request and "언제 와요?" in request
    assert "24,050" in request or "24050" in request  # 캐시가 이어졌는지는 여기에서 본다
    assert "claude-haiku-5-5" in version and "req_ACCEPT01" in inquiry


def test_cut_answer_shows_the_limit_and_the_thinking(record):
    stop, *_ = read(record(status="truncated", stop_reason="max_tokens", usable=False, text="", max_tokens=321, output_tokens=321,
                           thinking_tokens=287))
    assert "max_tokens" in stop and "321" in stop and "287" in stop


def test_tool_call_and_result_are_read_together(record):
    messages = trip(use(), back=[result(is_error=True, content="확인되는 주문이 없다")])
    _, _, tools, pairs, *_ = read(record(params={"tools": TOOLS}, messages=messages))
    assert "get_order" in tools and "20261203-1188" in tools and "확인되는 주문이 없다" in tools and "실패" in tools
    assert "toolu_A" not in pairs


def test_good_pairs_have_no_problem():
    from triage import pair_problems
    assert pair_problems(trip(use(), back=[result()]), TOOLS) == []
    assert pair_problems(trip(use("toolu_A"), use("toolu_B"), back=[result("toolu_B"), result("toolu_A")]), TOOLS) == []
    assert pair_problems(trip(use(), back=[result(), {"type": "text", "text": "고마워요"}]), TOOLS) == []  # 결과 뒤의 글은 괜찮다
    assert pair_problems([QUESTION], []) == []


def test_every_broken_pair_is_named():
    from triage import pair_problems
    said = {"role": "assistant", "content": "확인해 볼게요."}
    orphan = pair_problems([QUESTION, said, {"role": "user", "content": [result("toolu_X")]}], TOOLS)
    assert len(orphan) == 1 and "toolu_X" in orphan[0] and "2" in orphan[0]
    lost = pair_problems(trip(use("toolu_A"), use("toolu_B"), back=[result("toolu_A")]), TOOLS)
    assert len(lost) == 1 and "toolu_B" in lost[0] and "toolu_A" not in lost[0]
    note = {"role": "system", "content": "[앱 알림]"}
    assert "toolu_A" in "".join(pair_problems([QUESTION, {"role": "assistant", "content": [use()]}, note], TOOLS))
    assert len(pair_problems(trip(use(), back=[{"type": "text", "text": "(기준일)"}, result()]), TOOLS)) == 1
    assert len(pair_problems(trip(use(), back=[result()]), [])) == 1  # 도구 블록이 있는데 tools가 없다


def test_failed_call_does_not_look_like_an_answer(record):
    empty = dict.fromkeys(("usable", "status", "stop_reason", "text", "input_tokens", "output_tokens", "thinking_tokens",
                           "cache_write_tokens", "cache_read_tokens", "cost_usd", "usage"))
    stop, *_, inquiry = read(record(**empty, ok=False, error_type="BadRequestError", status_code=400, error="messages.2: 어긋남"))
    assert "BadRequestError" in stop and "400" in stop and "messages.2: 어긋남" in stop and "end_turn" not in stop
    stop, *_, inquiry = read(record(**empty, ok=False, error_type="APIConnectionError", status_code=None, request_id=None, error=None))
    assert "APIConnectionError" in stop and "None" not in stop + inquiry  # 모르는 것은 모른다고 적는다


def test_record_without_text_is_not_guessed(record):
    stop, request, tools, pairs, *_ = read(record(messages=None, system=None, text=None))
    assert "end_turn" in stop and "원문" in stop
    assert all("원문" in step for step in (request, tools, pairs))  # "도구 왕복이 없다", "어긋난 곳이 없다"고 하지 않는다


def test_other_provider_record_does_not_break(record):
    steps = read(record(provider="openai", model="gpt-6-luna", params={"input": []},
                        messages=[{"type": "function_call", "call_id": "call_1", "name": "get_order", "arguments": "{}"}]))
    assert "gpt-6-luna" in steps[4]


def test_reads_what_our_own_call_wrote(api, log):
    """지어낸 기록이 아니라 llm.py가 남긴 줄도 읽는다."""
    from llm import call
    api.say("출고 전입니다.")
    call([{"role": "user", "content": "언제 와요?"}], system="상담 도우미다.", purpose="ch10", output_config={"effort": "low"})
    stop, request, *_ = read(log()[-1])
    assert "출고 전입니다." in stop and "상담 도우미다." in request and "언제 와요?" in request


def test_command_picks_a_line_and_changes_nothing(record, run_python, tmp_path, api):
    path = tmp_path / "some.jsonl"
    path.write_text("".join(json.dumps(record(request_id=f"req_{n}", text=f"답 {n}"), ensure_ascii=False) + "\n" for n in (1, 2, 3)),
                    encoding="utf-8")
    before = path.read_bytes()
    last, one = run_python(file="triage.py", args=[str(path)]), run_python(file="triage.py", args=[str(path), "--id", "req_1"])
    assert last.returncode == 0 and "답 3" in last.stdout and "답 1" not in last.stdout
    assert one.returncode == 0 and "답 1" in one.stdout and "답 3" not in one.stdout
    assert run_python(file="triage.py", args=[str(path), "--id", "req_9"]).returncode != 0
    assert path.read_bytes() == before and api.requests == []
