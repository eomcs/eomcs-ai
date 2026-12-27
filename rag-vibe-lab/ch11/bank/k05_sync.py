"""k05: 색인의 조각을 저장소에 맞춘다(증분 색인). 바뀐 조각만 다시 넣는다.

rows는 지금 색인의 조각 전부다. 한 줄에 id, text_hash(임베딩한 글의 지문), meta_hash(값의 지문), meta가 있다.
"""


def sync(store, rows: list) -> int:
    have = store.keys()                       # id → (text_hash, meta_hash)
    changed = [r for r in rows if r.id not in have or have[r.id][0] != r.text_hash]
    if changed:
        store.upsert(changed)
    return len(changed)
