"""약속 29 머리말: 짧고 기억이 없는 대화는 agent-v6와 같다. 긴 대화도 고객이 본 것과 저장된 것은 같다."""
import json

import pytest
from agent08_help import KNIT, KNIT_BACK, OTHER, PADDING, RETURN, Talk, has_won, notes, plain, results

LOOK = ("list_orders", {"since": None, "until": None, "keyword": "니트"})
COUNT = ("calc_refund", {"order_id": KNIT, "reason": "단순 변심"})
TALKS = {
    "한 턴에 끝": [("니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전에 가져가 주세요", [KNIT_BACK | {"day": "목요일", "slot": "오전"}], True)],
    "이유를 묻고 잇기": [("니트 가디건 반품이요", [KNIT_BACK | {"reason": None}], True), ("마음이 바뀌었어요. 목요일 오전이요", [KNIT_BACK | {"day": "목요일", "slot": "오전"}], True), ("고마워요", [OTHER, "네"], True)],
    "화면에서 아니요": [("겨울 패딩 취소해 주세요", [RETURN | {"product": "겨울 패딩"}], False)],
    "조회": [("니트 가디건 얼마 돌려받죠?", [OTHER, LOOK, COUNT, "49,000원입니다."], True), ("언제 샀죠?", [OTHER, "11월 28일입니다."], True)],
}
LONG = [("니트 가디건 얼마 돌려받죠?", [OTHER, LOOK, COUNT, "49,000원을 돌려받으십니다."], True), *[(f"상담은 몇 시까지 해요? {n}", [OTHER, "평일 오후 6시까지입니다."], True) for n in range(1, 5)],
        ("아까 얼마랬죠?", [OTHER, "49,000원입니다."], True), ("그럼 니트 가디건 단순 변심으로 반품해 주세요. 목요일 오전에요", [KNIT_BACK | {"day": "목요일", "slot": "오전"}], True)]


def play(talk, turns):
    answers, sent = [], []
    for text, steps, yes in turns:
        answers.append(talk.ask(text, *steps, approve=yes))
        sent.append(talk.bodies(answering=False))
    return answers, sent


def seen(talk, answers, **more):
    return plain(more | {"답": [[a.text, a.status, a.stop, a.tool_calls, a.rounds, a.path] for a in answers], "접수": talk.rows("refunds"), "수거": talk.rows("pickups"), "대화": talk.conversation.messages})


@pytest.mark.parametrize("name", TALKS)
def test_a_short_talk_without_memory_is_the_same(made, tmp_path, name, monkeypatch):
    import config
    found = {}
    for version in ("agent-v6", "agent-v7"):
        monkeypatch.setattr(config, "MEMORY_PATH", tmp_path / version / "memory.db")
        talk = Talk(made(version), tmp_path / version, version)
        answers, sent = play(talk, TALKS[name])
        for row in (row for a in answers for row in a.path if row["type"] == "task"):
            row["tools"].pop("remember_preference", None)
        found[version] = seen(talk, answers, 요청=[[{k: v for k, v in b.items() if k not in ("system", "tools")} for b in turn] for turn in sent])
        found[version, "틀"] = [(b["system"][0]["text"], b["tools"]) for turn in sent for b in turn if "tools" in b]
    for key, value in found["agent-v6"].items():
        assert found["agent-v7"][key] == value, key
    for (old, tools), (new, more) in zip(found["agent-v6", "틀"], found["agent-v7", "틀"]):
        names = [t["name"] for t in more]
        assert new.startswith(old) and names.count("remember_preference") == 1 and [n for n in names if n != "remember_preference"] == [t["name"] for t in tools]


def test_a_long_talk_sends_less_and_keeps_all(made, tmp_path):
    old, new = Talk(made("agent-v6"), tmp_path / "a", "agent-v6"), Talk(made("agent-v7"), tmp_path / "b")
    (one, sent_old), (two, sent_new) = play(old, LONG), play(new, LONG)
    assert [a.text for a in one] == [a.text for a in two] and len(new.rows("refunds")) == 1
    before, after = sent_old[5][-1], sent_new[5][-1]
    assert len(json.dumps(after["messages"], ensure_ascii=False)) < len(json.dumps(before["messages"], ensure_ascii=False))
    whole = json.dumps(new.conversation.messages, ensure_ascii=False)
    assert whole.count('"search_result"') == json.dumps(old.conversation.messages, ensure_ascii=False).count('"search_result"')
    kept = [json.loads(got) for name, got in results(new.conversation.messages) if name == "calc_refund"]
    assert kept and all(k["refundable"] is True and k["amount"] == 49000 for k in kept)               # 줄인 턴의 결과도 기록에는 원문 그대로다


def test_what_was_taken_out_is_told_as_state(made, tmp_path):
    talk = Talk(made("agent-v7"), tmp_path)
    _, sent = play(talk, LONG[:6])
    assert not has_won(notes(sent[4][-1]), 49000) and has_won(notes(sent[5][-1]), 49000) and KNIT in notes(sent[5][-1])
    results = [b["content"] for m in sent[5][-1]["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"]
    assert results and not any("49000" in c for c in results)


def test_a_citation_after_the_cut_still_points_at_its_source(made, tmp_path, api):
    """줄여 보내도 몇 번째 블록인지는 그대로여야 인용을 확인할 수 있다. 요청을 읽고 답하는 가짜는 여기에서 만든다(fakes.py의 속을 쓰지 않는다)."""
    import anthropic
    import httpx2
    import llm
    talk = Talk(made("agent-v7"), tmp_path)
    play(talk, LONG[:5])
    seen = {}

    def quote(request):
        body = json.loads(request.content)
        if "tools" not in body:
            return httpx2.Response(200, json=api._message([{"type": "text", "text": json.dumps(OTHER, ensure_ascii=False)}])["body"])
        found = [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "search_result"]
        seen["last"], end = found[-1], len(found[-1]["content"])
        text = found[-1]["content"][-1]["text"]
        cite = {"type": "search_result_location", "cited_text": text, "source": found[-1]["source"], "title": found[-1]["title"],
                "search_result_index": len(found) - 1, "start_block_index": end - 1, "end_block_index": end}
        events = api._events(api._message([{"type": "text", "text": text, "citations": [cite]}])["body"])
        return httpx2.Response(200, headers={"content-type": "text/event-stream"}, content="".join(f"event: {e['type']}\ndata: {json.dumps(e, ensure_ascii=False)}\n\n" for e in events).encode())
    from targets import Request
    talk.target.client = llm.make_client(api_key="fake-key", http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(quote)))
    answer = talk.target.answer(Request("반품 배송비는 얼마예요?", [], [], "C-1001", talk.today, "Asia/Seoul", talk.path, conversation=talk.conversation, approve=lambda p: False))
    [cite] = answer.retrieval["citations"]
    assert cite["in_context"] and cite["why"] is None and cite["source"] == seen["last"]["source"]


def test_the_settings_say_what_is_new(made):
    old, new = made("agent-v6").settings(), made("agent-v7").settings()
    assert new["view"] == {"keep": 3, "step": 3} and new["memory"]["days"]["끝나지 않은 일"] == 30 and "view" not in old and "memory" not in old
    assert new["risks"] == old["risks"] | {"remember_preference": "되돌릴 수 있는 쓰기"} and new["tools_hash"] != old["tools_hash"] and new["system_hash"] != old["system_hash"]
    same = lambda s: {k: v for k, v in s.items() if k not in ("version", "flow", "view", "memory", "risks", "tools_hash", "system_hash")}
    assert same(new) == same(old)
