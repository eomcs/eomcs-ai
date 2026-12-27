"""rag-v2와 rag-v3의 색인, 기준 글의 판(약속 13-2, 13-3, 13-7, 13-8)."""
import pytest


def test_rag_v1_is_still_the_same(embedder):
    from rag import index, split
    docs = index.docs_for("rag-v1")
    recipe = index.recipe_of(docs, embedder)
    assert "text_edition" not in recipe and set(recipe["docs"]) == {"D1", "D2", "D3", "D4", "D5", "D6", "D8"}
    assert all(set(d) == {"sha", "title", "audience", "status"} for d in recipe["docs"].values())
    assert recipe["splitter"] == split.SPLITTER


def test_both_indexes_hold_the_same_customer_docs():
    from rag import index
    ids = {name: {d.id for d in index.docs_for(name)} for name in ("rag-v2", "rag-v3")}
    assert ids["rag-v2"] == ids["rag-v3"] and len(ids["rag-v2"]) == 97
    assert not ids["rag-v3"] & {"D7", "F06", "N31"} and not any(i.startswith("S") for i in ids["rag-v3"])
    with pytest.raises(ValueError):
        index.docs_for("rag-v99")


def test_audience_written_in_the_clean_file_is_ignored(prepared):
    from rag import index
    prepared(S01={"audience": "고객"}, F06={"audience": "고객"})
    assert not {"S01", "F06"} & {d.id for d in index.docs_for("rag-v3")}


def test_only_the_text_differs(some, embedder, prepared):
    from rag import index
    prepared()
    raw, clean = (index.build(name, some, embedder) for name in ("rag-v2", "rag-v3"))
    assert (raw.recipe["text_edition"], clean.recipe["text_edition"]) == ("raw", "clean-v1") and raw.version != clean.version
    assert raw.recipe["splitter"] == clean.recipe["splitter"] and raw.recipe["embedding"] == clean.recipe["embedding"]
    handbook = lambda i: [(c.id, c.text) for c in i.chunks if c.doc.startswith("D")]
    assert handbook(raw) == handbook(clean)
    said = {c.id: c.text for c in clean.chunks}
    assert said["P12 [표 1] 다림질"] == "[표 1] 세탁 방법\n항목: 다림질 · 방법: 150℃ 이하, 천을 덧대고 스팀"


def test_handbook_chunks_are_those_of_rag_v1(some, embedder):
    from rag import index
    handbook = [d for d in some if d.id.startswith("D")]
    old, new = index.build("rag-v1", handbook, embedder), index.build("rag-v2", handbook, embedder)
    assert [(c.id, c.where, c.text) for c in old.chunks] == [(c.id, c.where, c.text) for c in new.chunks]


def test_one_letter_makes_another_version(some, embedder, prepared, records):
    from rag import index
    prepared()
    before = index.version_of(index.recipe_of(some, embedder, "rag-v3"))
    prepared(P27={"text": records["P27"]["text"].replace("6개월", "7개월", 1)})
    assert index.version_of(index.recipe_of(some, embedder, "rag-v3")) != before


def test_missing_or_stale_clean_text_stops(some, embedder, prepared):
    from rag import index
    with pytest.raises(FileNotFoundError):
        index.build("rag-v3", some, embedder)
    prepared(P27=None)
    with pytest.raises(ValueError, match="P27"):
        index.build("rag-v3", some, embedder)
    prepared(P29={"ver": "000000"})
    with pytest.raises(ValueError, match="P29"):
        index.build("rag-v3", some, embedder)


def test_pieces_point_into_the_edition_they_were_cut_from(some, embedder, prepared):
    from rag import index
    from rag.evidence import Library, marks
    from rag.search import VectorSearch
    from rag.target import stages
    prepared()
    search = VectorSearch(index.build("rag-v3", some, embedder), embedder)
    assert search.settings()["text_edition"] == "clean-v1"
    library = Library.of_run(search.settings())
    hits = search.search("하자 종류: 봉제선 터짐 · 보증 기간: 6개월 · 처리: 무상 수리", 10).hits
    pieces = stages(hits, 3, library)["candidates"]
    assert pieces[0]["id"] == "P27 [표 1] 봉제선 터짐" and pieces[0]["base"]
    assert library.quote("P27", pieces[0]["span"]) == "하자 종류: 봉제선 터짐 · 보증 기간: 6개월 · 처리: 무상 수리"
    unit = "P27@99a942 표1 봉제선 터짐"
    assert marks([unit], pieces, library)[0] == [unit]
    assert marks([unit], pieces, Library.load()) is None        # 다른 기준 글에 대면 못 찾음이 아니라 판정할 수 없음이다


@pytest.mark.parametrize("name", ["rag-v1", "rag-v2"])
def test_fake_targets_keep_their_own_name(name):
    from targets import make_target
    target = make_target(name, fake=True)
    assert target.name == name and target.settings()["version"] == name and target.settings()["retrieval"]["index"] == name


def test_posted_notice_is_shown_as_in_force(some, embedder, prepared):
    from rag import index
    from rag.prompt import material
    from rag.search import VectorSearch
    prepared()
    search = VectorSearch(index.build("rag-v3", some, embedder), embedder)
    status = {h.chunk.doc: material([h]).split('상태="')[1].split('"')[0] for h in search.search("요금과 회비, 쿠폰, 보증", 400).hits}
    assert status["N19"] == status["P27"] == status["D4"] == "시행 중"
    assert status["E11"] == "종료" and status["D5"].startswith("폐지")
