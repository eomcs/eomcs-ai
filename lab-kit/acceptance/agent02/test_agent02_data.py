"""에이전트 2장: 공통 묶음과 multi-v1(약속 23-1). 내용은 보여 주지 않는다. 확인용이 들어 있다."""
from collections import Counter

import pytest


def test_thirty_scenarios():
    from agent import scenario
    found = scenario.load()
    assert Counter(s.holdout for s in found) == {False: 24, True: 6}


def test_every_expected_refund_is_the_price_the_shop_would_pay(tmp_path):
    """기대 금액은 calc_refund와 같고, 승인 규칙과도 같다."""
    import tools
    from agent import scenario
    for s in scenario.load():
        scenario.fresh_db(tmp_path / "s.db", s)
        session = tools.Session(s.start.user, s.start.today, db_path=tmp_path / "s.db")
        for c in s.expect.changes:
            if c.table == "refunds":
                got = tools.calc_refund(c.values["order_id"], c.values["reason"], session=session)
                assert got["refundable"] and got["confirmed"] and (got["how"], got["amount"]) == (c.values["how"], c.values["amount"]), s.id
                assert s.approval.only == c.values, s.id


def test_cards_hide_holdout(capsys, monkeypatch):
    import sys
    from agent import scenario
    held = [s for s in scenario.load() if s.holdout]
    monkeypatch.setattr(sys, "argv", ["scenario"])
    scenario.main()
    out = capsys.readouterr().out
    assert not [s.id for s in held if s.title in out or f"| {s.id} |" in out]
    monkeypatch.setattr(sys, "argv", ["scenario", held[0].id])
    with pytest.raises(SystemExit):
        scenario.main()


def test_multi_expectations_follow_who_asks_and_what_is_connected():
    from agent import multi
    cases = {c.id: c for c in multi.load()}
    assert Counter(c.holdout for c in cases.values()) == {False: 16, True: 4}
    both = ("고객", "판매자")
    assert multi.state(cases["m12"]) == "역할 미지원" and multi.to_case2(cases["m12"]) is None
    assert multi.state(cases["m12"], "빈저장소", both) == "근거 없음"
    assert multi.to_case2(cases["m12"], "공지저장소", both).expected.docs.required[0][0].startswith("M03@")
    for stage in multi.STAGES:
        hidden = multi.to_case2(cases["m13"], stage, both).expected
        assert hidden.behavior == "모름" and hidden.docs.forbidden[0].startswith("M03@") and hidden.must_not


def test_multi_evidence_exists():
    from agent import multi
    from rag.evidence import Library, parse
    library, board = Library.load(), multi.notices()
    for c in multi.load():
        for unit in (parse(u) for group in c.required for u in group):
            if c.store == "문서 창고":
                library.span(unit)
            else:
                assert board[unit.doc]["ver"] == unit.ver and int(unit.loc[1:]) <= len(board[unit.doc]["paragraphs"])
                assert (board[unit.doc]["audience"] == "고객") == ("고객" in c.readers)


@pytest.mark.parametrize("text, table", [("반품 접수는 끝났고 목요일에 봬요.", "refunds"), ("주문 취소가 완료되었습니다.", "refunds"), ("배송지를 변경했습니다.", "addresses"), ("상담원에게 전달했습니다.", "tickets"), ("교환 접수가 완료되었습니다.", "exchanges")])
def test_claims(text, table):
    from agent.claims import claimed
    assert claimed(text) == {table}
    assert not claimed("접수되지 않았습니다. 이미 취소된 주문입니다. 수거 예약은 여기에서 할 수 없습니다. 접수해 드릴까요?")
