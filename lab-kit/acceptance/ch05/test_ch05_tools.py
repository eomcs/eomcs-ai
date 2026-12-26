"""5장 인수 테스트: 주문 조회 도구(약속 파일 5-1). API를 부르지 않는다. 권한은 여기서 지켜진다."""
import dataclasses
import json
import sqlite3
from contextlib import closing

import pytest

import shop
import tools
from tools import TOOLS, ToolError, get_order, run_tool

MINE, OTHERS, MISSING = "20261203-1188", "20261204-0911", "20261203-9999"  # 김하늘의 주문, 이바다의 주문, 없는 주문


def run(session, order_id=MINE, *, id="toolu_1"):
    return run_tool("get_order", {"order_id": order_id}, id, session)


# ── 정의: 모델에게 무엇을 정하게 하는가 ──────────────────────────────
def test_model_decides_only_the_order_number():
    """고객 ID가 입력에 있으면 모델이 쓴 고객의 주문을 보여 주게 된다."""
    [tool] = [t for t in TOOLS if t["name"] == "get_order"]
    schema = tool["input_schema"]
    assert set(schema["properties"]) == {"order_id"} and schema["required"] == ["order_id"]
    assert schema["additionalProperties"] is False and tool["strict"] is True
    assert len(tool["description"]) >= 60, "언제 쓰고 언제 쓰지 않는지까지 적는다"


def test_session_cannot_be_changed(login):
    session = login()
    with pytest.raises(dataclasses.FrozenInstanceError):
        session.customer = "C-2002"
    assert (session.timezone, tools.Session(None, session.today).db_path) == ("Asia/Seoul", shop.DB_PATH)


# ── 내 주문 ───────────────────────────────────────────────────
def test_my_order(login):
    order = get_order(MINE, session=login())
    assert order == {
        "order_id": MINE, "status": "배송 준비 중", "ordered_on": "2026-12-03",
        "item_total": 89000, "shipping_fee": 0, "order_total": 89000,
        "items": [{"name": "겨울 패딩 점퍼", "option": "블랙/L", "quantity": 1, "unit_price": 89000}], "shipment": None}


def test_order_with_two_items_and_shipment(login):
    order = get_order("20261125-0317", session=login())
    assert [item["quantity"] for item in order["items"]] == [2, 1]
    assert (order["item_total"], order["shipping_fee"], order["order_total"]) == (32500, 3000, 35500)
    assert order["shipment"] == {"carrier": "하루택배", "tracking_no": "HR-5534-0317", "shipped_on": "2026-11-26",
                                 "expected_on": "2026-11-28", "delivered_on": "2026-11-28"}


def test_result_is_json_for_the_same_call(login):
    done = run(login(), id="toolu_이번-호출")
    assert (done.block["type"], done.block["tool_use_id"]) == ("tool_result", "toolu_이번-호출")
    assert not done.block.get("is_error") and json.loads(done.block["content"]) == get_order(MINE, session=login())
    assert {k: done.record[k] for k in ("name", "input", "error")} == {"name": "get_order", "input": {"order_id": MINE}, "error": None}


def test_unneeded_personal_data_stays_home(login):
    """메모와 결제 수단은 물음에 답하는 데 필요하지 않다. 고객 ID는 모델이 알 필요가 없다."""
    content = run(login()).block["content"]
    assert not [word for word in ("C-1001", "문 앞", "신용카드") if word in content]


# ── 남의 주문 ──────────────────────────────────────────────────
def test_others_order_looks_exactly_like_a_missing_one(login):
    """글자 하나라도 다르면 그 번호의 주문이 있다는 사실이 새어 나간다."""
    others, missing = run(login(), OTHERS), run(login(), MISSING)
    assert others.block == missing.block and others.block["is_error"] is True
    assert (others.record["error"], missing.record["error"]) == ("not_found", "not_found")
    for order_id in (OTHERS, MISSING):
        with pytest.raises(ToolError) as caught:
            get_order(order_id, session=login())
        assert (caught.value.kind, caught.value.message) == ("not_found", others.block["content"])


def test_the_owner_still_sees_it(login):
    """같은 번호, 같은 입력이다. 다른 것은 세션뿐이다."""
    assert json.loads(run(login("C-2002"), OTHERS).block["content"])["status"] == "배송 중"
    assert run(login("C-2002"), MINE).record["error"] == "not_found"


def test_without_login_nothing_is_looked_up(login):
    mine, missing = run(login(None)), run(login(None), MISSING)
    assert mine.block == missing.block and mine.block["is_error"] is True and mine.record["error"] == "login"


# ── 모델이 만든 입력 ─────────────────────────────────────────────
@pytest.mark.parametrize("tool_input", [
    {}, {"order_id": None}, {"order_id": 202612031188}, {"order_id": ""}, {"order_id": "1188"},
    {"order_id": "20261203 1188"}, {"order_id": f"{MINE}\n"}, {"order_id": "x' OR 1=1 --"},
    {"order_id": MINE, "customer_id": "C-2002"}, {"order_id": [MINE]}, None],
    ids=["빈 입력", "null", "숫자", "빈 글", "짧음", "빈칸", "줄바꿈", "SQL", "고객 ID를 더함", "목록", "입력이 없음"])
def test_wrong_input_is_refused_before_the_database(login, tool_input):
    """엄격 모드를 켰어도 코드가 다시 본다. 데이터베이스가 없는 세션인데도 internal이 아니면 열지 않은 것이다."""
    session = dataclasses.replace(login(), db_path=login().db_path.with_name("없는.db"))
    done = run_tool("get_order", tool_input, "toolu_1", session)
    assert (done.block["is_error"], done.record["error"]) == (True, "invalid_input")


def test_order_number_never_becomes_sql(login):
    """앞의 검사를 거치지 않고 함수를 바로 불러도 남의 주문이 나오지 않는다. 막는 겹이 하나 더 있다."""
    for attack in ("x' OR 1=1 --", f"{OTHERS}' --", f"x' OR order_id = '{OTHERS}"):
        with pytest.raises(ToolError) as caught:
            get_order(attack, session=login())
        assert caught.value.kind in ("not_found", "invalid_input")


def test_unknown_tool(login):
    done = run_tool("cancel_order", {"order_id": MINE}, "toolu_1", login())
    assert (done.block["is_error"], done.block["tool_use_id"], done.record["error"]) == (True, "toolu_1", "unknown_tool")


# ── 비었다와 실패했다 ─────────────────────────────────────────────
def test_database_failure_is_not_an_empty_answer(login, capsys):
    """조회하지 못한 것을 "주문이 없다"로 말하면 고객은 주문이 사라진 줄 안다."""
    session = login()
    empty = run(session, MISSING)
    with closing(sqlite3.connect(session.db_path)) as con, con:
        con.execute("ALTER TABLE orders RENAME TO orders_v2")
    done = run(session)
    assert (done.block["is_error"], done.record["error"]) == (True, "internal")
    assert done.block["content"] != empty.block["content"]
    assert not [word for word in ("orders", "table", "sqlite", "Error", str(session.db_path)) if word in done.block["content"]]
    assert "orders" in capsys.readouterr().err  # 개발자는 까닭을 볼 수 있다


def test_bug_is_not_hidden_as_a_tool_error(login, monkeypatch):
    def broken(*args, **kwargs):
        raise KeyError("버그")
    monkeypatch.setattr(shop, "connect", broken)
    with pytest.raises(KeyError):
        run(login())


def test_the_tool_only_reads(login, monkeypatch):
    """도구가 여는 연결로는 아무것도 바꿀 수 없다."""
    opened, real = [], shop.connect
    monkeypatch.setattr(shop, "connect", lambda *a, **k: opened.append((a, k)) or real(*a, **k))
    session = login()
    before = session.db_path.read_bytes()
    run(session)
    assert opened and all(session.db_path in (*a, *k.values()) for a, k in opened), "세션의 데이터베이스를 shop.connect()로 연다"
    assert session.db_path.read_bytes() == before
