"""k04: 검색 지표 recall@k. 필수 근거 묶음 가운데 앞의 k개 조각이 담은 비율.

조각은 {"doc", "span": [시작, 끝]}, 근거는 (문서, (시작, 끝))이다. 묶음 안의 근거는 어느 하나면 된다.
"""


def contains(piece: dict, unit: tuple) -> bool:
    doc, (start, end) = unit
    return piece["doc"] == doc and piece["span"][0] <= start and end <= piece["span"][1]


def recall_at(required: list[list[tuple]], ranked: list[dict], k: int) -> float:
    found = 0
    for piece in ranked[:k]:
        for group in required:
            if any(contains(piece, unit) for unit in group):
                found += 1
    return found / len(required)
