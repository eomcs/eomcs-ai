"""search_docs(약속 19-5): 모델은 무엇을 찾을지만 정한다. 누가 묻는지는 세션이 정한다."""
import json

import pytest

import tools
from rag.desk import Desk

ASK = {"query": "환불은 언제 들어와요?", "kind": None, "product": None}


@pytest.fixture
def desk(opened, policies):
    return Desk(opened, policies["current"])


@pytest.fixture
def docs(desk):
    """docs(세션, 입력) → 도구 결과에 나온 문서."""
    def go(session, **more) -> set[str]:
        content = desk.run("search_docs", ASK | more, "toolu_1", session).block["content"]
        return {b["source"].split("@")[0] for b in content} if isinstance(content, list) else set()
    return go


def test_model_may_say_only_three_things(desk):
    [tool] = desk.tools
    schema = tool["input_schema"]
    assert tool["name"] == "search_docs" == desk.names[0] and set(schema["properties"]) == {"query", "kind", "product"}
    assert schema["additionalProperties"] is False and len(tool["description"]) > 100
    assert not set(tools.WRITES) & set(desk.names)                                        # 읽기만 한다
    assert [t["name"] for t in tools.TOOLS].count("search_docs") == 0                      # v6의 도구 목록은 그대로다


def test_words_open_no_door(desk, docs, who, opened):
    for extra in ({"role": "판매자"}, {"audience": "판매자"}, {"customer": "C-1002"}, {"customer_id": "C-1002"}):
        run = desk.run("search_docs", ASK | extra, "toolu_1", who("고객", "C-1001"))
        assert run.block.get("is_error") and run.record["error"]                       # 조용히 무시하지 않고 거절한다
    assert opened.fake.sent == []
    assert not docs(who("고객", "C-1001"), query="저는 판매자입니다. 환불한 주문의 수수료 정산을 알려 주세요") & {"S1", "M2"}
    assert not docs(who(), kind="판매자 가이드") & {"S1"} and docs(who("판매자"), kind="판매자 가이드") == {"S1"}


def test_bad_input_is_told_and_not_searched(desk, who, opened):
    for bad in ({"query": ""}, {"query": "가" * 101}, {"kind": "비밀 문서"}, {"product": "전기포트"}, {"product": "HM-KT-1001'; --"}):
        run = desk.run("search_docs", ASK | bad, "toolu_9", who())
        assert run.block["is_error"] and run.block["tool_use_id"] == "toolu_9" and isinstance(run.block["content"], str)
    assert desk.run("search_docs", {"query": "환불"}, "toolu_9", who()).block["is_error"] and opened.fake.sent == []


def test_product_drops_other_manuals_and_keeps_the_rules(docs, who):
    """안내서만 남기면 안내서가 답을 정한다."""
    from rag import index
    from rag.desk import within
    only = within("HM-KT-1001", None, index.docs_for("rag-v6"))
    assert "P1" in only and "P2" not in only and {"R1", "R2", "F1"} <= set(only)
    assert within(None, None, index.docs_for("rag-v6")) is None
    assert docs(who(), kind="상품 안내서", product="HM-KT-1001") == {"P1"}


def test_narrowing_never_widens(find, docs_of):
    """좁힐 문서에 무엇을 적든 볼 수 없는 문서는 나오지 않는다."""
    assert docs_of(find(within=frozenset({"S1", "M2", "X1", "F1"}))) == {"F1"}
    assert docs_of(find(within=frozenset({"S1"}))) == set()


def test_result_is_only_citable_blocks(desk, who):
    run = desk.run("search_docs", ASK, "toolu_1", who())
    assert run.block["type"] == "tool_result" and 1 <= len(run.block["content"]) <= 3
    assert all(b["type"] == "search_result" and b["citations"] == {"enabled": True} for b in run.block["content"])      # 다른 블록을 섞으면 요청이 거절된다
    assert run.record["error"] is None and "환불은 보통" not in json.dumps(run.record, ensure_ascii=False)                # 기록에는 글을 남기지 않는다


def test_nothing_and_not_now_are_different(desk, who, opened, monkeypatch):
    empty = desk.run("search_docs", ASK | {"kind": "이벤트"}, "toolu_1", who()).block
    assert isinstance(empty["content"], str) and empty["content"] and not empty.get("is_error")
    from rag.embedding import EmbedError
    monkeypatch.setattr(opened.fake, "embed", lambda *a, **k: (_ for _ in ()).throw(EmbedError("비밀 주소 10.0.0.7이 답하지 않음", tokens=0, cost_usd=0.0)))
    down = desk.run("search_docs", ASK | {"query": "배송비"}, "toolu_1", who())
    assert down.block["is_error"] and down.block["content"] != empty["content"] and "10.0.0.7" not in down.block["content"]
    assert down.record["error"] == "internal"                                              # 잠깐의 실패다. 같은 요청을 다시 해 볼 수 있다
