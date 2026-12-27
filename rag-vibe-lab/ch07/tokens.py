"""글을 토큰으로 나누는 세 방법(RAG 7장, 교재 제공). 규칙을 고치면 이름도 바꾼다.

uv run python -m rag.tokens "환불은 며칠 걸려요?" "HM-RN-2041 보증 기간"      세 방법과, 영어 예제의 방법을 나란히 본다
"""
import re
import sys
from functools import cache

# 쪼개면 안 되는 것: 상품 코드, 보관함 코드, 조항, 별표, 항
KEEP = re.compile(r"HM-[A-Z]{2}-\d{4}|P-\d{4}|제\d+조(?:의\d+)?|별표 ?\d+|[①-⑳]")
EDGE = re.compile(r"^[^\w①-⑳]+|[^\w①-⑳]+$")                       # 낱말의 앞뒤에 붙은 문장 부호
OURS = ("하루마켓", "하루플러스", "하루픽업")                        # 형태소 분석기가 모르는 우리 이름
CONTENT = ("NN", "NR", "NP", "VV", "VA", "XR", "SL", "SN", "SH", "W_")   # 남길 품사: 명사, 수, 동사와 형용사의 줄기, 외국어, 숫자


def _split(text: str) -> tuple[list[str], list[str]]:
    """(지킨 덩어리, 나머지를 띄어쓰기로 자른 낱말)"""
    kept = [m[0].replace(" ", "").lower() for m in KEEP.finditer(text)]
    return kept, [w for w in (EDGE.sub("", w).lower() for w in KEEP.sub(" ", text).split()) if w]


def words(text: str) -> list[str]:
    kept, rest = _split(text)
    return kept + rest


def bigrams(text: str) -> list[str]:
    """낱말 안에서 이웃한 두 글자씩. 한 글자 낱말은 그대로."""
    kept, rest = _split(text)
    return kept + [w[i:i + 2] for w in rest for i in range(max(len(w) - 1, 1))]


@cache
def _kiwi():
    from kiwipiepy import Kiwi              # 쓸 때만 읽는다. 처음에 1초쯤 걸린다
    kiwi = Kiwi()
    for name in OURS:
        kiwi.add_user_word(name, "NNP")
    return kiwi


def morphs(text: str) -> list[str]:
    """형태소 가운데 내용이 있는 것만. 지킬 덩어리는 고유 명사 하나로 알려 준다."""
    spans = [(m.start(), m.end(), "NNP") for m in KEEP.finditer(text)]
    return [t.form.replace(" ", "").lower() for t in _kiwi().tokenize(text, pretokenized=spans or None) if t.tag.startswith(CONTENT)]


TOKENS = {"words-v1": words, "bigrams-v1": bigrams, "morphs-v1": morphs}


def tokens_of(name: str, text: str) -> list[str]:
    if name not in TOKENS:
        raise ValueError(f"모르는 토큰화: {name}. 있는 것: {', '.join(TOKENS)}")
    return TOKENS[name](text)


if __name__ == "__main__":
    for text in sys.argv[1:] or ["환불은 며칠 걸려요?"]:
        print(f"\n{text}")
        print(f"  {'영어 예제':<10} {' | '.join(re.findall(r'\w+', text.lower()))}")
        for name in TOKENS:
            print(f"  {name:<12} {' | '.join(tokens_of(name, text))}")
