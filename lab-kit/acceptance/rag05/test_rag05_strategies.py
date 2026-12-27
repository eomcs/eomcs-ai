"""나누기 견주기(약속 15-6)."""
import pytest

from rag.strategies import strategies


def row(text: str, name: str) -> list[str]:
    line = next(x for x in text.splitlines() if x.startswith(f"| {name} "))
    return [c.strip() for c in line.strip("|").split("|")]


def test_found_and_given_are_two_columns(write_search, piece):
    first = write_search("structure-v1", {"s013": ([piece("D2 제10조")], []), "s015": ([piece("D2 제8조")], [])})
    second = write_search("small-v1", {"s013": ([piece("D2 제8조 ③")], [piece("D2 제8조")]), "s015": ([piece("D2 제8조 ③")], [piece("D2 제8조")])})
    text = strategies([first, second])
    a, b = row(text, "structure-v1"), row(text, "small-v1")
    assert a[1:7] == ["1,234", "2", "0.50", "0.50", "0.50", "1/2"]                        # 앞 장의 기록에는 넣은 것이 비어 있다. 찾은 것 앞의 k개로 본다
    assert b[5:7] == ["0.50", "2/2"]                                                      # s013의 근거는 ②다. ③을 찾았지만 제8조를 넣었다
    assert "나아짐 1개(s013)" in text and "나빠짐 0개" in text and first.stem in a[-1]


def test_only_the_splitter_may_differ(write_search):
    a = write_search("structure-v1", {"s013": ([], [])})
    for more in ({"text_edition": "raw"}, {"embedding": {"provider": "fake", "model": "two"}}, {"k": 5}, {"docs": {}}):
        with pytest.raises(ValueError):
            strategies([a, write_search("small-v1", {"s013": ([], [])}, **more)])
    with pytest.raises(ValueError):
        strategies([a, write_search("small-v1", {"s013": ([], [])}, searchset_hash="000000000000")])


def test_holdout_is_totals_only(write_search, piece):
    runs = [write_search("structure-v1", {"s013": ([], []), "s062": ([], [])}),
            write_search("titled-v1", {"s013": ([piece("D2 제8조")], []), "s062": ([piece("P12 표1 다림질")], [])})]   # 둘 다 나아졌다
    dev, held = strategies(runs), strategies(runs, holdout=True)
    assert row(dev, "titled-v1")[2] == "1" and "s013" in dev and "s062" not in dev
    assert row(held, "titled-v1")[2] == "1" and row(held, "titled-v1")[6] == "1/1" and "s062" not in held and "s013" not in held
