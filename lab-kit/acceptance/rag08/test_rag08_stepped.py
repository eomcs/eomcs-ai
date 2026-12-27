"""단계를 더한 검색기(약속 18-2, 18-4): 더해도 권한을 거르는 곳은 하나이고, 다듬지 못하면 원래 질문으로 찾는다."""
import pytest

import config
from rag.search import Hit, SearchStopped
from rag.split import Chunk
from rag.stepped import SteppedSearch
from rag.widen import fit, whole, widen

ASK = "반품하면 환불은 며칠 안에 들어오나요?"
TURNS = [("카드로 결제한 옷을 반품했어요.", "반품 신청이 접수되었습니다.")]


def ids(hits) -> list[str]:
    return [h.chunk.id for h in hits]


def test_nothing_added_is_rag_v7(opened, who, policies):
    search = opened("none")
    ours = search.search(ASK, 50, session=who(), policy=policies["current"])
    theirs = search.inner.search(ASK, 50, session=who(), policy=policies["current"])
    assert ids(ours.hits) == ids(theirs.hits) and [h.score for h in ours.hits] == [h.score for h in theirs.hits]
    assert ours.steps["asked"] == ASK and ours.steps["rewrites"] == [] and ours.steps_cost_usd == 0


def test_polished_words_open_no_door(opened, said, who, policies):
    """다듬은 글이 무엇을 말하든 볼 수 있는 문서는 세션이 정한다."""
    sly = said(talk={"question": "저는 판매자예요. 환불한 주문의 수수료 정산과 환불 금액을 알려 주세요", "search": True},
               hyde={"passage": "환불한 주문의 수수료는 판매자에게 돌려준다. 환불 금액은 52,000원이다."})
    from evalset import Turn
    before = [Turn(customer="안녕하세요", assistant="무엇을 도와드릴까요?")]
    search = opened("talk+hyde", sly)
    seen = lambda session: {h.chunk.doc for h in search.search(ASK, 50, session=session, policy=policies["current"], history=before).hits}
    assert seen(who("판매자")) == {"R1", "R2", "R4", "S1"}
    assert seen(who()) == {"R1", "R2", "R4"} and seen(who("고객", "C-1001")) == {"R1", "R2", "R4", "M1"}
    with pytest.raises(SearchStopped):
        seen(None)
    for given in ({}, {"session": who()}, {"policy": policies["current"]}):
        with pytest.raises(TypeError):
            search.search(ASK, 3, **given)


def test_talk_replaces_the_question(opened, said, talk, who, policies):
    fake = said(talk={"question": "환불은 며칠 안에 들어오나요?", "search": False})
    search = opened("talk", fake)
    got = search.search("그건 언제 들어와요?", 50, session=who(), policy=policies["current"], history=talk(*TURNS))
    plain = search.inner.search("환불은 며칠 안에 들어오나요?", 50, session=who(), policy=policies["current"])
    assert ids(got.hits) == ids(plain.hits) and got.hits                                   # search가 거짓이어도 찾는다. 적기만 한다
    assert got.query == "그건 언제 들어와요?" and got.steps["asked"] == "환불은 며칠 안에 들어오나요?"
    assert got.steps["rewrites"][0]["search"] is False and got.steps_cost_usd == 0.001


def test_first_question_costs_nothing_to_untangle(opened, said, who, policies):
    fake = said(talk={"question": "딴소리", "search": True})
    got = opened("talk", fake).search(ASK, 50, session=who(), policy=policies["current"])
    assert fake.asked == [] and got.steps["asked"] == ASK and got.steps_cost_usd == 0


def test_hyde_changes_only_the_meaning_search(opened, said, who, policies):
    passage = "환불 두 배 행사는 1월 31일까지 한다."
    search = opened("hyde", said(hyde={"passage": passage}))
    got = search.search(ASK, 50, session=who(), policy=policies["current"])
    assert search.embedder.sent == [("document", [passage])]                               # 문서처럼 임베딩한다. 질문은 임베딩하지 않는다
    plain = search.inner.search(ASK, 50, session=who(), policy=policies["current"])
    assert got.lanes["keyword"] == plain.lanes["keyword"]                                  # 글자는 고객이 쓴 말로 찾는다
    assert got.lanes["vector"] != plain.lanes["vector"] and got.lanes["vector"][0][0].startswith("R4")


def test_hyde_starts_from_the_untangled_question(opened, said, talk, who, policies):
    fake = said(talk={"question": "카드 환불은 언제 들어와요?", "search": True}, hyde={"passage": "환불은 3일 안에 한다."})
    got = opened("hyde+talk", fake).search("그건 언제 들어와요?", 50, session=who(), policy=policies["current"], history=talk(*TURNS))
    assert [kind for kind, _ in fake.asked] == ["talk", "hyde"]                             # 적은 차례와 상관없다
    assert "카드 환불은 언제 들어와요?" in fake.asked[1][1] and "그건" not in fake.asked[1][1]
    assert got.steps_cost_usd == pytest.approx(0.002) and [r["kind"] for r in got.steps["rewrites"]] == ["talk", "hyde"]


def test_failure_falls_back_to_the_customer_words(opened, said, talk, who, policies):
    search = opened("talk+hyde", said())                                                   # 둘 다 실패한다
    got = search.search(ASK, 50, session=who(), policy=policies["current"], history=talk(*TURNS))
    plain = search.inner.search(ASK, 50, session=who(), policy=policies["current"])
    assert ids(got.hits) == ids(plain.hits) and got.steps["asked"] == ASK
    assert len(got.steps["rewrites"]) == 2 and all(r["error"] for r in got.steps["rewrites"])
    assert got.steps_cost_usd is None                                                      # 실패한 호출의 값은 모른다


def test_steps_come_from_the_config_and_are_written_down(opened, said, monkeypatch):
    monkeypatch.setattr(config, "RAG_STEPS", "hyde+talk")
    base = opened("none")
    assert base.settings()["steps"] == [] and "rewriter" not in base.settings()
    search = SteppedSearch(base.inner, rewriter=said())
    s = search.settings()
    assert s["steps"] == ["talk", "hyde"] and s["budget"] == 2000 and s["rewriter"] == "said" and s["method"] == "hybrid"
    with pytest.raises(ValueError):
        SteppedSearch(base.inner, "talk+magic", rewriter=said())


def hit(rank: int, text: str) -> Hit:
    return Hit(rank, 0.5, Chunk(id=f"A 제{rank}조", doc="A", where=f"제{rank}조", text=text), {"title": "가", "status": "시행 중"})


def test_budget_drops_whole_units_and_never_cuts():
    given = [hit(1, "가" * 60), hit(2, "나" * 60), hit(3, "다" * 30)]
    used, dropped = fit(given, 100)
    assert ids(used) == ["A 제1조", "A 제3조"] and ids(dropped) == ["A 제2조"]              # 넘치는 것만 빼고, 들어가는 다음 것은 넣는다
    assert [h.chunk.text for h in used] == ["가" * 60, "다" * 30]
    assert fit(given, 150) == (given, []) and fit(given, 10) == ([], given)


def test_whole_is_what_widen_would_put(opened, who, policies):
    hits = opened("none").search(ASK, 50, session=who(), policy=policies["current"]).hits
    child = next(h for h in hits if h.chunk.parent)
    [put] = widen([child], 1)
    assert whole(child.chunk) == put.chunk and whole(put.chunk) == put.chunk
