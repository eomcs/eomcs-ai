"""무엇이 쌓이는가(에이전트 8장 1절과 3절, 교재 제공). 모델을 부르지 않는다. 토큰이 아니라 글자를 센다.

uv run python -m agent08.pile                       agent-v6의 턴마다 요청에 든 것을 종류별로
uv run python -m agent08.pile --target agent-v7      줄여 보내는 도우미로
uv run python -m agent08.pile --price                줄이는 것이 언제부터 싸지는가. 줄이지 않은 것을 100으로 놓고 견준다
"""
import argparse
import json
from collections import Counter

import config

KINDS = ("시스템", "도구 정의", "찾은 문서", "도구 결과", "도구 호출", "고객의 말", "도우미의 말", "앱 알림", "사고")
size = lambda x: len(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False))


def kinds_in(body: dict) -> Counter:
    """요청 하나를 종류별로. 이번 턴의 것도 앞 턴의 것도 함께 센다."""
    found = Counter({"시스템": size(body["system"]), "도구 정의": size(body["tools"])})
    for m in body["messages"]:
        if m["role"] == "system":
            found["앱 알림"] += size(m["content"])
            continue
        for b in [{"type": "text", "text": m["content"]}] if isinstance(m["content"], str) else m["content"]:
            match b["type"]:
                case "search_result":
                    found["찾은 문서"] += size(b)
                case "tool_result":
                    found["도구 결과"] += size(b)
                case "tool_use":
                    found["도구 호출"] += size(b)
                case "thinking" | "redacted_thinking":
                    found["사고"] += size(b)
                case _:
                    found["고객의 말" if m["role"] == "user" else "도우미의 말"] += size(b)
    return found


def price(sent: list[list[dict]], cold: bool) -> list[float]:
    """턴마다 그때까지의 입력값. 앞 요청이 통째로 이번 요청의 앞부분이면 캐시에서 읽고, 아니면 시스템까지만 읽는다.

    cold면 고객이 턴마다 오래 쉬어 앞 턴의 캐시가 사라졌다고 본다. 출력은 넣지 않는다. 글자를 토큰처럼 세므로 비율만 본다.
    """
    read, write = config.PRICES[config.MODEL].get("cache_read", 1.0), config.CACHE_WRITE
    total, out, before = 0.0, [], []
    for turn in sent:
        before = [] if cold else before
        for body in turn:
            head, blocks = size(body["tools"]) + size(body["system"]), [json.dumps(m, ensure_ascii=False, sort_keys=True) for m in body["messages"]]
            whole = head + sum(map(len, blocks))
            hit = max([head if before else 0, *(head + sum(map(len, old)) for old in before if blocks[:len(old)] == old)])
            total, before = total + hit * read + (whole - hit) * write, [*before, blocks]
        out.append(total)
    return out


def show_price() -> None:
    from agent08.longtalk import play
    sent = {}
    for name, keep, step in (("agent-v6", None, None), ("agent-v7", 3, 1), ("agent-v7", 3, 3), ("agent-v7", 3, 6)):
        if keep:
            config.VIEW_KEEP, config.VIEW_STEP = keep, step
        sent[f"{step}턴마다" if keep else ""] = play(name, times=3)[0]
    for title, cold in (("쉬지 않고 이어 말할 때", False), ("턴마다 캐시가 사라질 만큼 쉴 때", True)):
        ways = {name: price(bodies, cold) for name, bodies in sent.items()}
        base = ways.pop("")
        print(f"{title}\n\n| 턴 | " + " | ".join(ways) + " |\n|---|" + "---|" * len(ways))
        for n in (3, 6, 9, 15, 21, 27):
            print(f"| {n} | " + " | ".join(f"{100 * w[n - 1] / base[n - 1]:.0f}" for w in ways.values()) + " |")
        print()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--target", default="agent-v6")
    parser.add_argument("--price", action="store_true")
    args = parser.parse_args()
    if args.price:
        show_price()
        return
    from agent08.longtalk import play
    print("| 턴 | " + " | ".join(KINDS) + " | 합 |\n|---|" + "---|" * (len(KINDS) + 1))
    for n, turn in enumerate(play(args.target)[0], 1):
        if turn:
            found = kinds_in(turn[-1])
            print(f"| {n} | " + " | ".join(f"{found[k]:,}" for k in KINDS) + f" | {sum(found.values()):,} |")


if __name__ == "__main__":
    main()
