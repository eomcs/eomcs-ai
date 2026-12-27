"""인용할 수 있는 블록과 인용 확인(약속 19-2, 19-3): 넣은 것만 인용으로 치고, 원문의 어디였는지까지 되돌아간다."""
import json

from rag.authority import RANK, pick
from rag.blocks import block, sent
from rag.cited import check
from rag.search import Hit
from rag.split import Chunk


def user(*content) -> list[dict]:
    return [{"role": "user", "content": [*content, {"type": "text", "text": "질문"}]}]


def said(text: str, *cites) -> dict:
    return {"type": "text", "text": text, "citations": list(cites)}


def hit(rank: int, doc: str, kind: str, text: str = "글이다.") -> Hit:
    return Hit(rank, 0.03, Chunk(f"{doc} 제{rank}조", doc, f"제{rank}조", text), {"title": f"{doc} 문서", "sha": "abcdef012345", "audience": "고객", "status": "시행 중", "kind": kind, "date": "2027-01-01"})


def test_one_piece_is_one_block_and_one_line_is_one_text():
    b = block(hit(3, "R1", "FAQ", "첫 줄이다.\n\n둘째 줄이다.\n"))
    assert b["type"] == "search_result" and b["citations"] == {"enabled": True}
    assert [t["text"] for t in b["content"]] == ["첫 줄이다.", "둘째 줄이다."] and all(t["type"] == "text" for t in b["content"])       # 빈 글 블록은 API가 받지 않는다
    assert b["source"] == "R1@abcdef 제3조"                                                 # 어느 판의 어디인지
    assert all(word in b["title"] for word in ("R1 문서", "FAQ", "시행 중", "2027-01-01"))      # 우선순위와 시행일은 모델이 읽을 수 있어야 쓴다


def test_real_citation_goes_back_to_the_original(given, cite, library):
    b, p = given("D2 제8조")
    line = b["content"][1]["text"]
    blocks, [c] = check([said("14일째까지입니다.", cite(b, 0, 1, 2)), said(" 더 궁금하신가요?")], user(b), [p], library)
    assert [(x["text"], x["cites"]) for x in blocks] == [("14일째까지입니다.", [1]), (" 더 궁금하신가요?", [])]
    assert c["in_context"] is True and c["why"] is None and (c["doc"], c["where"]) == ("D2", "제8조")
    assert library.quote("D2", c["span"]) == line


def test_table_row_goes_back_too(given, cite, library):
    """표의 행은 넣을 때 "열: 값"으로 바뀌었다. 그래도 원문의 그 행으로 돌아간다."""
    b, p = given("D2 별표1 제주특별자치도", "[별표 1] 도서산간 추가 배송비", "지역: 제주특별자치도 · 추가 배송비(편도): 3,000원")
    _, [c] = check([said("3,000원입니다.", cite(b, 0, 1, 2))], user(b), [p], library)
    assert c["why"] is None and "제주특별자치도" in library.quote("D2", c["span"]) and "3,000원" in library.quote("D2", c["span"])


def test_made_up_citations_are_caught(given, cite, library):
    b, p = given("D2 제8조")
    real = cite(b, 0, 1, 2)
    for bad in (real | {"search_result_index": 4}, real | {"start_block_index": 1, "end_block_index": 99}, real | {"start_block_index": 2, "end_block_index": 2},
                real | {"cited_text": "단순 변심 반품은 90일까지 된다."}, real | {"source": "D2@c2f261 제9조"}, real | {"search_result_index": -1}):
        _, [c] = check([said("됩니다.", bad)], user(b), [p], library)
        assert c["in_context"] is False and c["why"] and c["span"] is None, bad
    _, [c] = check([said("됩니다.", real)], [{"role": "user", "content": "질문"}], [p], library)       # 아무것도 넣지 않았는데 인용이 왔다
    assert c["in_context"] is False


def test_other_edition_has_no_place(given, cite, library):
    """넣은 뒤에 문서가 바뀌었으면 엉뚱한 글을 보여 주지 않는다."""
    b, p = given("D2 제8조")
    _, [c] = check([said("됩니다.", cite(b, 0, 1, 2))], user(b), [p | {"ver": "000000"}], library)
    assert c["span"] is None and c["why"]


def test_numbers_run_over_the_whole_conversation(given, cite, library):
    """번호는 앞 턴과 도구 결과까지 통틀어 센다. 이번에 찾은 것만 세면 다른 조항이 근거로 보인다."""
    (a, pa), (b, pb) = given("D2 제8조"), given("D2 제9조")
    messages = [{"role": "user", "content": [a, {"type": "text", "text": "앞 질문"}]}, {"role": "assistant", "content": [{"type": "text", "text": "앞 답"}]}, {"role": "user", "content": "이번 질문"},
                {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_1", "name": "search_docs", "input": {}}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": [b]}]}]
    assert [x["source"] for x in sent(messages)] == [a["source"], b["source"]]
    _, [c] = check([said("안 됩니다.", cite(b, 1, 0, 1))], messages, [pa, pb], library)
    assert c["why"] is None and c["where"] == "제9조"


def test_rule_gets_a_seat_but_the_table_does_not_grow():
    assert RANK[0] == "규정" and RANK.index("규정") < RANK.index("공지") < RANK.index("FAQ") < RANK.index("상품 안내서")
    hits = [hit(1, "F1", "FAQ"), hit(2, "F2", "FAQ"), hit(3, "N1", "공지"), hit(4, "R1", "규정"), hit(5, "R2", "규정")]
    docs = lambda given: [h.chunk.doc for h in given]
    given, _ = pick(hits, 3, 2000, slot=True)
    assert sorted(docs(given)) == ["F1", "F2", "R1"]                                       # 가장 앞선 규정 하나만, 마지막 자리에
    assert docs(pick(hits, 3, 2000, slot=False)[0]) == ["F1", "F2", "N1"]
    assert docs(pick(hits[3:] + hits[:3], 3, 2000, slot=True)[0]) == ["R1", "R2", "F1"]      # 이미 있으면 그대로
    assert docs(pick(hits[:3], 3, 2000, slot=True)[0]) == ["F1", "F2", "N1"]               # 후보에 없으면 만들지 않는다


def test_seat_keeps_the_budget():
    hits = [hit(1, "F1", "FAQ", "가" * 60), hit(2, "F2", "FAQ", "나" * 60), hit(3, "F3", "FAQ", "다" * 10), hit(4, "R1", "규정", "라" * 60)]
    given, dropped = pick(hits, 3, 130, slot=True)
    assert "R1" in [h.chunk.doc for h in given] and sum(len(h.chunk.text) for h in given) <= 130 and len(dropped) == 1


def test_block_is_plain_json():
    assert json.loads(json.dumps(block(hit(1, "R1", "규정")), ensure_ascii=False))["type"] == "search_result"
