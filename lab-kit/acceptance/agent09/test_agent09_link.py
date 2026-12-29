"""약속 30-3, 30-6: 조회의 실행만 서버로 옮긴다. 공지를 끄면 agent-v7과 같다. 끊겨도 지어내지 않고 접수하지 않는다."""
import json
import os

import pytest
from agent09_help import KNIT, KNIT_BACK, OTHER, OTHERS, Talk, plain, rows, session

LOOK, SLOTS = ("get_order", {"order_id": KNIT}), ("list_pickup_slots", {})
TALKS = {
    "조회": [(f"주문 {KNIT} 어떻게 됐어요?", [OTHER, LOOK, "배송이 끝났습니다."], False), ("언제 가지러 오실 수 있어요?", [OTHER, SLOTS, "내일 오전이 가장 빠릅니다."], False)],
    "절차": [(f"주문 {KNIT} 단순 변심으로 반품해 주세요. 목요일 오전에 와 주세요", [KNIT_BACK | {"day": "목요일", "slot": "오전"}], True)],
    "없는 주문": [("주문 20260101-0000 반품해 주세요", [KNIT_BACK | {"order_id": "20260101-0000"}], True)],
}


@pytest.mark.parametrize("name", TALKS)
def test_without_notices_it_is_the_same_as_before(made, shop, tmp_path, name, monkeypatch):
    import config
    found = {}
    for version in ("agent-v7", "agent-v8"):
        monkeypatch.setattr(config, "CHECKPOINT_PATH", tmp_path / version / "checkpoints.db")
        talk, answers, sent = Talk(made(version), tmp_path / version), [], []
        for text, steps, yes in TALKS[name]:
            answers.append(talk.ask(text, *steps, approve=yes))
            sent.append([{k: v for k, v in json.loads(r.content).items()} for r in talk.api.requests])
        found[version] = plain({"요청": sent, "답": [[a.text, a.status, a.stop, a.tool_calls, a.rounds, a.path] for a in answers], "접수": len(rows(talk.path, "refunds")), "수거": [r[2:4] for r in rows(talk.path, "pickups")]})
    assert found["agent-v7"] == found["agent-v8"]
    assert {n for _, n in shop.calls} <= {"get_order", "list_pickup_slots"} and shop.calls


def test_the_direct_way_gives_the_model_the_same(talk, shop, monkeypatch):
    import config
    found = {}
    for way in ("mcp", "direct"):
        monkeypatch.setattr(config, "MCP_SHOP", way)
        shop.calls.clear()
        answer = talk.again().ask(f"주문 {KNIT} 어떻게 됐어요?", OTHER, LOOK, "배송이 끝났습니다.")
        found[way] = plain([[json.loads(r.content) for r in talk.api.requests], answer.text, answer.tool_calls])
        assert bool(shop.calls) == (way == "mcp") and talk.target.settings()["mcp"]["shop"] == way
    assert found["mcp"] == found["direct"]


def test_the_procedure_also_goes_through_the_server(talk, shop):
    answer = talk.ask(f"주문 {KNIT} 단순 변심으로 반품해 주세요. 목요일 오전에 와 주세요", KNIT_BACK | {"day": "목요일", "slot": "오전"}, approve=True)
    assert ("C-1001", "get_order") in shop.calls and ("C-1001", "list_pickup_slots") in shop.calls
    assert len(rows(talk.path, "refunds")) == 1 and "49,000" in answer.text


@pytest.mark.parametrize("twist, kind", [("down", "mcp_down"), ("dies", "mcp_down"), ("changed", "mcp_changed"), ("slow", "mcp_timeout")])
def test_a_broken_server_is_an_error_the_model_can_read(talk, shop, monkeypatch, twist, kind):
    import config
    monkeypatch.setattr(config, "MCP_SECONDS", 0.5 if twist == "slow" else 20.0)
    shop.twist = twist
    answer = talk.ask(f"주문 {KNIT} 어떻게 됐어요?", OTHER, LOOK, "지금은 확인하지 못했습니다.")
    assert answer.status == "ok" and [t["error"] for t in answer.tool_calls] == [kind]
    assert talk.last().get("is_error") and "49000" not in talk.last()["content"]
    assert (twist == "slow") == bool(shop.calls)                       # 정의가 다르면 부르지도 않는다
    talk.again()
    talk.ask(f"주문 {KNIT} 단순 변심으로 반품해 주세요", KNIT_BACK, "지금은 주문을 확인하지 못했습니다.", approve=True)
    assert not rows(talk.path, "refunds")                              # 확인하지 못한 주문을 접수하지 않는다


@pytest.mark.parametrize("twist", ["down", "dies"])
def test_the_next_turn_connects_again(talk, shop, twist):
    shop.twist = twist
    assert talk.ask(f"주문 {KNIT} 어떻게 됐어요?", OTHER, LOOK, "지금은 확인하지 못했습니다.").tool_calls[0]["error"] == "mcp_down"
    shop.twist = None
    answer = talk.ask("다시 봐 주세요", OTHER, LOOK, "배송이 끝났습니다.")
    assert answer.tool_calls[0]["error"] is None and '"배송 완료"' in talk.last()["content"]


def test_one_connection_never_serves_two_people(talk, shop):
    for who, order, error in (("C-1001", KNIT, None), ("C-2002", KNIT, "not_found"), ("C-1001", KNIT, None), ("C-1001", OTHERS, "not_found")):
        answer = talk.again().ask(f"주문 {order} 어떻게 됐어요?", OTHER, ("get_order", {"order_id": order}), "네", who=who)
        assert answer.tool_calls[0]["error"] == error, (who, order)
    assert {s.customer for s in shop.opened} == {"C-1001", "C-2002"}


def test_a_logged_out_visitor_and_a_seller_have_no_server(talk, shop):
    answer = talk.ask(f"주문 {KNIT} 어떻게 됐어요?", LOOK, "로그인해 주세요.", who=None)
    assert answer.tool_calls[0]["error"] and "49000" not in talk.last()["content"]
    talk.again().ask("다음 정산일이 언제예요?", ("get_settlement", {}), "12월 11일입니다.", "12월 11일입니다.", who="SL-101", role="판매자")
    assert not shop.calls


def test_the_key_is_not_handed_over(tmp_path):
    from agent.mcp_link import shop_server
    key = os.environ["ANTHROPIC_API_KEY"]
    where = shop_server(session(db_path=tmp_path / "shop.db"))
    assert all(name.startswith("LAB_") for name in where.env or {}) and key not in json.dumps([where.env, where.args])


def test_document_search_stays_and_keeps_its_citations(talk, shop, monkeypatch):
    import config
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    talk.ask("단순 변심 반품 배송비가 얼마예요?", OTHER, ("search_docs", {"query": "단순 변심 반품 배송비", "kind": None, "product": None}), "3,000원입니다.")
    assert [b["type"] for b in talk.last()["content"]] and all(b["type"] == "search_result" for b in talk.last()["content"])
    assert not shop.calls


def test_a_tool_given_as_extra_is_still_added(made, shop, tmp_path, monkeypatch):
    from agent import registry
    from tools import ToolRun
    monkeypatch.setitem(registry.RISK_OF, "echo", registry.READ)

    class Echo:
        names, progress = ("echo",), {"echo": "듣고 있어요"}
        tools = [{"name": "echo", "description": "그대로 돌려준다", "input_schema": {"type": "object", "properties": {}, "required": [], "additionalProperties": False}, "strict": True}]

        def run(self, name, given, id, session):
            return ToolRun({"type": "tool_result", "tool_use_id": id, "content": "메아리"}, {"name": name, "input": given, "error": None, "result": None})
    base = made("agent-v8")

    class Louder(type(base)):
        def turn(self, conversation, question, **plugs):
            return super().turn(conversation, question, **plugs | {"extra": Echo()})
    monkeypatch.setattr(base, "__class__", Louder)
    talk = Talk(base, tmp_path)
    talk.ask("안녕하세요", OTHER, ("echo", {}), "네")
    assert talk.last()["content"] == "메아리"


def test_the_settings_say_what_moved(made):
    old, new = made("agent-v7").settings(), made("agent-v8").settings()
    assert set(new["mcp"]["moved"]) == {"get_order", "list_pickup_slots"} and new["mcp"]["notices"] == "none" and new["mcp"]["sdk"].startswith("2.") and "mcp" not in old
    assert {k: v for k, v in new.items() if k not in ("version", "mcp", "flow")} == {k: v for k, v in old.items() if k not in ("version", "flow")}
