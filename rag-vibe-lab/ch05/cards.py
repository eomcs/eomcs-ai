"""조각 카드(RAG 5장, 교재 제공). 규정 한 조항과 FAQ 하나를 사람이 나눠 보고, 고정 길이로 자른 카드 한 장만 보고 답해 본다.

uv run python -m rag05.cards            두 글의 전체. 인쇄해 직접 나눈다
uv run python -m rag05.cards --mixed    60글자씩 잘라 섞은 카드
uv run python -m rag05.cards --answer   카드마다 어디서 온 글인지
"""
import argparse
import random

from rag.evidence import Library, locate

PLACES = [("D2", "제8조"), ("F02", "Q04")]
SIZE = 60
QUESTIONS = ["단순 변심이면 며칠째 되는 날까지 반품을 신청하나요?", "그 날은 언제를 1일째로 세나요?",
             "하루플러스 회원은 반품 배송비를 몇 번까지 내지 않나요?", "불량 상품의 반품은 며칠째까지인가요?"]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mixed", action="store_true")
    parser.add_argument("--answer", action="store_true")
    args = parser.parse_args()
    library, cards = Library.load(edition="clean-ref"), []
    for doc, where in PLACES:
        source = library.sources[doc]
        start, end = locate(source.text, where)
        text = source.text[start:end]
        if not (args.mixed or args.answer):
            print(f"── {source.title} {where} · {len(text)}글자\n{text}\n")
        cards += [(f"{doc} {where}", i // SIZE + 1, text[i:i + SIZE]) for i in range(0, len(text), SIZE)]
    random.Random(5).shuffle(cards)
    for n, (place, order, text) in enumerate(cards, 1):
        if args.answer:
            print(f"카드 {n}: {place}의 {order}번째")
        elif args.mixed:
            print(f"[카드 {n}] {' '.join(text.split())}")
    if args.mixed:
        print("\n카드 한 장만 보고 답할 수 있나? 답할 수 있으면 카드의 번호를 적는다")
        for n, q in enumerate(QUESTIONS, 1):
            print(f"{n}. {q}")


if __name__ == "__main__":
    main()
