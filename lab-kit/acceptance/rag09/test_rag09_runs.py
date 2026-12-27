"""평가 대상 rag-v9(약속 19-1, 19-6): 두 방식의 요청과 기록, 그리고 v6이 그대로인가."""
import json
from datetime import date

import pytest

import assistant
import config
import tools
from rag import index
from targets import Request, make_target

ASK = "환불은 언제 들어와요?"
SEARCH = {"type": "tool_use", "id": "toolu_1", "name": "search_docs", "input": {"query": "환불이 들어오는 시기", "kind": None, "product": None}}


@pytest.fixture
def built(shelf, embedder, monkeypatch):
    index.save(index.build("rag-v6", index.docs_for("rag-v6"), embedder()))
    monkeypatch.setattr(index, "embedder_for", lambda name: embedder())
    return shelf


@pytest.fixture
def ask(tmp_path):
    import shop
    shop.reset_db(tmp_path / "shop.db")
    return lambda target, text=ASK, customer="C-1001", history=(): target.answer(Request(text=text, history=list(history), attachments=[], customer=customer, today=date(2026, 12, 9),
                                                                          timezone="Asia/Seoul", db_path=tmp_path / "shop.db"))


def results(body: dict) -> list[dict]:
    """요청에 든 search_result를 차례대로."""
    found = []
    for m in body["messages"]:
        for b in m["content"] if isinstance(m["content"], list) else []:
            found += [b] if b["type"] == "search_result" else [c for c in b["content"] if c["type"] == "search_result"] if b["type"] == "tool_result" and isinstance(b["content"], list) else []
    return found


def cited(b: dict, number: int, text: str) -> dict:
    line = b["content"][0]["text"]
    return {"type": "text", "text": text, "citations": [{"type": "search_result_location", "source": b["source"], "title": b["title"], "cited_text": line, "search_result_index": number,
                                                         "start_block_index": 0, "end_block_index": 1}]}


def test_always_puts_blocks_before_the_question(api, built, ask, monkeypatch):
    target = make_target("rag-v9")
    ask(target)                                                                         # 무엇을 넣는지 먼저 본다
    given = results(api.requests[0])
    api.say(content=[cited(given[0], 0, "3일 안에 들어옵니다."), {"type": "text", "text": " 더 궁금하신가요?"}])
    got = ask(target)
    body = api.requests[1]
    last = [m for m in body["messages"] if m["role"] == "user"][-1]["content"]
    assert [b["type"] for b in last] == ["search_result"] * len(given) + ["text"] and last[-1]["text"] == ASK
    assert all(b["citations"] == {"enabled": True} for b in given)
    assert "search_docs" not in [t["name"] for t in body["tools"]]
    system = json.dumps(body["system"], ensure_ascii=False)
    assert "3일 안에" not in system and "search_result" in system                          # 자료는 지시의 자리에 들어가지 않는다
    assert not {b["source"].split("@")[0] for b in given} & {"M2", "S1", "R3", "X1"}
    r = got.retrieval
    assert got.status == "ok" and [b["cites"] for b in got.blocks] == [[1], []] and r["citations"][0]["in_context"] and r["citations"][0]["why"] is None
    assert r["cached"] is True and [f"{p['doc']}@{p['ver']} {p['where']}" for p in r["context"]] == [b["source"] for b in given]
    s = target.settings()
    assert (s["version"], s["retrieval"]["index"], s["retrieval"]["find"], s["retrieval"]["rule_slot"]) == ("rag-v9", "rag-v6", "always", True)


def test_tool_lets_the_model_ask(api, built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    target = make_target("rag-v9")
    api.say(content=[SEARCH], stop_reason="tool_use")
    api.say("찾은 대로 답합니다.")
    got = ask(target)
    first, second = api.requests
    assert results(first) == [] and [t["name"] for t in first["tools"]] == [t["name"] for t in tools.TOOLS] + ["search_docs"]
    given = results(second)
    assert given and not {b["source"].split("@")[0] for b in given} & {"M2", "S1", "R3", "X1"}
    r = got.retrieval
    assert got.status == "ok" and r["skipped"] is False and r["searches"][0]["query"] == SEARCH["input"]["query"] and len(r["context"]) == len(given)
    assert [c["name"] for c in got.tool_calls] == ["search_docs"] and target.settings()["retrieval"]["find"] == "tool"


def test_not_searching_is_written_down(api, built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    api.say("안녕하세요!")
    got = ask(make_target("rag-v9"), "안녕하세요")
    assert got.status == "ok" and got.retrieval["skipped"] is True and got.retrieval["context"] == [] and got.retrieval["searches"] == []


def test_search_obeys_the_loop_limit(api, built, ask, monkeypatch):
    """앞 과정의 상한은 새 도구에도 걸린다."""
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    for n in range(12):
        api.say(content=[SEARCH | {"id": f"toolu_{n}", "input": SEARCH["input"] | {"query": f"환불 {n}번째"}}], stop_reason="tool_use")
    got = ask(make_target("rag-v9"))
    assert got.limit and len(api.requests) == config.MAX_TOOL_ROUNDS + 1
    assert api.requests[-1]["tool_choice"] == {"type": "none"}


def test_failed_search_is_not_an_answer(api, built, ask, embedder, monkeypatch):
    monkeypatch.setattr(index, "embedder_for", lambda name: embedder(fail_at=1))
    got = ask(make_target("rag-v9"))
    assert got.status == "error" and api.requests == [] and got.retrieval["error"]


def test_unknown_way_is_refused(built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_FIND", "sometimes")
    with pytest.raises((ValueError, SystemExit)):
        ask(make_target("rag-v9"))


def test_seller_before_customer_through_the_chat_door(api, built, tmp_path, monkeypatch):
    """한 프로그램 안에서 판매자가 먼저 묻고 고객이 같은 말로 묻는다."""
    from rag.desk import Desk
    from rag.policy import POLICIES
    target = make_target("rag-v9")
    from tools import Session
    seen = []
    for role in ("판매자", "고객"):
        run = Desk(target.search, POLICIES["current"]).run("search_docs", SEARCH["input"] | {"query": "환불한 주문의 수수료 정산"}, "toolu_1", Session(None, date(2027, 1, 20), role=role))
        seen.append({b["source"].split("@")[0] for b in run.block["content"]})
    assert "S1" in seen[0] and "S1" not in seen[1]


def test_v6_is_untouched(api, ask, monkeypatch):
    """기본값에서 v6이 보내는 요청에는 새것이 하나도 없다."""
    got = ask(make_target("assistant"))
    [body] = api.requests
    text = json.dumps(body, ensure_ascii=False)
    assert "search_docs" not in text and "search_result" not in text and [t["name"] for t in body["tools"]] == [t["name"] for t in tools.TOOLS]
    assert "".join(b["text"] for b in body["system"]) == assistant.SYSTEM and got.retrieval is None and got.blocks == []
    assert [m for m in body["messages"] if m["role"] == "user"][-1]["content"] == ASK


def test_refund_still_needs_the_customer(api, built, ask, monkeypatch):
    """문서를 찾는 도구가 늘어도 접수는 승인 없이 되지 않는다."""
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    write = next(t for t in tools.TOOLS if t["name"] in tools.WRITES)
    api.say(content=[SEARCH, {"type": "tool_use", "id": "toolu_2", "name": write["name"], "input": {"order_id": "20261203-1188", "reason": "단순 변심"}}], stop_reason="tool_use")
    api.say("앱에서 신청해 주세요.")
    got = ask(make_target("rag-v9"))
    assert got.confirms == [] and got.added == [] and [c["name"] for c in got.tool_calls] == ["search_docs", write["name"]]
    assert got.tool_calls[1]["error"]


def test_fake_target_needs_nothing(api, tmp_path, ask, monkeypatch):
    for find in ("always", "tool"):
        monkeypatch.setattr(config, "RAG_FIND", find)
        got = ask(make_target("rag-v9", fake=True))
        assert got.status == "ok" and got.retrieval["context"] and got.retrieval["citations"] and all(c["in_context"] for c in got.retrieval["citations"])
    assert api.requests == []
