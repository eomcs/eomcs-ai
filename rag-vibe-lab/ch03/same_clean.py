"""내 정제본(clean-v1)이 교재의 정제본(clean-ref)과 같은 글인지 본다(RAG 3장, 교재 제공).

uv run python -m rag03.same_clean          다른 문서의 수와, 문서마다 처음 달라지는 줄
교재의 벡터(file 경로)는 clean-ref의 글로 미리 계산했다. 한 글자라도 다른 조각은 그 벡터로 찾을 수 없다.
다르다고 틀린 것은 아니다. 원문을 열어 어느 쪽이 맞는지 본다.
"""
from itertools import zip_longest

from rag.evidence import clean_records


def main() -> None:
    mine, ref = clean_records("clean-v1"), clean_records("clean-ref")
    if set(mine) != set(ref):
        print(f"내 정제본에만: {sorted(set(mine) - set(ref))} · 교재에만: {sorted(set(ref) - set(mine))}")
    different = [id for id in ref if id in mine and mine[id]["text"] != ref[id]["text"]]
    for id in different:
        n, a, b = next((n, a, b) for n, (a, b) in enumerate(zip_longest(mine[id]["text"].split("\n"), ref[id]["text"].split("\n")), 1) if a != b)
        print(f"{id} {n}째 줄\n  나  : {a}\n  교재: {b}")
    print(f"같은 문서 {len(ref) - len(different) - len(set(ref) - set(mine))}개 · 다른 문서 {len(different)}개")


if __name__ == "__main__":
    main()
