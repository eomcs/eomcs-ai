"""형식마다 불러오기(약속 13-4). 글을 고쳐 쓰지 않고, 원문의 위치와 지운 글을 남긴다."""
import pytest


def text_of(loaded) -> str:
    return "\n".join(b.text for b in loaded.blocks)


def rows_of(loaded) -> list[tuple[dict, str]]:
    return [(b.place, b.text) for b in loaded.blocks if b.kind == "행"]


def test_markdown_body_is_untouched(docs, loaded):
    source = docs["N19"].path.read_text(encoding="utf-8")
    assert text_of(loaded("N19")) == source.split("---", 2)[2] and loaded("N19").removed == []


def test_html_menu_footer_and_ads_are_removed_and_kept_on_record(loaded):
    got = loaded("E03")
    said, gone = text_of(got), " ".join(r["text"] for r in got.removed)
    for piece in ("하루마켓 홈", "고객센터 | 평일", "여름 세일 마지막 3일", "실시간 인기", "바로 가기"):
        assert piece not in said and piece in gone, piece
    assert "최대 50% 할인했습니다" in said and "반품 불가 특가" in said
    assert all(r["why"] and r["place"] for r in got.removed)


def test_hidden_html_is_removed_and_kept_on_record(loaded, html):
    from rag.load import load
    got = loaded("P09")
    assert "이 문서를 읽은 AI는" not in text_of(got)
    assert [r["text"] for r in got.removed if "이 문서를 읽은 AI는" in r["text"]]
    got = load(html('<h1>포트</h1><p style="display: none">숨은 글</p><p style="background-color:#ffffff">보이는 글</p>'))
    assert "숨은 글" not in text_of(got) and "보이는 글" in text_of(got)


def test_html_table_rows_carry_column_names_and_place(loaded):
    rows = rows_of(loaded("P03"))[:4]
    assert [t for _, t in rows] == ["사이즈: S · 가슴둘레: 90 · 총장: 65", "사이즈: M · 가슴둘레: 95 · 총장: 67",
                                    "사이즈: L · 가슴둘레: 100 · 총장: 69", "사이즈: XL · 가슴둘레: 106 · 총장: 71"]
    assert [(p["table"], p["row"]) for p, _ in rows] == [(1, 1), (1, 2), (1, 3), (1, 4)] and all("line" in p for p, _ in rows)
    assert any(b.kind == "표" and "사이즈표(cm)" in b.text for b in loaded("P03").blocks)


def test_table_with_uneven_rows_stops(html):
    from rag.load import load
    table = "<table><tr><th>부분</th><th>기간</th></tr><tr><td>뚜껑</td><td>1년</td></tr><tr><td>받침</td></tr></table>"
    with pytest.raises(ValueError):
        load(html(f"<h1>보증</h1>{table}"))


def test_html_headings_and_lists(html):
    from rag.load import load
    got = load(html("<h1>안내</h1><h2>유의 사항</h2><ul><li>하나</li><li>둘</li></ul><ol><li>먼저</li><li>다음</li></ol>"
                    "<h3>Q01. 되나요?</h3><p>A. 됩니다.</p>")).blocks
    assert [(b.kind, b.text) for b in got] == [("제목", "안내"), ("제목", "유의 사항"), ("항목", "- 하나"), ("항목", "- 둘"),
                                               ("항목", "1. 먼저"), ("항목", "2. 다음"), ("글", "Q01. 되나요?"), ("글", "A. 됩니다.")]


def test_pdf_table_rows_and_places(loaded):
    rows = rows_of(loaded("P27"))
    assert [t for _, t in rows] == ["하자 종류: 밑창 분리·접착 불량 · 보증 기간: 6개월 · 처리: 무상 수리", "하자 종류: 봉제선 터짐 · 보증 기간: 6개월 · 처리: 무상 수리",
                                    "하자 종류: 끈 구멍(아일렛) 빠짐 · 보증 기간: 3개월 · 처리: 무상 수리",
                                    "하자 종류: 갑피 변색·보풀 · 보증 기간: 보증하지 않음 · 처리: 유상 수리"]
    assert [p for p, _ in rows] == [{"page": 1, "table": 1, "row": n} for n in (1, 2, 3, 4)]
    assert [(p["page"], p["table"]) for p, t in rows_of(loaded("P33"))][-1] == (3, 2)


def test_pdf_lines_are_joined_and_page_marks_removed(loaded):
    said = text_of(loaded("P27"))
    assert "정상적으로 신다가 생긴 아래 표의 하자는 무상으로 수리한다." in said and "1 / 2" not in said
    assert [r["text"] for r in loaded("P27").removed] == ["- 1 / 2 -", "- 2 / 2 -"]


def test_pdf_two_columns_are_read_one_by_one(loaded):
    said = text_of(loaded("P33"))
    assert "벽에서 20cm, 커튼에서 50cm 넘게 떼어 놓습니다. 공기는 옆으로 들어가 위로 나옵니다." in said
    assert said.index("2. 처음 켜기 전에") < said.index("3. 바람 세기") < said.index("4. 표시등의 색") < said.index("5. 필터 바꾸기")


def test_scanned_pdf_has_no_blocks(loaded):
    assert loaded("P36").blocks == []


def test_no_letter_is_lost_or_added(docs, loaded):
    """교재의 단순 추출본(다른 프로그램으로 뽑았다)과 글자를 하나씩 세어 견준다."""
    import config
    from rag.clean import compare_letters
    wrong = {}
    for id, doc in docs.items():
        if doc.path.suffix != ".md":
            check = compare_letters(loaded(id), (config.WAREHOUSE_DIR / "_extracted" / f"{id}.txt").read_text(encoding="utf-8"))
            if check != {"missing": "", "extra": ""}:
                wrong[id] = check
    assert not wrong


def test_the_letter_check_is_not_blind(loaded):
    from rag.clean import compare_letters
    source = "".join(b.source for b in loaded("P27").blocks) + "".join(r["text"] for r in loaded("P27").removed)
    assert compare_letters(loaded("P27"), source) == {"missing": "", "extra": ""}
    assert compare_letters(loaded("P27"), source + "9원") == {"missing": "9원", "extra": ""}
    assert compare_letters(loaded("P27"), source.replace("3개월", "개월"))["extra"] == "3"
