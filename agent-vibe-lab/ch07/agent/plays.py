"""정해 둔 가짜 모델의 행동(에이전트 2장, 3~7장에서 고침, 교재 제공). --fake 실행이 쓴다. 진짜 모델이 이렇게 한다는 뜻이 아니다.

줄마다 시나리오 하나다. rounds의 n째가 n회차의 행동이고, 모자라면 마지막 것을 되풀이한다.
글은 답이고 [이름, 입력]은 도구 호출이고 {…}은 값을 얻는 호출(라우터, 계획)의 답이다. 모델 호출마다 하나씩 차례로 쓴다.
"""
import json
from functools import partial
from pathlib import Path

import config
import fakes

PATH = config.HERE / "data" / "agent" / "fake-plays.jsonl"
PATHS = {name: config.HERE / "data" / "agent" / f"fake-plays-{name.removeprefix('agent-')}.jsonl" for name in ("agent-v2", "agent-v3", "agent-v4-mixed", "agent-v4-fixed", "agent-v4-plan")}       # 도구가 다르면 행동도 다르다. 적지 않은 도우미는 PATH
PATHS["agent-v6"] = PATHS["agent-v5"] = config.HERE / "data" / "agent" / "fake-plays-v6.jsonl"       # 앞의 30개는 agent-v4-mixed의 것과 같다. 2판의 새 여섯을 더했다(에이전트 7장)
UNKNOWN = "정해 둔 응답이 없습니다."


def _reply(step) -> tuple:
    if isinstance(step, dict):
        return fakes.ok(json.dumps(step, ensure_ascii=False))
    return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)


def client(scenario, round_: int, path: Path | None = None):
    """그 시나리오의 그 회차에 정해 둔 대로 답하는 가짜 클라이언트."""
    plays = {p["case"]: p["rounds"] for p in map(json.loads, (path or PATH).read_text(encoding="utf-8").splitlines())}
    rounds = plays.get(scenario.id, [[UNKNOWN]])
    steps = rounds[min(round_, len(rounds)) - 1]
    return fakes.FakeAPI(*map(_reply, steps)).client()


def player(target_name: str):
    """이 도우미에게 정해 둔 응답을 주는 client_for(약속 23-6)."""
    return partial(client, path=PATHS.get(target_name, PATH))
