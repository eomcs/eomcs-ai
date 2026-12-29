"""정해 둔 가짜 모델의 행동(에이전트 2장, 3~11장에서 고침, 교재 제공). --fake 실행이 쓴다. 진짜 모델이 이렇게 한다는 뜻이 아니다.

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
PATHS["agent-v10-handoff"] = PATHS["agent-v10-supervisor"] = PATHS["agent-v9"] = PATHS["agent-v8"] = PATHS["agent-v7"] = PATHS["agent-v6"] = PATHS["agent-v5"] = config.HERE / "data" / "agent" / "fake-plays-v6.jsonl"       # 앞의 30개는 agent-v4-mixed의 것과 같다. 2판의 새 여섯을 더했다(에이전트 7장)
MEMORY = config.HERE / "data" / "agent" / "fake-plays-memory.jsonl"       # tasks-memory-v1의 행동. 줄마다 누구의 것인지(who)가 있다. 기억하는 도구가 있는 agent-v7부터의 것이 따로 있다(에이전트 8~10장)
UNKNOWN = "정해 둔 응답이 없습니다."


def _reply(step) -> tuple:
    if isinstance(step, dict):
        return fakes.ok(json.dumps(step, ensure_ascii=False))
    return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)


class Plays(fakes.FakeAPI):
    """찾은 것이 충분한지 묻는 호출(에이전트 10장)에는 언제나 충분하다고 한다. 정해 둔 행동을 하나도 쓰지 않는다."""

    def __call__(self, request, asynchronous: bool = False):
        if "lacks" not in json.dumps(json.loads(request.content).get("output_config", {})):
            return super().__call__(request, asynchronous)
        kept, self.replies = self.replies, [fakes.ok(json.dumps({"lacks": []}))]
        try:
            return super().__call__(request, asynchronous)
        finally:
            self.replies = kept


OWNERS = {"search_docs": "상품·규정", "search_notices": "상품·규정"}            # 나머지 도구는 모두 주문·반품 담당의 것이다
ASKS = {"주문·반품": "ask_orders", "상품·규정": "ask_goods"}


class TeamPlays(Plays):
    """정해 둔 같은 행동을 담당에게 나누어 시킨다(에이전트 11장). 단일보다 잘하지도 못하지도 않는다.

    지금 담당에게 다음 행동의 도구가 없으면 넘기거나, 맡기거나, 보고한다. 그때는 정해 둔 행동을 쓰지 않는다.
    그래서 팀의 성공률이 agent-v9와 같게 나오는 것은 결과가 아니라 이 가짜의 가정이다. 볼 것은 더 든 호출과 글자다.
    """

    def __init__(self, *steps) -> None:
        super().__init__(*map(_reply, steps))
        self.steps, self.handed, self.inside = list(steps), False, False      # 이 턴에 넘겼는가, 지금 감독자의 담당 자리인가

    def __call__(self, request, asynchronous: bool = False):
        body = json.loads(request.content)
        free = body.get("tools") and (body.get("tool_choice") or {}).get("type") != "none"
        if free and (more := self.between(self.steps[0], {t["name"] for t in body["tools"]})):
            kept, self.replies = self.replies, [more]
            try:
                return super().__call__(request, asynchronous)
            finally:
                self.replies = kept
        before = len(self.replies)
        answer = super().__call__(request, asynchronous)
        if len(self.replies) < before:
            used = self.steps.pop(0)
            self.handed = self.handed and isinstance(used, list)              # 글이면 턴이 끝났다
        return answer

    def between(self, step, names: set[str]):
        """담당을 옮기는 데 드는 호출. 그대로 해도 되면 None."""
        tool = step[0] if isinstance(step, list) else None
        if tool in names or isinstance(step, dict):
            return None
        owner = OWNERS.get(tool, "주문·반품") if tool else "상품·규정"
        if names & set(ASKS.values()):                     # 감독자. 글이면 스스로 말한다
            self.inside = tool is not None
            return fakes.tool_streamed(ASKS[owner], {"task": f"{tool}로 할 일을 하고 보고한다."}) if tool else None
        if "hand_over" in names:                           # 넘겨주기. 접수는 글도 스스로 말하지 않는다
            if not tool and self.handed:
                return None
            self.handed = True
            return fakes.tool_streamed("hand_over", {"to": owner, "task": "고객이 부탁한 일을 처리하고 답한다."})
        if self.inside:                                    # 감독자의 담당. 제 도구로 할 일이 끝났다
            self.inside = False
            return fakes.streamed("맡은 일을 마쳤습니다.")
        return None


def client(scenario, round_: int, path: Path | None = None, who: str = "agent-v6", plays_as=None):
    """그 시나리오의 그 회차에 정해 둔 대로 답하는 가짜 클라이언트."""
    read = lambda file: map(json.loads, file.read_text(encoding="utf-8").splitlines())
    plays = {p["case"]: p["rounds"] for p in read(path or PATH)} | {p["case"]: p["rounds"] for p in read(MEMORY) if p["who"] == who}
    rounds = plays.get(scenario.id, [[UNKNOWN]])
    steps = rounds[min(round_, len(rounds)) - 1]
    return (TeamPlays(*steps) if plays_as else Plays(*map(_reply, steps))).client()


def player(target_name: str):
    """이 도우미에게 정해 둔 응답을 주는 client_for(약속 23-6)."""
    team = target_name.startswith("agent-v10-")
    return partial(client, path=PATHS.get(target_name, PATH), who="agent-v7" if team or target_name in ("agent-v7", "agent-v8", "agent-v9") else "agent-v6", plays_as=team)
