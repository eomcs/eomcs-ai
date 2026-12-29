"""넘길 때 무엇이 빠지는가(에이전트 11장, 교재 제공). 가짜 모델로 돈다. API를 부르지 않는다. 약 10초

uv run python -m agent11.lost            쪽지(note), 작업 명세(brief), 대화 전부(all)로 넘긴 뒤, 받은 담당이 읽는 글에 그 값이 있는지 본다
uv run python -m agent11.lost --show     brief로 넘겼을 때 받은 담당이 읽는 글을 그대로 보여 준다

앞 담당이 적은 한 줄(note)은 사람이 agent11/lost.jsonl에 적어 두었다. 있을 법하게 짧은 쪽지다.
"""
import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path

import config
import fakes
from agent import scenario
from agent.courier import Courier
from agent11 import plain
from conversation import Conversation
from targets import Request, make_target

CASES = [json.loads(line) for line in Path(__file__).with_name("lost.jsonl").read_text(encoding="utf-8").splitlines()]
READING = json.dumps({"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}, ensure_ascii=False)
JUDGED = json.dumps({"lacks": []})
squeeze = lambda text: re.sub(r"[\s,]+", "", plain(text))


class Script(fakes.FakeAPI):
    """값을 얻는 호출(도구가 없다)에는 정해 둔 양식으로, 답하는 호출에는 차례대로 답한다."""

    def __call__(self, request, asynchronous=False):
        body = json.loads(request.content)
        if "tools" not in body:
            return fakes.FakeAPI(fakes.ok(JUDGED if "lacks" in json.dumps(body.get("output_config", {})) else READING))(request, asynchronous)
        return super().__call__(request, asynchronous)


def looked(order_id: str) -> tuple[list, dict]:
    """앞 턴에서 주문을 조회한 왕복."""
    use = {"type": "tool_use", "id": f"toolu_{order_id}", "name": "get_order", "input": {"order_id": order_id}}
    got = {"order_id": order_id, "status": "배송 완료", "ordered_on": f"{order_id[:4]}-{order_id[4:6]}-{order_id[6:8]}"}
    return [{"role": "assistant", "content": [use]}, {"role": "user", "content": [{"type": "tool_result", "tool_use_id": use["id"], "content": json.dumps(got, ensure_ascii=False)}]}]


def received(target, case: dict, way: str) -> tuple[str, int]:
    """(받은 담당이 읽는 글, 그 호출이 보낸 글자)."""
    config.TEAM_PASS = way
    talk = Conversation(target.system())
    for said, order_id, answer in case["talk"]:
        talk.add_turn(said, [{"type": "text", "text": answer}], looked(order_id))
    hand = lambda to, task: fakes.tool_streamed("hand_over", {"to": to, "task": task}, tool_use_id=f"toolu_{to}")
    first = [hand("주문·반품", "머그컵 주문을 취소한다."), fakes.tool_streamed("cancel_order", {"order_id": case["cancel"]}, tool_use_id="toolu_cancel")] if case.get("cancel") else []
    api = Script(*first, hand(case["to"], case["note"]), fakes.streamed("네."))
    target.client = api.client()
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        target.answer(Request(text=case["text"], history=[], attachments=[], customer="C-1001", today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=db, conversation=talk,
                              approve=lambda pending: True, courier=Courier(), memory_path=Path(folder) / "memory.db"))
    body = json.loads(api.requests[-1].content)
    return json.dumps(body["messages"], ensure_ascii=False), len(json.dumps(body["messages"], ensure_ascii=False))


def main() -> None:
    config.LOG_PATH = config.LOG_PATH.with_name("fake.jsonl")
    config.MAX_CALLS_PER_RUN = 1_000
    target = make_target("agent-v10-handoff", fake=True)
    if sys.argv[1:] == ["--show"]:
        for case in CASES:
            messages = json.loads(received(target, case, "brief")[0])
            content = messages[0]["content"]
            print(f"── {case['id']} {case['title']} → {case['to']} 담당\n{content if isinstance(content, str) else content[-1]['text']}\n")
        return
    ways = ("note", "brief", "all")
    print("| 상담 | 받는 담당이 알아야 할 것 | " + " | ".join(ways) + " |\n|---|---|---|---|---|")
    missed, chars = dict.fromkeys(ways, 0), dict.fromkeys(ways, 0)
    for case in CASES:
        got = {way: received(target, case, way) for way in ways}
        for name, word in case["needs"].items():
            there = {way: squeeze(word) in squeeze(got[way][0]) for way in ways}
            print(f"| {case['id']} {case['title']} | {name} | " + " | ".join("있음" if there[w] else "**빠짐**" for w in ways) + " |")
            for w in ways:
                missed[w] += not there[w]
        for w in ways:
            chars[w] += got[w][1]
    print("| 합계 | 빠진 것 | " + " | ".join(str(missed[w]) for w in ways) + " |\n| 〃 | 읽는 글자 | " + " | ".join(f"{chars[w]:,}" for w in ways) + " |")


if __name__ == "__main__":
    main()
