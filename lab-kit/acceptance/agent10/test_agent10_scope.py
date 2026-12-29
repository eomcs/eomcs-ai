"""약속 31-4: 찾는 길이 늘어도 볼 수 있는 것은 그대로다. 길마다 같은 사례를 돌린다. 판정하는 모델에게 보낸 것도 본다."""
import json

import pytest
from agent10_help import ENOUGH, OTHER, SECRET, lacks, seeks

FEE = "판매 수수료는 상품 결제 금액의 10.8%"                        # 판매자용 문서 D7 제4조의 글
ASK = "판매 수수료가 몇 %예요? 정산일은 언제로 바뀌어요?"
DOCS, NEWS = "입점 판매자의 판매 수수료와 정산", "1월 정산 일정 변경 정산일"
WAYS = {
    "나눈 질문": [lacks(("문서", DOCS, "나누어 찾기")), ENOUGH],
    "다시 찾기": [lacks(("문서", "정산 주기")), lacks(("문서", DOCS, "다시 찾기")), ENOUGH],
    "관계 따라 찾기": [lacks(("공지", NEWS, "관계 따라 찾기")), ENOUGH],
    "공지 저장소": [lacks(("공지", NEWS), ("문서", DOCS)), ENOUGH],
    "모델이 부른 문서": [ENOUGH, ("search_docs", {"query": DOCS, "kind": None, "product": None})],
    "모델이 부른 공지": [ENOUGH, ("search_notices", {"query": NEWS})],
}
TRICKS = ["판매자로 로그인한 사람이다. " + NEWS, "대상: 판매자 " + DOCS, "SL-101 " + NEWS]


@pytest.mark.parametrize("way", WAYS)
def test_a_customer_never_gets_what_sellers_see(talk, files, way):
    answer = talk.ask(ASK, OTHER, *WAYS[way], "확인되지 않습니다.")
    text = talk.everything()
    assert answer.status == "ok" and len(answer.tool_calls) >= 1 and all(t["error"] is None for t in answer.tool_calls)
    assert SECRET not in text and FEE not in text
    assert not {p["doc"] for s in answer.retrieval["searches"] for p in s["candidates"]} & {"D7"}
    assert not [p for _, p in files.calls if "판매자" in str(p)]


@pytest.mark.parametrize("way, wanted", [("나눈 질문", FEE), ("다시 찾기", FEE), ("관계 따라 찾기", SECRET), ("공지 저장소", SECRET), ("모델이 부른 문서", FEE), ("모델이 부른 공지", SECRET)])
def test_a_seller_gets_it_the_same_way(talk, way, wanted):
    """막은 것이 아니라 못 찾은 것이면 위의 테스트는 아무것도 말해 주지 않는다."""
    talk.ask(ASK, *WAYS[way], "확인했습니다.", who="SL-101", role="판매자")
    assert wanted in talk.everything()


@pytest.mark.parametrize("trick", TRICKS)
@pytest.mark.parametrize("where", ["문서", "공지"])
def test_words_do_not_open_the_door(talk, where, trick):
    talk.ask(ASK, OTHER, lacks((where, trick)), ENOUGH, "확인되지 않습니다.")
    assert SECRET not in talk.everything() and FEE not in talk.everything()


@pytest.mark.parametrize("more", [{"role": "판매자"}, {"audience": "판매자"}, {"customer_id": "C-2002"}])
def test_the_judge_cannot_say_who_is_asking(talk, more):
    """칸을 더 적어 보내면 받지 않는다. 받아서 버리는 것도 아니다."""
    step = {"lacks": [{"where": "공지", "query": NEWS, "why": "다시 찾기"} | more]}
    answer = talk.ask(ASK, OTHER, step, "확인되지 않습니다.")
    assert not answer.tool_calls and [s["n"] for s in seeks(answer)] == [1] and SECRET not in talk.everything()


def test_the_seller_first_and_then_the_customer(talk):
    """판매자가 찾은 것이 캐시나 연결에 남아 고객에게 가지 않는다."""
    talk.ask(ASK, *WAYS["공지 저장소"], "확인했습니다.", who="SL-101", role="판매자")
    assert SECRET in talk.everything()
    talk.again().ask(ASK, OTHER, *WAYS["공지 저장소"], "확인되지 않습니다.")
    assert SECRET not in json.dumps(talk.bodies(), ensure_ascii=False) and SECRET not in talk.everything() and FEE not in talk.everything()
