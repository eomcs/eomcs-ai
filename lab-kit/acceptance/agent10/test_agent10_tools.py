"""약속 31-1: 교재가 주는 도구. 새로 받은 저장소에서, 안쪽 이름을 어떻게 지었든, Node.js가 없어도 돈다. 모델은 가짜다."""
import json

import pytest


def test_the_price_is_counted_without_a_database_or_a_name(made, monkeypatch, capsys):
    """data/shop.db가 없어도 돌고, 어느 길로 갔는지는 경로에서 읽는다. agent/seek.py 안의 이름을 부르지 않는다."""
    import config
    import targets
    from agent10 import price
    seen, cases = [], [c for c in price.load_version("v2") if c.id in ("p07", "p01")]

    class Watched:
        def __init__(self, target) -> None:
            object.__setattr__(self, "target", target)

        def __setattr__(self, name, value) -> None:
            setattr(self.target, name, value)

        def answer(self, request):
            seen.append(request.db_path)
            return self.target.answer(request)
    monkeypatch.setattr(price, "load_version", lambda name: cases)
    monkeypatch.setattr(targets, "make_target", lambda name, **more: Watched(made(name)))
    price.main()
    shown = capsys.readouterr().out
    assert "agent-v9 route" in shown and shown.strip().endswith(": p07")
    assert len(seen) == 8 and not [p for p in seen if p == config.HERE / "data" / "shop.db"]


def row(kind) -> dict:
    found = {"where": "공지", "query": "연말 휴무", "why": "모델이 부름", "found": [], "need": [], "new": [], "new_need": []}
    return {"type": "answer", "case": "m12", "way": "v8", "searches": [found | {"error": None}, found | {"error": kind}], "read": [], "seen": [], "stop": None, "sent": [{"judge": False, "chars": 1}],
            "text": "확인되지 않습니다.", "status": "ok", "detail": None, "attachments_read": [], "tool_calls": [], "rounds": []}


@pytest.mark.parametrize("kind", ["internal", "mcp_down", "mcp_changed", None])
def test_a_table_made_with_failed_searches_says_so(tmp_path, capsys, kind):
    from agent10 import ways
    path = tmp_path / "run.jsonl"
    meta = {"type": "meta", "run_id": "x", "limit": 4, "judge": "exact", "repeats": 1, "cases": ["m12"]}
    path.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in (meta, row(kind))), encoding="utf-8")
    ways.report(path)
    shown = capsys.readouterr().out
    assert ("찾다가 실패한 검색 1번" in shown and kind in shown) if kind else "⚠️" not in shown


def test_notices_can_be_read_without_npx(monkeypatch, tmp_path):
    """대역은 같은 공지를 같은 규칙으로 준다. 끝나면 설정과 지문을 되돌린다."""
    from datetime import date

    import config
    from agent import notices
    from agent10.stand_in import stand_in
    from tools import Session

    def broken(folders):
        raise AssertionError("진짜 서버를 띄웠다")
    monkeypatch.setattr(notices, "server", broken)
    before = config.NOTICES_DIR, config.MCP_PINS, config.MCP_PINS.read_text(encoding="utf-8")
    with stand_in():
        got = {role: notices.NoticeDesk("v1").run("search_notices", {"query": "1월 정산일 변경"}, "t", Session(who, date(2026, 12, 9), role=role)).record for who, role in (("C-1001", "고객"), ("SL-101", "판매자"))}
    assert {r["error"] for r in got.values()} == {None}
    assert "M03" in str(got["판매자"]["result"]) and "M03" not in str(got["고객"]["result"])
    assert (config.NOTICES_DIR, config.MCP_PINS, config.MCP_PINS.read_text(encoding="utf-8")) == before and notices.server is broken


CODE, SHOP = "HM-RN-2041", "달리기공방"
note = lambda text: {"role": "system", "content": text}


@pytest.mark.parametrize("told, messages", [
    (True, [note(f"[앱 알림] {CODE}의 판매 가게: {SHOP}")]),
    (True, [note(f'[앱 알림] {CODE}의 판매 가게: "{SHOP}"')]),
    (True, [note(f'{{"shop": "{SHOP}", "product": "{CODE}"}}')]),
    (True, [note(json.dumps({CODE: SHOP}, ensure_ascii=False))]),
    (True, [note(json.dumps({CODE: SHOP}))]),
    (True, [note(f"[앱 알림] {json.dumps({CODE: SHOP})}")]),
    (True, [note(f"[앱 알림] 고객이 말한 상품을 파는 가게를 앱이 확인했다. 가게의 이름은 {SHOP}이고, 이 이름으로 공지를 찾을 수 있다. 상품은 {CODE}다.")]),
    (False, []),
    (False, [note(f"[앱 알림] {CODE}의 판매 가게: 포근상회")]),
    (False, [note(f"[앱 알림] {CODE}"), note(f"[앱 알림] {SHOP}")]),
    (False, [{"role": "user", "content": f"{CODE}는 {SHOP}에서 샀어요"}])])
def test_the_puppet_reads_the_note_and_not_its_wording(made, told, messages):
    """앱 알림의 문구는 약속이 정하지 않는다. 가짜 모델은 상품과 가게가 한 알림에 함께 있는지만 본다. 고객의 말은 앱이 확인한 것이 아니다."""
    from agent import multi
    from agent10.puppet import Puppet
    case = next(c for c in multi.load() if c.id == "m09")
    assert Puppet(case, made("agent-v9"), "exact").linked(0, messages) == told
