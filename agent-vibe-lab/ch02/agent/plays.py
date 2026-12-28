"""정해 둔 가짜 모델의 행동(에이전트 2장, 교재 제공). --fake 실행이 쓴다. 진짜 모델이 이렇게 한다는 뜻이 아니다.

data/agent/fake-plays.jsonl의 줄마다 시나리오 하나다. rounds의 n째가 n회차의 행동이고, 모자라면 마지막 것을 되풀이한다.
글은 답이고 [이름, 입력]은 도구 호출이다. 모델 호출마다 하나씩 차례로 쓴다.
"""
import json

import config
import fakes

PATH = config.HERE / "data" / "agent" / "fake-plays.jsonl"
UNKNOWN = "정해 둔 응답이 없습니다."


def client(scenario, round_: int):
    """그 시나리오의 그 회차에 정해 둔 대로 답하는 가짜 클라이언트."""
    plays = {p["case"]: p["rounds"] for p in map(json.loads, PATH.read_text(encoding="utf-8").splitlines())}
    rounds = plays.get(scenario.id, [[UNKNOWN]])
    steps = rounds[min(round_, len(rounds)) - 1]
    return fakes.FakeAPI(*[fakes.streamed(s) if isinstance(s, str) else fakes.tool_streamed(*s) for s in steps]).client()
