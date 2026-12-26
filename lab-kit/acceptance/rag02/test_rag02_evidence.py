"""RAG 2장 인수 테스트: 교재가 준 근거 단위 모듈(약속 파일 12-2)과 이 저장소의 자료가 맞물리는가."""
import pytest

from rag.evidence import Library, covers, marks, parse


@pytest.fixture(scope="module")
def library():
    return Library.load()


@pytest.mark.parametrize("draft, filled, words", [
    ("D2 제8조 ②", "D2@c2f261 제8조 ②", ("14일째", "단순 변심")),
    ("D8 별표2 P-0074", "D8@5b8723 별표2 P-0074", ("06:00~24:00", "소형")),
])
def test_place_in_the_handbook(library, draft, filled, words):
    assert library.fill(draft) == filled
    text = library.quote(parse(filled).doc, library.span(parse(filled)))
    assert all(word in text for word in words) and "30일째" not in text


def test_whole_article_holds_its_paragraphs(library, pieces, unit):
    """조각의 크기가 조항이든 항이든 정답은 바뀌지 않는다."""
    units = [unit("D2 제8조 ②"), unit("D2 제8조 ③")]
    assert marks(units, pieces("D4 제1조", "D2 제8조"), library) == [[], units]
    assert marks(units, pieces("D2 제8조 ③", "D2 제8조 ②"), library) == [[units[1]], [units[0]]]


def test_evidence_split_over_two_pieces(library, pieces, unit):
    [whole] = pieces("D2 제8조")
    start, end = whole["span"]
    halves = [whole | {"span": [start, start + 70]}, whole | {"span": [start + 60, end]}]
    found = marks([unit("D2 제8조")], halves, library)
    assert found == [[], [unit("D2 제8조")]]


def test_later_pieces_do_not_undo_what_was_found(library, pieces, unit):
    """같은 문서의 다른 조항을 함께 찾아도 찾은 것은 찾은 것이다."""
    found = marks([unit("D2 제8조 ③")], pieces("D2 제11조", "D2 제2조", "D2 제8조", "D2 제13조"), library)
    assert found == [[], [], [unit("D2 제8조 ③")], []]
    assert covers("가나다라마", [(3, 5), (0, 2)], (0, 2)) and not covers("가나다라마", [(3, 5), (0, 2)], (0, 5))


def test_another_edition_is_not_a_miss(library, pieces, unit):
    assert marks([unit("D2 제8조 ②")], pieces("D2 제8조", ver="000000"), library) is None
    assert marks(["D2@000000 제8조 ②"], pieces("D2 제8조"), library) is None
    assert marks([unit("D2 제8조 ②")], pieces("D4 제1조"), library) == [[]]


def test_every_unit_is_really_there(library):
    """2판과 검색 평가셋의 근거가 모두 이 저장소의 문서(규정집과 문서 창고)에 있다."""
    from evalset import load_search, load_version
    docs = [c.expected.docs for c in load_version("v2")] + [c.docs for c in load_search()]
    units = {u for d in docs for u in [*(u for group in d.required for u in group), *d.forbidden]}
    assert len(units) > 60
    for u in units:
        start, end = library.span(parse(u))   # 없거나 판이 다르면 LookupError
        assert end > start, u
