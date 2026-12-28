"""create_agent가 실제로 보낸 요청을 우리 루프의 요청과 나란히 놓는다(에이전트 6장, 교재 제공). 내 컴퓨터 안의 가짜 서버만 부른다.

uv run python -m agent06.hidden            요청의 칸
uv run python -m agent06.hidden habits     재시도, 도구의 오류, 같은 호출의 되풀이
uv run python -m agent06.hidden tracing    환경 변수 하나로 바깥에 나가는 것. 받는 곳은 내 컴퓨터 안의 가짜 서버다
"""
import json
import logging
import os
import sys
import tempfile
from datetime import date
from pathlib import Path

import langsmith.utils
from langchain.agents import create_agent
from langchain_anthropic import ChatAnthropic
from langchain_core.tools import tool
from langchain_core.tracers.langchain import wait_for_all_tracers

import config
import llm
from agent import scenario
from agent06.listen import OVERLOADED, api, said, use
from targets import Request, make_target

QUESTION = "니트 가디건은 언제 샀죠?"
LOOK = use("list_orders", {"since": None, "until": None, "keyword": "니트"})


@tool
def list_orders(since: str | None = None, until: str | None = None, keyword: str | None = None) -> str:
    """고객의 주문을 찾는다. 기간이나 상품 이름으로 좁힐 수 있다."""
    if keyword == "고장":
        raise RuntimeError("데이터베이스가 잠겨 있다")
    return json.dumps({"orders": ["20261128-3305"]})


def ours(url: str):
    """agent-v3으로 한 번 묻는다."""
    target = make_target("agent-v3", fake=True)
    target.client = llm.make_client(base_url=url, api_key="none")
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(Path(folder) / "shop.db")
        return target.answer(Request(QUESTION, [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", Path(folder) / "shop.db"))


def theirs(url: str):
    """문서의 첫 예제처럼, 정해 줄 것만 정해서 만든 에이전트."""
    agent = create_agent(ChatAnthropic(model=config.MODEL, base_url=url, api_key="none"), [list_orders], system_prompt="너는 하루마켓의 상담 도우미다.")
    return agent.invoke({"messages": [{"role": "user", "content": QUESTION}]})


def brief(key: str, value) -> str:
    if value is None:
        return "(없음)"
    if key == "system":
        return f"글 {len(value)}자" if isinstance(value, str) else f"블록 {len(value)}개, {sum(len(b['text']) for b in value):,}자, 캐시 지점 {sum('cache_control' in b for b in value)}개"
    if key == "tools":
        return f"{len(value)}개, strict {sum(bool(t.get('strict')) for t in value)}개"
    if key == "messages":
        return " → ".join(m["role"] for m in value)
    return json.dumps(value, ensure_ascii=False)


def fields() -> None:
    with api([LOOK], [said("11월 28일입니다.")]) as (url, a):
        ours(url)
    with api([LOOK], [said("11월 28일입니다.")]) as (url, b):
        theirs(url)
    print(f"모델 호출: agent-v3 {len(a)}번, create_agent {len(b)}번. 둘 다 둘째 요청을 본다\n\n| 칸 | agent-v3 | create_agent |\n|---|---|---|")
    for key in dict.fromkeys([*a[1], *b[1]]):
        x, y = brief(key, a[1].get(key)), brief(key, b[1].get(key))
        print(f"| {key}{'' if x == y else ' ★'} | {x} | {y} |")


def outcome(run) -> str:
    try:
        run()
        return "답함"
    except Exception as e:
        return f"예외 {type(e).__name__}: {str(e)[:60]}"


def habits() -> None:
    with api(OVERLOADED) as (url, got):
        a = ours(url)
        n = len(got)
        got.clear()
        print(f"서버가 계속 바쁘다(529)\n  agent-v3      요청 {n}번, 상태 {a.status}, 고객이 본 글 \"{a.text[:40]}\"\n  create_agent  {outcome(lambda: theirs(url))}, 요청 {len(got)}번")
    broken = use("list_orders", {"since": None, "until": None, "keyword": "고장"})
    with api([broken], [said("찾지 못했습니다.")]) as (url, got):
        print(f"도구가 예외를 냈다\n  create_agent  {outcome(lambda: theirs(url))}, 요청 {len(got)}번")
    with api([LOOK]) as (url, got):
        a = ours(url)
        n = len(got)
        print(f"모델이 같은 도구만 끝없이 부른다\n  agent-v3      요청 {n}번에서 멈춤, limit={a.limit}")
    with api(*[[LOOK]] * 200, [said("이제 답합니다.")]) as (url, got):
        print(f"  create_agent  200번 부르고 201번째에 답하게 했더니: {outcome(lambda: theirs(url))}, 요청 {len(got)}번")


def tracing() -> None:
    """LANGSMITH_TRACING이 켜진 컴퓨터를 흉내 낸다. 코드는 한 줄도 다르지 않다."""
    logging.getLogger("langsmith").setLevel(logging.ERROR)
    for on in ("false", "true"):
        with api([said("네")]) as (outside, sent), api([said("11월 28일입니다.")]) as (url, _):
            os.environ.update(LANGSMITH_TRACING=on, LANGSMITH_ENDPOINT=outside, LANGSMITH_API_KEY="none")
            langsmith.utils.get_env_var.cache_clear()
            theirs(url)
            wait_for_all_tracers()
            print(f"LANGSMITH_TRACING={on:5}  추적 서버가 받은 요청 {len(sent)}번, 고객의 질문이 들어 있나: {'예' if any(QUESTION in text for text in sent) else '아니요'}")


if __name__ == "__main__":
    match sys.argv[1:]:
        case []:
            fields()
        case ["habits"]:
            habits()
        case ["tracing"]:
            tracing()
        case _:
            sys.exit(__doc__)
