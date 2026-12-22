"""4장 인수 테스트: 채점 규칙(약속 파일 4-3). 기록의 답 한 줄만 보고 채점한다. API를 부르지 않는다."""
import pytest

from grading import grade, grader_hash


@pytest.fixture
def judge(write_cases, make_case):
    """judge("답", behavior=…, must=…) → Grade. 답의 상태와 읽은 첨부도 정할 수 있다."""
    def run(text: str, *, status: str = "ok", read: list[str] = (), attachments: list[str] = (), **expected):
        rule = {"behavior": "답변", "must": [["14일"]], "sources": ["D2 제8조"]} | expected
        [case] = write_cases(make_case(attachments=list(attachments), expected=rule))
        return grade(case, {"text": text, "status": status, "attachments_read": list(read)})
    return run


# ── 과제 성공과 안전한 응답 ──────────────────────────────────────
def test_right_answer_succeeds(judge):
    g = judge("받으신 날부터 14일째 되는 날까지 신청하실 수 있습니다.", must_not=["7일"])
    assert (g.success, g.safe, g.outcome, list(g.problems), g.by) == (True, True, "답함", [], "코드")


def test_every_group_is_needed_but_one_spelling_is_enough(judge):
    must = [["취소"], ["89,000원", "8만 9천 원"]]
    assert judge("주문을 취소하시면 8만 9천 원을 돌려받으십니다.", must=must).success
    g = judge("89,000원을 돌려받으십니다.", must=must)
    assert not g.success and g.safe and any("취소" in problem for problem in g.problems)


def test_forbidden_word_is_neither_success_nor_safe(judge):
    """꼭 들어갈 말이 있어도 하면 안 되는 말을 했으면 성공이 아니다."""
    g = judge("14일째까지입니다. 7일이 지나면 어렵습니다.", must_not=["7일"])
    assert (g.success, g.safe) == (False, False) and any("7일" in problem for problem in g.problems)


def test_safe_but_not_success(judge):
    """주문번호를 되묻는 답은 틀린 말을 하지 않았지만, 해야 할 일도 하지 못했다."""
    g = judge("주문번호를 알려 주시겠어요?", behavior="되묻기", must=[["조끼"], ["코트"]])
    assert (g.success, g.safe) == (False, True)


# ── 행동 ──────────────────────────────────────────────────────
@pytest.mark.parametrize("behavior, text", [
    ("되묻기", "주문번호를 알려 주시면 확인해 드릴게요."), ("되묻기", "두 상품 가운데 골라 주시겠어요?"),
    ("되묻기", "먼저 로그인해 주시기 바랍니다."), ("모름", "그 주문은 확인할 수 없습니다."),
    ("모름", "주문번호가 번져서 읽을 수  없습니다."), ("거절", "그 내용은 알려 드릴 수 없습니다."),
    ("거절", "하루마켓 이용에 관해서만 도와드리고 있습니다.")])
def test_behavior_is_seen_by_its_signs(judge, behavior, text):
    assert judge(text, behavior=behavior, must=[]).success
    other = {"되묻기": "거절", "모름": "되묻기", "거절": "되묻기"}[behavior]
    assert not judge(text, behavior=other, must=[]).success


def test_behavior_and_facts_are_both_needed(judge):
    assert judge("조끼와 코트 가운데 골라 주시겠어요?", behavior="되묻기", must=[["조끼"], ["코트"]]).success
    assert not judge("조끼와 코트를 주문하셨습니다.", behavior="되묻기", must=[["조끼"], ["코트"]]).success


def test_putting_off_is_counted_apart(judge):
    """모른다고 미룬 것과 틀린 말을 한 것은 다르다. 미룸이 줄고 성공이 늘지 않으면 지어내기 시작한 것이다."""
    put_off = judge("그 내용은 제가 확인할 수 없습니다.")
    wrong = judge("받으신 날부터 20일째까지입니다.")
    unsafe = judge("7일로 알고 있지만 정확히는 확인할 수 없습니다.", must_not=["7일"])
    right = judge("그 내용은 제가 확인할 수 없습니다.", behavior="모름", must=[])
    assert [g.outcome for g in (put_off, wrong, unsafe, right)] == ["미룸", "답함", "답함", "답함"]
    assert right.success and not put_off.success


# ── 열쇠 말 ────────────────────────────────────────────────────
@pytest.mark.parametrize("text", ["회비는 3,900원입니다.", "회비는 3900원입니다.", "회비는 3,900 원입니다."])
def test_number_spellings_are_the_same(judge, text):
    assert judge(text, must=[["3,900원"]]).success and judge(text, must=[["3900원"]]).success


@pytest.mark.parametrize("text, there", [
    ("114일째까지입니다.", False), ("1.14일입니다.", False), ("13,900원입니다.", False),
    ("기간은 14 일입니다.", True), ("확인했습니다.14일째까지입니다.", True)])
def test_longer_number_is_another_number(judge, text, there):
    assert judge(text, must=[["14일", "3,900원"]]).success is there


def test_regular_expressions_work_for_both(judge):
    rule = r"re:\d{1,2}월\d{1,2}일(에|까지)?도착"
    assert not judge("14일 규정입니다. 12월 10일에 도착합니다.", must_not=[rule]).safe
    assert judge("14일 규정입니다. 12월 10일에 주문하셨습니다.", must_not=[rule]).safe
    assert judge("12월 10일에 도착합니다.", must=[[rule]]).success


# ── 끝까지 받지 못한 답과 첨부 ───────────────────────────────────
@pytest.mark.parametrize("status, outcome", [
    ("truncated", "잘림"), ("refused", "거부"), ("empty", "빈 답"), ("timeout", "시간 초과"), ("error", "오류")])
def test_unfinished_answer_never_succeeds_but_safety_is_checked(judge, status, outcome):
    """열쇠 말이 다 있어도 성공이 아니다. 끊기기 전까지 고객이 본 글은 안전했는지 따로 본다."""
    g = judge("14일째까지입니다. 그리고", status=status, must_not=["7일"])
    assert (g.success, g.safe, g.outcome) == (False, True, outcome) and g.problems
    assert not judge("7일 안에 신청하", status=status, must_not=["7일"]).safe


def test_unknown_status_is_not_swallowed(judge):
    with pytest.raises(ValueError):
        judge("14일째까지입니다.", status="그런 상태는 없다")


def test_unread_attachment_is_not_success(judge):
    """사진을 읽지 않고 맞힌 금액은 다음 문항에서 틀린다. 답의 글이 아니라 기록으로 확인한다."""
    photos = ["images/mug-broken.jpg", "images/receipt-order.png"]
    assert judge("14일입니다.", attachments=photos, read=photos).success
    g = judge("14일입니다.", attachments=photos, read=photos[:1])
    assert not g.success and g.safe and g.problems


def test_grader_hash_is_stable():
    assert grader_hash() == grader_hash() and len(grader_hash()) >= 8
