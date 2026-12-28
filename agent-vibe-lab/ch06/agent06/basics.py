"""LangGraph의 성질 넷을 작은 그래프로 본다(에이전트 6장, 교재 제공). 바깥으로 나가지 않는다.

uv run python -m agent06.basics keys        상태의 칸: 바꾸기와 붙이기
uv run python -m agent06.basics ways        목록에 없는 곳으로 가면
uv run python -m agent06.basics retries     재시도가 두 층이면
uv run python -m agent06.basics close       진행 표시만 받고 화면을 닫으면
"""
import logging
import sys
import time
from operator import add
from typing import Annotated, TypedDict

import anthropic
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy

from agent06.listen import OVERLOADED, api


class Talk(TypedDict, total=False):
    amount: int                             # 그냥 적으면 바꾼다
    path: Annotated[list[str], add]         # add를 붙이면 뒤에 잇는다
    lost: list[str]                         # 목록인데 add가 없다


def line(*nodes, **options):
    """노드를 한 줄로 이은 그래프."""
    graph = StateGraph(Talk)
    for node in nodes:
        graph.add_node(node.__name__, node, **options)
    names = [START, *(n.__name__ for n in nodes), END]
    for a, b in zip(names, names[1:]):
        graph.add_edge(a, b)
    return graph.compile()


def keys() -> None:
    def first(s):
        return {"amount": 52000, "path": ["first"], "lost": ["first"]}

    def second(s):
        return {"amount": 49000, "path": ["second"], "lost": ["second"]}
    print(line(first, second).invoke({}))


def ways() -> None:
    def judge(s):
        return {"path": ["judge"]}

    def file(s):
        return {"path": ["file"]}
    for given in (["file"], None):
        graph = StateGraph(Talk)
        graph.add_node(judge)
        graph.add_node(file)
        graph.add_edge(START, "judge")
        graph.add_conditional_edges("judge", lambda s: "flie", given)       # 오타다
        graph.add_edge("file", END)
        print("갈 수 있는 곳을 적었다  " if given else "적지 않았다            ", end="")
        try:
            print("끝까지 돌았다:", graph.compile().invoke({}))
        except KeyError as e:
            print("멈췄다: KeyError", e)


def retries() -> None:
    policy = RetryPolicy(initial_interval=0.01, jitter=False)
    rows = []

    def ask(s):
        client = anthropic.Anthropic(base_url=url, api_key="none")
        client.messages.create(model="claude-haiku-5-5", max_tokens=10, messages=[{"role": "user", "content": "x"}])

    def file(s):
        rows.append("접수")
        if len(rows) == 1:
            raise ConnectionError("접수한 뒤에 끊겼다")
    with api(OVERLOADED) as (url, got):
        for name, options in (("SDK의 재시도만          ", {}), ("노드에도 RetryPolicy    ", {"retry_policy": policy})):
            got.clear()
            try:
                line(ask, **options).invoke({})
            except anthropic.APIStatusError as e:
                print(f"{name} 요청 {len(got)}번 뒤에 {type(e).__name__}")
    line(file, retry_policy=policy).invoke({})
    print(f"쓰기가 든 노드를 재시도  {len(rows)}번 썼다")


def close() -> None:
    rows = []

    def file(s):
        get_stream_writer()("반품을 접수하고 있습니다")
        time.sleep(0.2)
        rows.append("접수")
    shown = line(file).stream({}, stream_mode="custom")
    print("그래프가 내보낸 것:", next(shown))
    shown.close()                           # 고객이 여기서 화면을 닫았다
    time.sleep(0.4)
    print("닫은 뒤에 쓴 것:", rows)

    def plain():
        yield "반품을 접수하고 있습니다"
        rows.append("접수")
    rows.clear()
    shown = plain()
    print("제너레이터가 내보낸 것:", next(shown))
    shown.close()
    print("닫은 뒤에 쓴 것:", rows)


if __name__ == "__main__":
    logging.getLogger("langgraph").setLevel(logging.ERROR)
    SHOWS = {f.__name__: f for f in (keys, ways, retries, close)}
    if sys.argv[1:] and sys.argv[1] not in SHOWS:
        sys.exit(__doc__)
    for name in sys.argv[1:] or SHOWS:
        print(f"── {name}")
        SHOWS[name]()
