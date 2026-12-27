"""저장소의 약속(약속 16-2). 같은 시험을 구현마다 똑같이 돌린다. 구현에 맞춰 조건을 느슨하게 하지 않는다.

pgvector는 선택이다. LAB_PG_URL이 있을 때만 같은 시험이 한 벌 더 돈다.
"""
import os

import numpy as np
import pytest

from rag.split import Chunk
from rag.store import metas_of, open_store

KINDS = ["numpy", "chroma"] + (["pgvector"] if os.environ.get("LAB_PG_URL") else [])


def unit(rows) -> np.ndarray:
    rows = np.asarray(rows, dtype=np.float32)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def chunks(*ids: str) -> list[Chunk]:
    return [Chunk(id, id.split(" ")[0], id.split(" ")[1], f"{id}의 글") for id in ids]


@pytest.fixture(params=KINDS)
def store(request, tmp_path):
    made = open_store(request.param, tmp_path / f"t-{os.getpid()}-{abs(hash(request.node.name)) % 10**8}")
    yield made
    if request.param == "pgvector":
        made.delete(["A", "B", "C", "D"])
    made.close()


@pytest.fixture
def filled(store):
    """A와 B는 고객용, C는 판매자용, D는 대상을 모른다."""
    store.put(chunks("A 1", "A 2", "B 1", "C 1", "D 1"), unit([[1, 0], [3, 1], [1, 1], [1, 3], [0, 1]]),
              [{"doc": "A", "audience": "고객", "status": "시행 중"}, {"doc": "A", "audience": "고객", "status": "시행 중"}, {"doc": "B", "audience": "고객", "status": "폐지"},
               {"doc": "C", "audience": "판매자", "status": "시행 중"}, {"doc": "D", "status": "시행 중"}])
    return store


def ids(found) -> list[str]:
    return [id for id, _ in found]


def test_nearest_first_with_cosine_scores(filled):
    found = filled.search(unit([[1, 0]])[0], 3)
    assert ids(found) == ["A 1", "A 2", "B 1"]
    assert [s for _, s in found] == pytest.approx([1.0, 0.9487, 0.7071], abs=1e-3)      # 점수는 거리가 아니라 코사인 유사도다
    assert len(filled.search(unit([[1, 0]])[0], 50)) == 5 == filled.count()              # 가진 것보다 많이 달라고 해도 된다


def test_empty_store_finds_nothing(store):
    assert store.count() == 0 and store.search(unit([[1, 0]])[0], 3) == []


def test_same_id_is_replaced(filled):
    filled.put(chunks("A 1"), unit([[0, 1]]), [{"doc": "A", "audience": "판매자"}])
    assert filled.count() == 5
    assert ids(filled.search(unit([[1, 0]])[0], 1)) == ["A 2"]
    assert ids(filled.search(unit([[0, 1]])[0], 5, {"audience": ["판매자"]})) == ["A 1", "C 1"]


def test_delete_takes_every_piece_of_the_document(filled):
    filled.delete(["A", "없는 문서"])
    assert filled.count() == 3 and ids(filled.search(unit([[1, 0]])[0], 5)) == ["B 1", "C 1", "D 1"]
    filled.delete([])                                                                    # 지울 것이 없으면 아무것도 지우지 않는다
    assert filled.count() == 3


def test_only_lets_through_what_is_listed(filled):
    find = lambda only: sorted(ids(filled.search(unit([[1, 1]])[0], 5, only)))
    assert find(None) == ["A 1", "A 2", "B 1", "C 1", "D 1"]
    assert find({"audience": ["고객"]}) == ["A 1", "A 2", "B 1"]                          # 대상을 모르는 D는 빠진다
    assert find({"doc": ["A", "D"]}) == ["A 1", "A 2", "D 1"]
    assert find({"audience": ["고객"], "status": ["시행 중"]}) == ["A 1", "A 2"]          # 모두 맞아야 한다
    assert find({"audience": ["관리자"]}) == []


def test_an_empty_list_means_nobody(filled):
    assert filled.search(unit([[1, 1]])[0], 5, {"doc": []}) == []                        # "조건 없음"이 아니다


def test_filter_still_gives_k(store):
    """받을 조각이 드물고 질문에서 멀어도 k개를 채운다. 가까운 것을 찾은 뒤에 거르면 모자란다."""
    rng = np.random.default_rng(6)
    near, far = rng.normal([5] * 8, 0.5, (2000, 8)), rng.normal([-5] * 8, 0.5, (20, 8))
    store.put(chunks(*(f"A {i}" for i in range(2000)), *(f"B {i}" for i in range(20))), unit(np.concatenate([near, far])),
              [{"doc": "A"}] * 2000 + [{"doc": "B"}] * 20)
    found = store.search(unit([[1] * 8])[0], 10, {"doc": ["B"]})
    assert len(found) == 10 and all(id.startswith("B ") for id in ids(found))


def test_many_rows_at_once_and_close_to_exact(store):
    rng = np.random.default_rng(7)
    rows, asks = unit(rng.normal(size=(6000, 16))), unit(rng.normal(size=(40, 16)))
    store.put(chunks(*(f"A {i}" for i in range(6000))), rows, [{"doc": "A"}] * 6000)     # 한 번에 받는 수에 한도가 있는 저장소도 있다
    assert store.count() == 6000
    back = [len(set(ids(store.search(q, 10))) & {f"A {i}" for i in np.argsort(-(rows @ q))[:10]}) for q in asks]
    assert sum(back) / 400 >= 0.9


def test_chroma_keeps_what_was_put(tmp_path):
    first = open_store("chroma", tmp_path / "kept")
    first.put(chunks("A 1", "B 1"), unit([[1, 0], [0, 1]]), [{"doc": "A"}, {"doc": "B"}])
    first.close()
    again = open_store("chroma", tmp_path / "kept")
    assert again.count() == 2 and again.search(unit([[1, 0]])[0], 1) == [("A 1", pytest.approx(1.0, abs=1e-3))]
    assert again.settings()["kind"] == "chroma" and again.settings()["space"] == "cosine"
    again.close()


def test_search_width_is_what_the_config_says(tmp_path, monkeypatch):
    import config
    first = open_store("chroma", tmp_path / "wide")
    first.put(chunks("A 1"), unit([[1, 0]]), [{"doc": "A"}])
    assert first.settings()["ef_search"] == 100
    first.close()
    monkeypatch.setattr(config, "CHROMA_EF", 17)
    again = open_store("chroma", tmp_path / "wide")                                      # 있던 저장소를 열어도 지금의 설정을 따른다
    assert again.settings()["ef_search"] == 17
    again.close()


def test_metas_are_copied_from_the_recipe():
    docs = {"A": {"audience": "고객", "status": "시행 중", "title": "가"}, "B": {"audience": "고객", "status": None, "title": "나"}}
    assert metas_of(chunks("A 1", "B 1"), docs) == [{"doc": "A", "audience": "고객", "status": "시행 중"}, {"doc": "B", "audience": "고객"}]


def test_unknown_store_stops(tmp_path):
    with pytest.raises(ValueError):
        open_store("no-such-store", tmp_path)
