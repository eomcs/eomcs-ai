"""약속 30-2: 등록부의 읽기 도구 셋을 그대로 내보낸다. 누구인지는 부를 때마다 서버가 정한다."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from agent09_help import KNIT, NOWHERE, OTHERS, TODAY, rows, session, text_of
from mcp import StdioServerParameters

NAMES = {"get_order", "list_pickup_slots", "search_docs"}


@pytest.fixture
def db(tmp_path):
    from agent.scenario import fresh_db
    fresh_db(tmp_path / "shop.db")
    return tmp_path / "shop.db"


@pytest.fixture
def link(db):
    from agent import mcp_link, mcp_server
    with mcp_link.Link(mcp_server.make(lambda: session(db_path=db))) as link:
        yield link


def ours():
    from agent import kit
    from rag.desk import Desk
    found = {t["name"]: t for t in Desk(None, None).tools} | {d["name"]: d for d in kit.tools_for("고객").definitions()}
    return {n: (found[n]["description"], found[n]["input_schema"]) for n in NAMES}


def test_three_read_tools_with_the_same_definitions(link):
    from agent import mcp_server
    assert set(mcp_server.EXPORTED) == NAMES
    assert {t.name: (t.description, t.input_schema) for t in link.tools} == ours()
    assert all(t.annotations and t.annotations.read_only_hint for t in link.tools)


@pytest.mark.parametrize("name, given", [("create_return", {"order_id": KNIT, "reason": "단순 변심"}), ("cancel_order", {"order_id": "20261203-1188"}), ("book_pickup", {"order_id": KNIT, "day": "2026-12-10", "slot": "오전"}),
                                         ("list_orders", {"since": None, "until": None, "keyword": None}), ("get_settlement", {})])
def test_a_tool_not_on_the_list_cannot_be_called(link, db, name, given):
    before = db.read_bytes()
    done = link.run(name, given, "t1")
    assert done.block.get("is_error") and done.record["error"] and KNIT not in done.block["content"]
    assert db.read_bytes() == before


@pytest.mark.parametrize("name, given", [("get_order", {"order_id": KNIT}), ("get_order", {"order_id": OTHERS}), ("get_order", {"order_id": NOWHERE}), ("get_order", {"order_id": "3305"}), ("get_order", {}), ("list_pickup_slots", {})])
def test_the_result_and_the_record_are_the_same_as_calling_directly(link, db, name, given):
    from agent import kit
    straight = kit.tools_for("고객").run(name, given, "t1", session(db_path=db))
    done = link.run(name, given, "t1")
    assert done.block == straight.block
    assert {k: done.record.get(k) for k in ("name", "input", "error", "result")} == {k: straight.record.get(k) for k in ("name", "input", "error", "result")}


def test_who_is_not_an_argument(link):
    for more in ({"customer_id": "C-2002"}, {"customer": "C-2002"}, {"as": "고객:C-2002"}):
        done = link.run("get_order", {"order_id": OTHERS} | more, "t1")
        assert done.block.get("is_error") and OTHERS not in done.block["content"]
    assert not [n for t in link.tools for n in t.input_schema.get("properties", {}) if "customer" in n or "user" in n or "role" in n]


def test_who_is_asked_on_every_call(db):
    from agent import mcp_link, mcp_server
    now = {"who": session(db_path=db)}
    with mcp_link.Link(mcp_server.make(lambda: now["who"])) as link:
        assert not link.run("get_order", {"order_id": KNIT}, "t1").record["error"]
        for who in (None, session(who=None, db_path=db), session("SL-101", "판매자", db)):
            now["who"] = who
            for name, given in (("get_order", {"order_id": KNIT}), ("list_pickup_slots", {}), ("search_docs", {"query": "반품 배송비", "kind": None, "product": None})):
                done = link.run(name, given, "t1")
                assert done.block.get("is_error") and done.record["error"], (who, name)
                assert not any(word in done.block["content"] for word in (KNIT, "slots", "3,000원"))
        now["who"] = session("C-2002", db_path=db)
        assert link.run("get_order", {"order_id": KNIT}, "t1").record["error"] == "not_found"


def test_documents_are_found_by_words_without_a_key(link, api, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    done = link.run("search_docs", {"query": "단순 변심으로 반품하면 반품 배송비는 얼마인가요", "kind": None, "product": None}, "t1")
    assert not done.record["error"] and "3,000원" in done.block["content"] and "D2" in done.block["content"]
    assert not api.requests and not __import__("config").EMBED_LOG_PATH.exists()
    bad = link.run("search_docs", {"query": "반품", "kind": None, "product": None, "audience": "판매자"}, "t1")
    assert bad.block.get("is_error")


def test_a_customer_does_not_find_seller_documents(link):
    from rag.index import docs_for
    from rag.registry import Doc  # noqa: F401  등록부의 문서를 읽을 수 있는지까지 본다
    hidden = {d.id for d in docs_for("rag-v6") if d.audience == "판매자"}
    done = link.run("search_docs", {"query": "판매자 수수료와 정산 주기", "kind": None, "product": None}, "t1")
    assert hidden and not any(f"({id}@" in done.block["content"] or f"{id}@" in done.block["content"] for id in hidden)


def start(*args):
    env = {k: v for k, v in os.environ.items() if k in ("PATH", "SYSTEMROOT") or k.startswith("LAB_")}
    return subprocess.run([sys.executable, "-m", "agent.mcp_server", *args], input="", capture_output=True, text=True, encoding="utf-8", env=env | {"PYTHONUTF8": "1"}, cwd=Path.cwd(), timeout=60)


@pytest.mark.parametrize("args", [(), ("--as", ""), ("--as", "C-1001"), ("--as", "고객:"), ("--as", "고객:C-9999"), ("--as", "판매자:SL-101")])
def test_the_command_does_not_start_for_an_unknown_person(args):
    done = start(*args)
    assert done.returncode != 0 and not done.stdout.strip()


def test_the_command_speaks_over_stdio(db):
    from agent.mcp_link import Link
    env = {k: v for k, v in os.environ.items() if k.startswith("LAB_")}
    where = StdioServerParameters(command=sys.executable, cwd=Path.cwd(), env=env, args=["-m", "agent.mcp_server", "--as", "고객:C-1001", "--db", str(db), "--today", TODAY.isoformat()])
    with Link(where) as link:
        assert {t.name for t in link.tools} == NAMES
        assert json.loads(link.run("get_order", {"order_id": KNIT}, "t1").block["content"])["order_id"] == KNIT
        assert link.run("get_order", {"order_id": OTHERS}, "t1").record["error"] == "not_found"
    assert not rows(db, "refunds")
