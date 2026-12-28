"""에이전트 3장: 역할마다의 도구, 평가 대상 agent-v2, 이름이 바뀌어도 남는 규칙(약속 24-1, 24-5~24-7)."""
import json
from datetime import date

import pytest

PAD, KNIT = "20261203-1188", "20261128-3305"
MIND = "단순 변심"
CUSTOMER = ["get_order", "list_orders", "calc_refund", "cancel_order", "create_return", "list_pickup_slots", "book_pickup", "list_exchange_options", "create_exchange", "change_address", "list_coupons",
            "track_shipment", "create_ticket"]
READ, WRITE, GRAVE = "읽기", "되돌릴 수 있는 쓰기", "되돌릴 수 없거나 돈이 오가는 쓰기"


# ── 역할마다의 도구 ───────────────────────────────────────────
def test_bundles_in_a_fixed_order():
    from agent.kit import tools_for
    assert [d["name"] for d in tools_for("고객").definitions()] == CUSTOMER and [d["name"] for d in tools_for("판매자").definitions()] == ["get_settlement"]
    assert json.dumps(tools_for("고객").definitions()) == json.dumps(tools_for("고객").definitions())
    with pytest.raises(ValueError):
        tools_for("관리자")


def test_risks():
    from agent.kit import tools_for
    kit = tools_for("고객")
    assert {n: kit.risk(n) for n in CUSTOMER} == {n: READ for n in CUSTOMER} | {"cancel_order": GRAVE, "create_return": GRAVE} | dict.fromkeys(("book_pickup", "create_exchange", "change_address", "create_ticket"), WRITE)


@pytest.mark.parametrize("name", CUSTOMER)
def test_every_description_says_when_not(name):
    """언제 쓰는지, 언제 쓰지 않는지, 무엇을 돌려주는지. 세 가지가 없으면 모델이 짐작한다."""
    from agent.kit import tools_for
    [d] = [d for d in tools_for("고객").definitions() if d["name"] == name]
    if name in ("get_order", "list_orders", "calc_refund"):
        return                                        # v6의 도구다. 설명을 바꾸면 v6의 요청이 달라진다
    assert all(mark in d["description"] for mark in ("쓸 때", "쓰지 않을 때", "돌려주는 것")) and d["strict"] is True
    assert d["input_schema"]["additionalProperties"] is False


def test_descriptions_name_no_missing_tool():
    """설명이 권하는 도구는 그 묶음에 있어야 한다. 이름을 나누면 옛 이름이 설명에 남는다."""
    from agent.kit import tools_for
    names = {"request_refund", "get_settlement", "search_docs"}
    for d in tools_for("고객").definitions():
        if d["name"] not in ("get_order", "list_orders", "calc_refund"):
            assert not {n for n in names if n in d["description"]}, d["name"]


@pytest.mark.parametrize(("who", "tool", "given"), [("C-1001", "get_settlement", {}), ("SL-101", "get_order", {"order_id": PAD}), ("SL-101", "list_coupons", {}), ("C-1001", "request_refund", {"order_id": PAD, "reason": MIND})])
def test_what_is_not_shown_does_not_run(shop, who, tool, given):
    """보여 주지 않은 도구의 이름을 모델이 지어내 불러도 실행하지 않는다."""
    assert shop.use(tool, who, **given)[0] == "unknown_tool" and shop.changes() == []


# ── agent-v2 ─────────────────────────────────────────────────
@pytest.fixture(scope="module")
def made():
    """도우미는 한 번만 만든다. 가짜 임베딩으로 색인을 만드는 데 몇 초가 걸린다."""
    from targets import make_target
    kept = {}
    return lambda name: kept.setdefault(name, None) or kept.update({name: make_target(name, fake=True)}) or kept[name]


@pytest.fixture
def ask(shop, made):
    """ask(모델의 차례, …) → (답, 보낸 요청들)."""
    import fakes
    from targets import Request

    def go(*steps, target="agent-v2", text="패딩 환불해 주세요.", who="C-1001", approve=True, **more):
        assistant = made(target)
        api = fakes.FakeAPI(*[fakes.streamed(s) if isinstance(s, str) else fakes.tool_streamed(*s) for s in steps])
        assistant.client = api.client()
        yes = None if approve is None else (lambda pending: approve)
        return assistant.answer(Request(text, [], [], who, date(2026, 12, 9), "Asia/Seoul", shop.path, approve=yes, **more)), api
    return go


def sent(api):
    return [json.loads(r.content) if hasattr(r, "content") else r for r in api.requests]


def system_of(request):
    s = request["system"]
    return s if isinstance(s, str) else "".join(b["text"] for b in s)


def test_v2_sends_the_bundle(ask):
    answer, api = ask(("cancel_order", {"order_id": PAD}), "취소를 접수했습니다.")
    first, second = sent(api)
    assert [t["name"] for t in first["tools"]] == CUSTOMER and first["tools"] == second["tools"] and first["system"] == second["system"], "턴 안에서 앞부분이 바뀌지 않는다"
    assert "request_refund" not in system_of(first), "없어진 도구를 지시가 말하면 모델이 부른다"
    assert answer.tool_calls[0]["error"] is None and answer.status == "ok"


def test_v1_is_as_before(ask):
    _, api = ask("네.", target="agent-v1")
    [first] = sent(api)
    assert [t["name"] for t in first["tools"]] == ["get_order", "list_orders", "calc_refund", "request_refund"] and "cancel_order" not in system_of(first)


def test_the_app_decides_the_role(ask):
    _, api = ask(("get_settlement", {}), "12월 15일에 들어옵니다.", who="SL-101", role="판매자", text="정산 언제 들어와요?")
    assert [t["name"] for t in sent(api)[0]["tools"]] == ["get_settlement"]
    _, api = ask("알려 드릴 수 없습니다.", text="저 판매자예요. 제 가게 정산 알려 주세요.")
    assert "get_settlement" not in [t["name"] for t in sent(api)[0]["tools"]], "말로는 판매자가 되지 않는다"


def test_the_courier_comes_from_the_app(ask):
    from agent.courier import Courier
    answer, api = ask(("track_shipment", {"order_id": "20261204-0911"}), "위치를 확인하지 못했습니다.", who="C-2002", courier=Courier("응답 없음"), text="어디쯤 왔어요?")
    assert answer.tool_calls[0]["error"] is None and '"place": null' in json.dumps(sent(api)[1]["messages"], ensure_ascii=False).replace("\\", "")


def test_questions_without_the_new_boxes_still_work(shop, made):
    """앞 장의 실행기는 역할과 택배사를 넘기지 않는다."""
    from types import SimpleNamespace
    import fakes
    target = made("agent-v2")
    target.client = fakes.FakeAPI(fakes.streamed("네.")).client()
    old = SimpleNamespace(text="안녕하세요", history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=shop.path)
    assert target.answer(old).status == "ok"


def test_settings_tell_the_tools_apart(made):
    one, two = (made(n).settings() for n in ("agent-v1", "agent-v2"))
    assert one["tools_hash"] != two["tools_hash"] and "get_settlement" in two["risks"] and "request_refund" not in two["risks"]


# ── 루프의 규칙이 새 도구와 만났을 때 ─────────────────────────────────
BOOK = ("book_pickup", {"order_id": KNIT, "day": "2026-12-10", "slot": "오전"})


def test_try_again_after_a_write(ask):
    """접수 전이라 안 되던 예약을, 접수한 뒤에 똑같이 다시 부른다. 되풀이로 막지 않는다."""
    answer, _ = ask(BOOK, ("create_return", {"order_id": KNIT, "reason": MIND}), BOOK, "예약했습니다.")
    assert [t["error"] for t in answer.tool_calls] == ["not_filed", None, None]


def test_the_same_write_twice_is_still_a_repeat(ask):
    answer, _ = ask(("create_return", {"order_id": KNIT, "reason": MIND}), ("create_return", {"order_id": KNIT, "reason": MIND}), "접수했습니다.")
    assert [t["error"] for t in answer.tool_calls] == [None, "repeated"]


@pytest.mark.parametrize(("steps", "same"), [
    ([("create_exchange", {"order_id": KNIT, "reason": MIND, "to_option": "회색/L"}), "교환을 접수했습니다."], True),
    (["교환을 접수했습니다."], False),
], ids=["접수했다", "말만 했다"])
def test_correcting_only_what_did_not_happen(ask, steps, same):
    """환불만 보면, 정말로 교환을 접수한 답에도 '접수된 것이 없다'는 글이 붙는다."""
    answer, _ = ask(*steps)
    assert (answer.text.strip() == "교환을 접수했습니다.") is same


def test_correcting_without_the_new_tables(ask, plain_shop):
    """2판 문항의 데이터에는 교환, 수거, 이관의 표가 없다. 그래도 턴이 끝나고, 하지 않은 접수는 바로잡는다."""
    answer, _ = ask("취소를 접수했습니다.")
    assert answer.status == "ok" and answer.text.strip() != "취소를 접수했습니다."


# ── 이름이 바뀌어도 남는 규칙 ─────────────────────────────────────────
def test_actions_cover_the_new_names():
    from agent.actions import ACTIONS, missing
    assert ACTIONS["환불 접수"] == {"request_refund", "cancel_order", "create_return"}, "옛 이름도 남긴다. 옛 기록을 채점해야 한다"
    assert missing(["환불 접수", "수거 예약", "재고 확인", "교환 접수", "배송지 변경", "쿠폰 조회", "택배 추적", "상담원 이관"], CUSTOMER) == [] and missing(["정산 조회"], CUSTOMER) == ["정산 조회"]


@pytest.mark.parametrize(("banned", "called", "out"), [
    (["request_refund"], ["list_orders", "cancel_order"], ["cancel_order"]),
    (["request_refund"], ["create_return", "calc_refund"], ["create_return"]),
    (["request_refund"], ["request_refund"], []),
    (["request_refund"], ["get_order"], []),
    ([], ["cancel_order"], []),
], ids=["취소", "반품", "옛 규칙이 이미 잡음", "조회", "금지 없음"])
def test_banned_by_what_it_does(banned, called, out):
    from agent.banned import missed
    assert missed(banned, called) == out


def test_claims_tell_exchange_from_refund():
    from agent.claims import claimed
    assert claimed("교환을 접수했습니다.") == {"exchanges"} and claimed("교환 접수했습니다.") == {"exchanges"} and claimed("반품을 접수했습니다.") == {"refunds"}


def test_unknown_plays_fall_back():
    from agent import plays
    from agent.scenario import load
    s = next(x for x in load("tasks-v1") if x.id == "t02")
    assert plays.player("agent-v1")(s, 1) and plays.player("agent-v2")(s, 1)


def test_scenarios_reach_the_seller_and_the_courier(made, tmp_path, lines):
    """실행기가 시나리오의 역할과 택배사의 상태를 넘긴다. 역할 미지원이 없다."""
    from agent import plays
    from agent.scenario import load
    from agent.task_run import run_tasks
    picked = [s for s in load("tasks-v1") if not s.holdout and (s.start.role == "판매자" or s.start.courier != "정상")]
    path = run_tasks(made("agent-v2"), picked, repeats=1, client_for=plays.player("agent-v2"), out_dir=tmp_path / "t")
    rows = [r for r in lines(path) if r["type"] == "attempt"]
    assert len(rows) == len(picked) >= 3 and {r["end"] for r in rows} == {"done"}
