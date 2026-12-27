"""질문 다듬기(약속 18-3)."""
import json
import subprocess
import sys

import pytest

import config
from rag.rewrite import INSTRUCTIONS, FileRewriter, LlmRewriter, make_rewriter, rewrite, said as sent

TURNS = [("울 니트 세탁기에 돌려도 돼요?", "30℃ 이하의 물에 손세탁해 주세요.")]


def test_what_is_sent_carries_the_conversation(talk):
    text = sent("그럼 건조기는요?", talk(*TURNS))
    assert text == "고객: 울 니트 세탁기에 돌려도 돼요?\n도우미: 30℃ 이하의 물에 손세탁해 주세요.\n마지막 질문: 그럼 건조기는요?"
    assert sent("그럼 건조기는요?") == "마지막 질문: 그럼 건조기는요?"


def test_talk_and_hyde(said, talk):
    fake = said(talk={"question": " 울 니트는 건조기에 돌려도 돼요? ", "search": False}, hyde={"passage": "울 니트는 40℃에서 말린다."})
    got = rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=fake)
    assert (got.kind, got.outputs, got.error, got.search) == ("talk", ["울 니트는 건조기에 돌려도 돼요?"], None, False)
    assert (got.input_tokens, got.output_tokens, got.cost_usd) == (100, 20, 0.001) and got.seconds >= 0
    assert "세탁기" in fake.asked[0][1] and "그럼 건조기는요?" in fake.asked[0][1]
    assert rewrite("hyde", "건조기에 돌려도 돼요?", rewriter=fake).outputs == ["울 니트는 40℃에서 말린다."]      # 가상 답의 숫자는 막지 않는다
    assert {"kind", "outputs", "error", "seconds", "input_tokens", "output_tokens", "cost_usd", "search"} == set(got.record())


def test_a_number_nobody_said_is_thrown_away(said, talk):
    made_up = said(talk={"question": "울 니트는 60℃ 건조기에 돌려도 돼요?", "search": True})
    got = rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=made_up)
    assert got.outputs == [] and got.error and got.cost_usd == 0.001                       # 쓰지 않아도 값은 냈다
    kept = said(talk={"question": "울 니트를 30℃ 물로 손세탁한 뒤 건조기에 돌려도 돼요?", "search": True})
    assert rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=kept).outputs            # 도우미가 말한 숫자는 앞의 대화에 있다


@pytest.mark.parametrize("bad", ["", "글이 끊겼", "{}", '{"question": "", "search": true}', '{"question": "가", "search": true, "더": 1}'])
def test_broken_reply_is_a_failure_not_a_crash(said, bad):
    got = rewrite("talk", "그건요?", rewriter=said(talk=bad))
    assert got.outputs == [] and got.error


def test_file_rewriter_knows_only_what_was_prepared():
    row = {"kind": "hyde", "input": "마지막 질문: 배송비가 얼마예요?", "output": {"passage": "배송비는 3,000원이다."}}
    (config.REWRITE_DIR / "hyde.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    prepared = make_rewriter()
    assert isinstance(prepared, FileRewriter)
    got = rewrite("hyde", "배송비가 얼마예요?", rewriter=prepared)
    assert got.outputs == ["배송비는 3,000원이다."] and got.cost_usd is None and got.input_tokens is None        # 만들 때 든 값은 모른다. 0원이 아니다
    missing = rewrite("hyde", "처음 듣는 질문", rewriter=prepared)
    assert missing.outputs == [] and missing.error


def test_model_is_asked_once_and_not_waited_for(api, talk, monkeypatch, log):
    monkeypatch.setattr(config, "REWRITER", "llm")
    api.say('{"question": "울 니트는 건조기에 돌려도 돼요?", "search": true}')
    got = rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=make_rewriter())
    assert got.outputs == ["울 니트는 건조기에 돌려도 돼요?"] and got.input_tokens and got.cost_usd > 0
    body = api.requests[0]
    assert INSTRUCTIONS["talk"] in json.dumps(body["system"], ensure_ascii=False).replace('\\"', '"').replace("\\n", "\n")
    assert body["output_config"]["format"]["type"] == "json_schema" and "세탁기" in json.dumps(body["messages"], ensure_ascii=False)
    api.reset()
    api.fail(529, "overloaded_error", times=5)
    got = rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=LlmRewriter())
    assert got.outputs == [] and got.error and len(api.requests) == 1                      # 다시 부르지 않는다. 고객이 기다린다
    monkeypatch.setattr(config, "REWRITE_TIMEOUT_SECONDS", 0.2)
    api.reset()
    api.hang(1.5)
    got = rewrite("talk", "그럼 건조기는요?", talk(*TURNS), rewriter=LlmRewriter())
    assert got.outputs == [] and got.error and got.seconds < 1.2


def test_unknown_place_is_refused(monkeypatch):
    monkeypatch.setattr(config, "REWRITER", "somewhere")
    with pytest.raises(ValueError):
        make_rewriter()


def test_command():
    assert subprocess.run([sys.executable, "-m", "rag.rewrite", "--help"], capture_output=True, cwd=config.HERE).returncode == 0
