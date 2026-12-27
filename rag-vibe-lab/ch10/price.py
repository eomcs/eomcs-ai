"""넣는 방법과 문서의 크기마다 질문 하나의 입력값을 어림한다(RAG 10장, 교재 제공). 잰 것이 아니라 계산한 것이다. 아무것도 부르지 않는다. 10초쯤 걸린다.

uv run python -m rag10.price
uv run python -m rag10.price --per-char 0.7     글자 하나를 몇 토큰으로 볼지 바꾼다
"""
import argparse
import statistics
from datetime import date

import config
from evalset import load_search
from rag import index as rag_index
from rag.embedding import EmbedError
from rag.evidence import base_text, parse
from rag.policy import POLICIES
from rag.whole import everything
from rag10.scale import run, size_of
from tools import Session

PER_CHAR = 21_380 / 33_589          # 앞 과정 8장 7-3의 규정집: 33,589글자가 21,380토큰이었다
FIXED, QUESTION = 2_670, 130        # 같은 곳: 지시와 도구 설명, 질문과 앱 알림
REWRITE = 0.00008                   # 8장 8-4의 어림: 가상 답 하나에 입력 350, 출력 90토큰
CONTEXT = 1_000_000


def won(usd: float | None) -> str:
    return "보낼 수 없다" if usd is None else f"{usd * config.USD_TO_KRW:.2f}원"


def price(kept: float, fresh: float, factor: float, extra: float = 0.0) -> float | None:
    """입력값(달러). kept는 캐시에 맡기는 앞부분이고 단가의 factor배를 낸다. fresh는 질문마다 다른 부분이다."""
    total, p = kept + fresh, config.PRICES[config.MODEL]
    if total > CONTEXT:
        return None
    unit = p["long"]["input"] if total > p["long"]["over"] else p["input"]
    return (kept * factor + fresh) * unit / 1_000_000 + extra


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--per-char", type=float, default=PER_CHAR)
    args = parser.parse_args()
    asker, policy = Session(None, date(2026, 12, 9)), POLICIES["current"]
    try:
        whole = {name: size_of(everything("rag-v6", asker, policy, scope)) for name, scope in (("x1", "handbook"), ("x10", "all"))}
        cases = [c for c in load_search() if not c.holdout and c.docs.status == "근거 있음" and all(parse(u).doc.startswith("D") for g in c.docs.required for u in g)]
        picked = {size: statistics.median(size_of(r[0]) for r in found["rows"].values()) for size, found in run(cases).items()}
        every = sum(len(base_text(d, config.CLEAN_EDITION) or "") for d in rag_index.docs_for("rag-v6"))
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"계산하지 못했다: {e}") from None
    whole["x100"] = whole["x10"] * 10                              # 지어낸 문서까지 열 배로 본다
    read, long = config.PRICES[config.MODEL]["cache_read"], config.PRICES[config.MODEL]["long"]["over"]
    print(f"⚠️ 어림이다. 글자 하나 = {args.per_char:.2f}토큰, 단가는 {config.PRICES_CHECKED_ON}에 확인한 {config.MODEL}, 1달러 = {config.USD_TO_KRW:,}원. 답(출력)의 값과 도구를 부른 뒤의 호출은 뺐다\n")
    print("| 넣는 방법 | 문서 | 넣는 글자 | 입력 토큰 | 캐시 없음 | 처음(씀) | 다음(읽음) |\n|---|---|---|---|---|---|---|")
    costs = {}
    for size, n in whole.items():
        kept = FIXED + n * args.per_char
        costs[size] = [price(kept, QUESTION, f) for f in (1, config.CACHE_WRITE, read)]
        note = " (긴 단가)" if long < kept + QUESTION <= CONTEXT else ""
        print(f"| 통째로 | {size} | {n:,} | {kept + QUESTION:,.0f}{note} | {' | '.join(map(won, costs[size]))} |")
    for size, n in picked.items():
        fresh = QUESTION + n * args.per_char
        costs["rag", size] = [price(FIXED, fresh, f, REWRITE) for f in (1, config.CACHE_WRITE, read)]
        print(f"| 찾아서 셋 | {size} | {n:,.0f} | {FIXED + fresh:,.0f} | {' | '.join(map(won, costs['rag', size]))} |")
    (_, write, hit), rag = costs["x1"], costs["rag", "x1"][2]
    need = (write - rag) / (write - hit)
    print(f"\n찾아서 넣기에는 가상 답을 만드는 값 {won(REWRITE)}이 들어 있다.")
    print(f"x1에서 통째로 넣기가 더 싸지려면 질문의 {need:.0%} 이상이 캐시에서 읽어야 한다." if need <= 1 else "x1에서는 모두 캐시에서 읽어도 찾아서 넣기가 싸다.")
    tokens = every * args.per_char
    print("한 번 드는 값(색인): 원문 " + f"{every:,}글자, " + ", ".join(f"{m} {won(tokens * p / 1_000_000)}" for m, p in config.EMBED_PRICES.items()) + ". 내 컴퓨터의 bge-m3는 0원이다(시간은 든다)")


if __name__ == "__main__":
    main()
