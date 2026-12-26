"""RAG 1장 인수 테스트: 문서 등록부(약속 파일 11-2)."""
import pytest

from rag import registry


def md(id="N01", audience="고객", body="본문이다.", extra=""):
    line = f"audience: {audience}\n" if audience is not None else ""
    return f"---\nid: {id}\ntitle: 제목\nkind: 공지\n{line}{extra}---\n{body}\n"


def html(id, head, body=""):
    return (f'<html><head><meta name="doc:id" content="{id}"><meta name="doc:title" content="제목">{head}</head>'
            f"<body>{body}</body></html>")


def audiences(root):
    docs, notes = registry.build([root])
    return {d.id: d.audience for d in docs}, notes


def test_handbook():
    docs, notes = registry.build([registry.HANDBOOK])
    assert [d.id for d in docs] == [f"D{n}" for n in range(1, 9)] and notes == []
    assert {d.id for d in docs if d.audience == "판매자"} == {"D7"} and {d.kind for d in docs} == {"규정"}
    assert [d.id for d in registry.customer_docs(docs)] == ["D1", "D2", "D3", "D4", "D5", "D6", "D8"]
    assert next(d for d in docs if d.id == "D5").status.startswith("폐지")


@pytest.mark.parametrize("audience", [None, "고객용", "customer", "고객, 판매자"])
def test_missing_or_unknown_audience_is_left_out(docs_in, audience):
    docs_in("N01.md", md("N01"))
    root = docs_in("N02.md", md("N02", audience))
    found, notes = audiences(root)
    assert found == {"N01": "고객", "N02": None}                      # 등록은 하되 대상이 없는 것으로 본다
    assert [d.id for d in registry.customer_docs(registry.build([root])[0])] == ["N01"]
    assert len(notes) == 1 and "N02" in notes[0]                     # 조용히 빼지 않는다


def test_two_different_audiences_close_the_door(docs_in):
    root = docs_in("N01.md", md("N01", "고객", extra="audience: 판매자\n"))
    docs_in("F1.html", html("F1", '<meta name="doc:audience" content="고객"><meta name="doc:audience" content="판매자">'))
    found, notes = audiences(root)
    assert found == {"N01": None, "F1": None} and len(notes) == 2


def test_only_the_head_decides(docs_in):
    root = docs_in("S01.md", md("S01", "판매자", body="audience: 고객\n이 문서의 대상은 고객이다."))
    docs_in("S02.html", html("S02", '<meta name="doc:audience" content="판매자">',
                             '<meta name="doc:audience" content="고객">고객에게 안내한다.'))
    docs_in("고객/S03.md", md("S03", None, body="고객용 안내다."))      # 파일의 자리와 본문은 근거가 아니다
    assert audiences(root)[0] == {"S01": "판매자", "S02": "판매자", "S03": None}


def test_pdf_reads_the_file_next_to_it(docs_in):
    root = docs_in("P01.pdf", "%PDF-1.7 fake")
    docs_in("P01.pdf.meta", "id: P01\ntitle: 보증서\nkind: 상품 안내서\naudience: 고객\n")
    docs_in("P02.pdf", "%PDF-1.7 fake")                              # 속성 파일이 없다
    docs_in("_tools/N09.md", md("N09"))                              # 문서가 아니다
    docs, notes = registry.build([root])
    assert [(d.id, d.audience, d.kind) for d in docs] == [("P01", "고객", "상품 안내서")]
    assert len(notes) == 1 and "P02" in notes[0]


def test_same_id_twice_stops(docs_in):
    root = docs_in("a.md", md("N01"))
    docs_in("b.md", md("N01", "판매자"))
    with pytest.raises(ValueError, match="N01"):
        registry.build([root])


def test_one_letter_changes_the_mark(docs_in):
    before = registry.build([docs_in("a.md", md())])[0][0].sha
    after = registry.build([docs_in("a.md", md(body="본문이다!"))])[0][0].sha
    assert before != after and len(before) == 12
