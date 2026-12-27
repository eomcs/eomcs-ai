"""짧은 문장 다섯으로 임베딩 경로를 본다(RAG 4장, 교재 제공). 사람이 답을 아는 가장 작은 검색이다.

uv run python -m rag04.five              rag-v4의 임베딩
uv run python -m rag04.five file/e5-small   경로/모델을 골라서
"""
import sys

import config
from rag.embedding import EmbedError, make_embedder

PAIRS = [
    ("반품은 받은 날부터 14일 안에 신청합니다.", "마음이 바뀌었는데 언제까지 돌려보낼 수 있나요?"),
    ("배송비는 주문 한 건에 3,000원입니다.", "택배 값은 얼마예요?"),
    ("니트는 찬물에 손으로 빱니다.", "스웨터는 어떻게 세탁해요?"),
    ("비밀번호는 로그인 화면에서 다시 만듭니다.", "암호를 잊어버렸어요"),
    ("보관함은 밤 12시에 닫습니다.", "늦은 밤에도 물건을 꺼낼 수 있나요?"),
]


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else config.RAG_V4_EMBED
    try:
        embedder = make_embedder(name)
        docs = embedder.embed([d for d, _ in PAIRS], kind="document").vectors
        queries = embedder.embed([q for _, q in PAIRS], kind="query").vectors
    except EmbedError as e:
        raise SystemExit(f"임베딩하지 못했다: {e}") from None
    scores = queries @ docs.T
    print(f"{name} · 차원 {docs.shape[1]}\n\n| 질문 | 반품 | 배송비 | 니트 | 비밀번호 | 보관함 | 1위 |\n|---|---|---|---|---|---|---|")
    right = 0
    for i, (_, question) in enumerate(PAIRS):
        right += (ok := int(scores[i].argmax()) == i)
        print(f"| {question} | " + " | ".join(f"{s:.2f}" for s in scores[i]) + f" | {'맞음' if ok else '틀림'} |")
    print(f"\n{right}/{len(PAIRS)}")


if __name__ == "__main__":
    main()
