"""저장소 견주기(약속 16-6)."""
import pytest

from rag.stores import stores

CHROMA = {"kind": "chroma", "space": "cosine", "ef_search": 10}
FOUR = [("D2 제8조", 0.9), ("D2 제9조", 0.8), ("D2 제10조", 0.7), ("D2 제11조", 0.6)]


def cells(text: str, name: str) -> list[str]:
    line = next(x for x in text.splitlines() if x.startswith(f"| {name}"))
    return [c.strip() for c in line.strip("|").split("|")]


@pytest.fixture(autouse=True)
def three(monkeypatch, folders):
    """개발용 둘(s013, s015)과 확인용 하나(s062)만 든 평가셋."""
    import config
    lines = (config.HERE / "evals" / "search-v1.jsonl").read_text(encoding="utf-8").splitlines()
    few = folders / "three.jsonl"
    few.write_text("\n".join(line for line in lines if any(f'"{id}"' in line for id in ("s013", "s015", "s062"))) + "\n", encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", few)


def test_missed_pieces_are_counted(write_search):
    exact = write_search({"s013": FOUR, "s015": FOUR, "s062": FOUR})
    other = write_search({"s013": FOUR, "s015": [*FOUR[:3], ("D2 제12조", 0.5)], "s062": [*FOUR[:2], ("D2 제12조", 0.5), ("D2 제13조", 0.4)]}, store=CHROMA)
    text = stores([exact, other])
    assert "12/12" in cells(text, "numpy")[1] and "9/12" in cells(text, "chroma")[1]
    assert "s015" in text and "s013" not in text and "s062" not in text                  # 확인용은 수로만 알린다


def test_a_tie_is_not_a_miss(write_search):
    exact = write_search({"s013": FOUR, "s015": FOUR, "s062": FOUR})
    tie = [*FOUR[:3], ("D2 제12조", 0.6)]                                                  # 넷째와 점수가 같은 다른 조각
    text = stores([exact, write_search({"s013": tie, "s015": tie, "s062": tie}, store=CHROMA)])
    assert "12/12" in cells(text, "chroma")[1]


def test_other_distance_shows_in_the_scores(write_search):
    exact = write_search({"s013": FOUR, "s015": FOUR, "s062": FOUR})
    l2 = [(id, round(2 * s - 1, 4)) for id, s in FOUR]                                    # 제곱 L2를 1에서 뺀 값. 순위는 같다
    text = stores([exact, write_search({"s013": l2, "s015": FOUR, "s062": FOUR}, store=CHROMA)])
    assert cells(text, "numpy")[2] == "0" and cells(text, "chroma")[2] == "4"


def test_only_the_store_may_differ(write_search):
    exact = write_search({id: FOUR for id in ("s013", "s015", "s062")})
    chroma = lambda **more: write_search({id: FOUR for id in ("s013", "s015", "s062")}, store=CHROMA, **more)
    for more in ({"version": "ffffffffffff"}, {"k": 5}, {"embedding": {"provider": "fake", "model": "two"}}):
        with pytest.raises(ValueError):
            stores([exact, chroma(**more)])
    with pytest.raises(ValueError):
        stores([chroma(), exact])                                                        # 첫 기록이 전수 검색이 아니다
