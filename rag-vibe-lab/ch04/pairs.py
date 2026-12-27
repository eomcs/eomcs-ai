"""사람에게는 전혀 다른 두 질문이 벡터로는 얼마나 가까운가(RAG 4장, 교재 제공).

uv run python -m rag04.pairs                rag-v4의 임베딩
uv run python -m rag04.pairs file/e5-small     경로/모델을 골라서
"""
import sys

import config
from rag.embedding import EmbedError, make_embedder

PAIRS = [
    ("상품 코드만 다름", "HM-RC-9120으로 현미밥 하면 몇 분 걸려요?", "HM-KN-3302로 현미밥 하면 몇 분 걸려요?"),
    ("조항 번호만 다름", "이용약관 제12조 내용 알려 주세요", "이용약관 제13조 내용 알려 주세요"),
    ("긍정과 부정", "스니커즈에서 무상 수리가 안 되는 하자는 뭐예요?", "스니커즈에서 무상 수리가 되는 하자는 뭐예요?"),
    ("금액만 다름", "3만 원어치 사면 배송비를 내나요?", "30만 원어치 사면 배송비를 내나요?"),
    ("뜻이 같고 말이 다름", "마음이 바뀌었는데 언제까지 돌려보낼 수 있나요?", "단순 변심 반품 기한이 며칠이에요?"),
    ("뜻이 같고 말이 다름", "암호를 잊어버렸어요", "비밀번호 재설정은 어떻게 하나요?"),
    ("아무 상관 없음", "암호를 잊어버렸어요", "울 니트 물세탁 돼요?"),
]


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else config.RAG_V4_EMBED
    try:
        embedder = make_embedder(name)
        a, b = (embedder.embed([p[i] for p in PAIRS], kind="query").vectors for i in (1, 2))
    except EmbedError as e:
        raise SystemExit(f"임베딩하지 못했다: {e}") from None
    print(f"{name}\n\n| 짝 | 한 질문 | 다른 질문 | 유사도 |\n|---|---|---|---|")
    for (why, x, y), score in zip(PAIRS, (a * b).sum(axis=1)):
        print(f"| {why} | {x} | {y} | {score:.2f} |")


if __name__ == "__main__":
    main()
