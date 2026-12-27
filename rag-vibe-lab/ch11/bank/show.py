"""문제 은행의 증상을 눈으로 본다. 무엇을 넣었고 무엇이 나왔는지만 보인다. 까닭은 말하지 않는다.

uv run python rag11/bank/show.py k01
"""
import importlib
import sys
import uuid
from datetime import date
from pathlib import Path

import numpy as np

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).parents[2])]
import stand_in as s


def bug(name: str):
    return importlib.import_module(name)


def k01():
    q = "반품 기한이 며칠이에요?"
    e = s.TableEmbedder({("query", q): s.unit(0, 1, 0), ("document", q): s.unit(1, 0, 0)}, "qwen3-0.6b")
    got = bug("k01_search").search(e, np.stack([s.unit(1, 0, .1), s.unit(0, 1, .1)]), ["F02 Q01 (질문만 비슷한 글)", "D2 제8조 ② (답이 있는 글)"], q, 2)
    print("찾은 차례:", *got, sep="\n  ")
    print("임베딩 호출 기록:", e.calls)


def k02():
    q = "반품 기한이 며칠이에요?"
    make = s.maker({"bge-m3": {("query", q): s.unit(0, 1)}, "qwen3-0.6b": {("query", q): s.unit(1, 0)}}, "qwen3-0.6b")
    opened = bug("k02_open").Opened({"embedding": {"model": "bge-m3", "normalize": True}}, np.stack([s.unit(1, .1), s.unit(.1, 1)]),
                                    ["P19 보관 방법 (상관없는 글)", "D2 제8조 ② (답이 있는 글)"], make)
    print("찾은 차례:", *opened.search(q, 2), sep="\n  ")
    print("색인의 재료:", opened.recipe)
    print("질문을 임베딩한 모델:", opened.embedder.settings())


def k03():
    import chromadb
    m, name = bug("k03_chroma"), f"k03-{uuid.uuid4().hex[:8]}"
    c = m.open_collection(chromadb.EphemeralClient(), name)
    c.add(ids=["x", "y"], embeddings=[[1.0, 0.0], [0.6, 0.8]])
    print("이 코드의 점수:   ", m.similar(c, [0.8, 0.6], 2))
    print("전수 검색의 점수: ", [("y", 0.96), ("x", 0.8)])


def k04():
    a, b = ("D2", (100, 180)), ("D4", (0, 50))
    m = bug("k04_recall")
    print("근거 둘 가운데 하나만, 겹친 조각 둘에:", m.recall_at([[a], [b]], [{"doc": "D2", "span": [80, 200]}, {"doc": "D2", "span": [90, 260]}], 2))
    print("근거 하나가 조각 둘에 나뉘어:        ", m.recall_at([[a]], [{"doc": "D2", "span": [60, 140]}, {"doc": "D2", "span": [130, 220]}], 2))


def k05():
    m = bug("k05_sync")
    store = s.DictStore(s.Row("F02 Q07", "t1", "m1"), s.Row("F02 Q07-2", "t2", "m1"))
    print("짧게 고친 문서: 다시 넣은 조각", m.sync(store, [s.Row("F02 Q07", "t3", "m1")]), "· 저장소에 있는 것", sorted(store.rows))
    store = s.DictStore(s.Row("D4 제1조", "t1", "고객", {"audience": "고객"}))
    print("판매자용으로 좁힌 문서: 다시 넣은 조각", m.sync(store, [s.Row("D4 제1조", "t1", "판매자", {"audience": "판매자"})]), "· 저장소의 값", store.rows["D4 제1조"].meta)


def k06():
    docs = {"N34": {"date": "2026-12-09"}, "N40": {"date": "2026-12-15"}, "D1": {"date": ""}}
    print("오늘 2026-12-09:", bug("k06_posted").posted_by(docs, date(2026, 12, 9)))
    print("오늘 2026-12-18:", bug("k06_posted").posted_by(docs, date(2026, 12, 18)))
    print("등록부의 날짜:", {k: v["date"] for k, v in docs.items()})


def k07():
    h = bug("k07_hybrid").Hybrid(s.WhereStore(), s.CHUNKS)
    print("고객이 '판매 수수료'를 물음:", h.search("판매 수수료", 5, session=s.who()))
    print("문서의 대상:", {c["id"]: c["audience"] for c in s.CHUNKS})


def k08():
    inner = s.ScopedSearch()
    c = bug("k08_cache").CachedSearch(inner)
    print("판매자가 먼저:", c.search("수수료", 5, session=s.who("판매자")))
    print("고객이 다음에:", c.search("수수료", 5, session=s.who()))
    print("검색을 부른 횟수:", inner.calls)


def k09():
    pool = [{"id": "D2 제8조 ②", "text": "단순 변심 반품은 14일째까지 신청한다."}, {"id": "D3 제4조 ②", "text": s.LONG_RULE}]
    print("'이벤트 적립금도 돌려받아요?':", *bug("k09_rerank").rerank(s.Reranker(), "이벤트 적립금도 돌려받아요?", pool, 1))
    print("조각의 글자 수:", {p["id"]: len(p["text"]) for p in pool})
    print("D3 제4조 ②의 끝:", s.LONG_RULE[-22:])


def k10():
    m = bug("k10_cite")
    material, numbers = m.ground(s.HITS, best_last=True)
    print(material)
    print("답: '강원은 하루이틀 늦습니다[1].' → 각주", m.cited("강원은 하루이틀 늦습니다[1].", numbers))
    print("번호표:", numbers)


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else ""
    if name not in (cards := [f"k{n:02d}" for n in range(1, 11)]):
        raise SystemExit(f"카드를 고른다: {' '.join(cards)}")
    globals()[name]()
