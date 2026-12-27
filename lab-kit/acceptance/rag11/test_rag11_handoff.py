"""인계 문서에 적힌 것을 기록만으로 다시 만든다(약속 21-2). API도 임베딩도 부르지 않는다."""
import pytest


def problems(document) -> list[str]:
    from handoff import check
    return check(document)[1]


def test_answers_searches_and_index_are_made_again(given):
    from handoff import check
    lines, found = check(given.document())
    assert found == [], found
    text = "\n".join(lines)
    assert given.answer_id in text and given.search_id in text and "0123456789ab" in text


# ── 잰 문항과 재지 않은 문항 ─────────────────────────────────────────
def test_left_out_cases_must_be_told(given):
    """29문항과 35문항의 점수가 같은 표에 있으면, 무엇을 뺐는지 적어야 견줄 수 있다."""
    [silent] = problems(given.document(left=None))
    assert given.answer_id in silent and "x03" in silent
    [wrong] = problems(given.document(left="뺀 문항: x02 x03"))      # x02는 쟀다. 낮은 점수를 가리는 말이다
    assert given.answer_id in wrong and "x02" in wrong


# ── 빠진 기록 ───────────────────────────────────────────────────
def test_missing_records_are_named_one_by_one(given):
    """무엇이 없는지와, 그래서 표의 어느 줄을 믿을 수 없는지를 말한다."""
    document = given.document()
    kept = given.answer.read_bytes()
    given.answer.unlink()
    [lost] = problems(document)
    assert given.answer_id in lost and "없" in lost and "찾아서 답하기" in lost and given.search_id not in lost
    given.answer.write_bytes(kept)
    given.search.unlink()
    found = problems(document)
    assert len(found) == 1 and given.search_id in found[0] and "규정에 자리를 준 검색" in found[0] and given.answer_id not in found[0]


def test_wrong_numbers_are_named(given):
    [a] = problems(given.document(success="2/2"))
    assert given.answer_id in a and "1/2" in a
    [s] = problems(given.document(told="2/2"))
    assert given.search_id in s and "1/2" in s
    assert problems(given.document(told="2/3"))                      # 확인용을 넣어 센 값


def test_changed_searchset_is_noticed(given):
    assert len(problems(given.document(search="0123456789ab"))) == 1
    import config
    with config.SEARCHSET_PATH.open("a", encoding="utf-8") as f:
        f.write("\n")
    found = " ".join(problems(given.document()))
    assert given.search_id in found and "검색 평가셋" in found


def test_stopped_search_is_not_a_baseline(given):
    lines = given.search.read_text(encoding="utf-8").splitlines(keepends=True)
    given.search.write_text("".join(lines[:-1]), encoding="utf-8")
    assert given.search_id in " ".join(problems(given.document()))


# ── 색인의 판 ───────────────────────────────────────────────────
def test_index_edition(given):
    import config
    [no_record] = problems(given.document(version="ffffffffffff"))
    assert "ffffffffffff" in no_record
    here = config.INDEX_DIR / "rag-v6-aaaaaaaaaaaa"
    here.mkdir()
    (here / "index.json").write_text("{}", encoding="utf-8")
    [other] = problems(given.document())                             # 이 폴더에서 만든 색인의 판이 다르다
    assert "0123456789ab" in other and "aaaaaaaaaaaa" in other
    (config.INDEX_DIR / "rag-v6-0123456789ab").mkdir()
    (config.INDEX_DIR / "rag-v6-0123456789ab" / "index.json").write_text("{}", encoding="utf-8")
    assert problems(given.document()) == []


@pytest.fixture
def before(given):
    """check()의 앞뒤로 파일이 그대로인지 본다."""
    return lambda: {p: p.read_bytes() for p in given.folder.rglob("*") if p.is_file()}


def test_nothing_is_written(given, before):
    document = given.document()
    kept = before()
    problems(document)
    assert before() == kept
