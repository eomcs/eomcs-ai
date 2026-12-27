"""두 검색 실행 견주기(약속 13-9)."""
import json
import runpy
import sys

import pytest

DOCS = {"P27": "99a94294ca0d", "P29": "9ba350000000"}


@pytest.fixture
def runs(prepared, write_search):
    """개발용 s065는 나아지고 s067은 나빠지는 두 실행. 확인용 s062도 들어 있다."""
    from rag.evidence import Library, locate, print_of
    prepared()

    def piece(library, doc: str, loc: str, rank: int = 1) -> dict:
        source = library.sources[doc]
        return {"rank": rank, "id": f"{doc} {loc}", "doc": doc, "ver": source.ver, "where": loc, "span": list(locate(source.text, loc)),
                "score": 0.5, "base": print_of(source.text)}
    raw, clean = Library.load(), Library.load(edition="clean-v1")
    empty = {"s062": []}
    a = write_search("rag-v2", {"s065": [], "s067": [piece(raw, "P29", "표1 방수 막 손상")]} | empty, edition="raw", docs=DOCS)
    b = write_search("rag-v3", {"s065": [piece(clean, "P27", "표1 봉제선 터짐")], "s067": []} | empty, edition="clean-v1", docs=DOCS)
    return a, b


def section(text: str, name: str) -> str:
    return text.split(f"### {name}")[1].split("###")[0]


def test_moved_cases(runs):
    from rag.compare import compare
    text = compare(*runs)
    assert "다른 것: 기준 글\n" in text and "⚠️" not in text
    assert "| 모두 | 2 | 0.50 → 0.50 |" in text and "| 규정집 | 0 |" in text
    assert "s065" in section(text, "나아짐") and "s067" in section(text, "나빠짐")


def test_holdout_shows_only_totals(runs):
    from rag.compare import compare, shown
    assert "s062" not in compare(*runs)
    text = compare(*runs, holdout=True)
    assert "| 모두 | 1 |" in text and "s062" not in text and "다림질" not in text
    with pytest.raises(ValueError):
        shown(*runs, "s062")


def test_shown_prints_the_text_of_each_edition(runs):
    from rag.compare import shown
    assert "하자 종류: 봉제선 터짐 · 보증 기간: 6개월" in shown(*runs, "s065")


def test_two_differences_are_a_warning(runs, write_search):
    from rag.compare import compare, differences
    first = write_search("rag-v1", {"s065": []}, edition=None, docs={"D2": "c2f261f46ab5"})
    text = compare(first, runs[1])
    assert "문서" in text.split("다른 것: ")[1].split("\n")[0] and "기준 글" in text and "⚠️" in text
    base = {"docs": {}, "k": 3, "candidates": 10, "embedding": {}}
    assert differences(base, base | {"text_edition": "raw"}) == []       # 판을 적지 않은 기록의 기준 글은 raw다
    assert differences(base, base | {"k": 5}) == ["k"]


def test_different_questions_cannot_be_compared(runs, write_search):
    from rag.compare import compare
    other = write_search("rag-v3", {"s065": []}, edition="clean-v1", docs=DOCS, searchset_hash="ffffffffffff")
    with pytest.raises(ValueError):
        compare(runs[0], other)


def test_text_changed_after_the_run_is_not_counted(runs, prepared, records):
    """정제본을 다시 만들어 글이 달라졌으면 옛 위치로 판정하지 않는다."""
    from rag.compare import compare
    prepared(P27={"text": "앞에 한 줄이 늘었다.\n\n" + records["P27"]["text"]})
    text = compare(*runs)
    assert "| 모두 | 1 |" in text and "1개를 뺐다" in text


def test_person_reads_the_text_the_model_got(prepared, records, docs, folders, monkeypatch, capsys):
    """충실도를 매기는 사람에게는 그 실행이 넣은 글(정제본)을 보여 준다. 정제본이 바뀌었으면 엉뚱한 글을 보여 주지 않는다."""
    import config
    from evalset import data_hash, file_hash, load_version
    from rag.evidence import Library
    prepared()
    [case] = [c for c in load_version("v2") if c.id == "r06"]
    row = "하자 종류: 밑창 분리·접착 불량 · 보증 기간: 6개월 · 처리: 무상 수리"
    start, library = records["P27"]["text"].index(row), Library.load(edition="clean-v1")
    piece = {"id": "P27 [표 1] 밑창 분리·접착 불량", "doc": "P27", "ver": docs["P27"].sha[:6], "where": "[표 1] 밑창 분리·접착 불량",
             "span": [start, start + len(row)], "base": library.sources["P27"].base}
    found = {"index": "rag-v3", "version": "0123456789ab", "text_edition": "clean-v1", "docs": {"P27": piece["ver"]}, "k": 3, "candidates": 10}
    lines = [{"type": "meta", "run_id": "20270125-101010-ab12-rag-v3-v2", "target": "rag-v3", "settings": {"retrieval": found},
              "evalset_version": "v2", "evalset_hash": file_hash(config.EVALSET_V2_PATH), "data_hash": data_hash(), "cases": ["r06"], "repeats": 1},
             {"type": "answer", "case": "r06", "attempt": 1, "input_hash": case.input_hash(), "status": "ok", "text": "무상 수리됩니다.",
              "tool_calls": [], "retrieval": {"candidates": [piece], "context": [piece], "dropped": [], "citations": []}}, {"type": "end"}]
    config.RUNS_DIR.mkdir()
    path = config.RUNS_DIR / "20270125-101010-ab12-rag-v3-v2.jsonl"
    path.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
    monkeypatch.setattr(config, "FAITHFUL_DIR", folders / "faithful")
    monkeypatch.setattr("sys.argv", ["rag.faithful", str(path), "--by", "채점자"])
    monkeypatch.setattr("builtins.input", lambda *_: "q")

    def shown() -> str:
        sys.modules.pop("rag.faithful", None)
        runpy.run_module("rag.faithful", run_name="__main__")
        return capsys.readouterr().out
    assert row in shown()
    prepared(P27={"text": "머리글이 늘었다.\n\n" + records["P27"]["text"]})
    assert "보증 기간" not in shown()
