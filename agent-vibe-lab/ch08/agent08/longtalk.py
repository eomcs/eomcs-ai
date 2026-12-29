"""긴 상담 하나를 도우미에게 시키고, 보낸 요청을 붙든다(에이전트 8장, 교재 제공). 모델은 정해 둔 대로 답하는 가짜다. 도구와 문서 찾기는 진짜로 돈다."""
import json
import tempfile
from datetime import date
from pathlib import Path

import config

DATA = config.HERE / "data" / "agent" / "long-talk.jsonl"


def lines(times: int = 1) -> list[dict]:
    """한 줄이 한 턴이다: 고객의 말과 모델이 차례로 할 일. times는 같은 상담을 이어서 되풀이하는 횟수다."""
    return [json.loads(line) for line in DATA.read_text(encoding="utf-8").splitlines()] * times


def prompt_of(name: str) -> str:
    """그 도우미의 시스템 프롬프트. agent-v6까지는 4장의 것이고 agent-v7은 세 줄이 더 있다."""
    from agent import gates
    if name != "agent-v7":
        return gates.system(config.RAG_FIND)
    from agent import memory
    return memory.system(config.RAG_FIND)


def play(name: str, times: int = 1):
    """(턴마다 답하는 모델에게 보낸 요청의 목록, 답의 글, 대화). 모델을 부르지 않고 끝난 턴의 목록은 비어 있다."""
    import fakes
    from agent import plays, scenario
    from agent.courier import Courier
    from conversation import Conversation
    from targets import Request, make_target
    target, sent, said = make_target(name, fake=True), [], []
    conversation = Conversation(prompt_of(name))
    with tempfile.TemporaryDirectory() as folder:
        here = Path(folder)
        config.MAX_CALLS_PER_RUN = 5_000
        config.CHECKPOINT_PATH, config.LOG_PATH = here / "checkpoints.db", here / "calls.jsonl"
        scenario.fresh_db(here / "shop.db")
        courier = Courier()
        for line in lines(times):
            api = fakes.FakeAPI(*map(plays._reply, line["steps"]))
            target.client = api.client()
            more = {"memory_path": here / "memory.db"} if name == "agent-v7" else {}
            answer = target.answer(Request(line["said"], [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", here / "shop.db", conversation=conversation,
                                           approve=lambda pending: False, courier=courier, **more))
            said.append(answer.text)
            sent.append([body for body in map(lambda r: json.loads(r.content), api.requests) if "tools" in body])      # 옮겨 적는 호출에는 도구가 없다
    return sent, said, conversation
