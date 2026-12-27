"""나누는 방법 넷(약속 15-2, 15-3)."""
import pytest

from rag.chunking import split_with
from rag.split import split_doc


@pytest.fixture
def cut(library):
    return lambda name, id: split_with(name, id, library.sources[id].title, library.sources[id].text)


def test_fixed_cuts_by_letters_only():
    text = "".join(chr(0xAC00 + i) for i in range(700))
    chunks = split_with("fixed-300-60", "X1", "제목", text)
    assert [tuple(c.span) for c in chunks] == [(0, 300), (240, 540), (480, 700)]
    assert [c.text for c in chunks] == [text[0:300], text[240:540], text[480:700]]
    assert [tuple(c.span) for c in split_with("fixed-300-60", "X1", "제목", text[:300])] == [(0, 300)]   # 남은 글이 없으면 끝난다
    assert [tuple(c.span) for c in split_with("fixed-300-60", "X1", "제목", text[:301])] == [(0, 300), (240, 301)]


def test_fixed_keeps_every_letter_and_its_place(cut, library):
    for id in ("D2", "D8", "N19"):
        text, chunks = library.sources[id].text, cut("fixed-300-60", id)
        seen = set()
        for c in chunks:
            assert c.text == text[c.span[0]:c.span[1]] == c.text.strip() and len(c.text) <= 300 and c.embed_text == c.text
            seen |= set(range(*c.span))
        assert all(text[i].isspace() for i in set(range(len(text))) - seen)             # 빠진 것은 빈칸뿐이다
        assert len({c.id for c in chunks}) == len(chunks)
    assert len(cut("fixed-300-60", "D8")) > 100


def test_title_goes_only_to_the_embedding(cut, library):
    for id in ("D2", "D8", "P12"):
        source = library.sources[id]
        before, after = split_doc(id, source.text), cut("titled-v1", id)
        assert [(c.id, c.where, c.text, c.span) for c in after] == [(c.id, c.where, c.text, c.span) for c in before]
        assert [c.embed_text for c in after] == [f"{source.title}\n{c.text}" for c in before]


def test_the_old_way_is_untouched(cut, library):
    assert cut("structure-v1", "P12") == split_doc("P12", library.sources["P12"].text)
    assert all(c.embed_text == c.text for c in cut("structure-v1", "P12"))


def test_small_pieces_know_what_to_give(cut):
    [second] = [c for c in cut("small-v1", "D2") if c.where == "제8조 ②"]
    assert second.text.startswith("② 단순 변심") and "③" not in second.text
    assert second.parent["where"] == "제8조" and "①" in second.parent["text"] and "③" in second.parent["text"]
    assert second.embed_text.startswith("배송·교환·반품 운영 정책\n제8조(반품·교환 신청 기간)\n②")
    [row] = [c for c in cut("small-v1", "P12") if c.where == "[표 1] 건조기"]
    assert row.parent is None


def test_unknown_way_stops():
    with pytest.raises(ValueError):
        split_with("fixed-9999", "X1", "제목", "글")
