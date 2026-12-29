"""문의 처리를 가짜 모델로 끝까지 돌려 본다(에이전트 11장, 교재 제공). API를 부르지 않는다. 답은 agent11/mail.jsonl에 정해 두었다.

uv run python -m agent11.mail              지금 처리한다
uv run python -m agent11.mail --batch      배치로 맡기고, 두 번 받는다

정해 둔 초안 가운데 넷은 일부러 틀리게 적었다. 진짜 모델이 이렇게 틀린다는 뜻이 아니다. 표시가 무엇을 잡고 무엇을 놓치는지 본다.
"""
import json
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import httpx2

import config
import fakes
from agent import inbox, scenario
from agent11 import plain

ANSWERS = {a["id"]: a for a in map(json.loads, Path(__file__).with_name("mail.jsonl").read_text(encoding="utf-8").splitlines())}


class Mailroom(fakes.FakeAPI):
    """문의의 글을 보고 정해 둔 답을 준다. 배치도 받는다. 배치의 결과는 거꾸로 돌려준다. fail: 문의 id → 결과의 종류(errored, expired)."""

    def __init__(self, letters, fail: dict | None = None, waits: int = 1, delay: float = 0.0) -> None:
        super().__init__(fakes.ok(), delay=delay)
        self.letters, self.fail, self.waits, self.batches = {x.text: x.id for x in letters}, fail or {}, waits, []

    def answer(self, body: dict) -> tuple[str, dict]:
        text = plain(json.dumps(body["messages"], ensure_ascii=False))
        id = next(id for said, id in self.letters.items() if plain(said) in text)
        made = ANSWERS[id]["draft" if "reply" in json.dumps(body["output_config"]) else "sort"]
        return id, fakes.ok(json.dumps(made, ensure_ascii=False))[2]

    def __call__(self, request, asynchronous: bool = False):
        path = request.url.path
        if "/batches" not in path:
            id, body = self.answer(json.loads(request.content))
            self.replies = [fakes.error(500, "api_error") if id in self.fail else (200, {"request-id": "req_fake"}, body)]
            return super().__call__(request, asynchronous)
        self.requests.append(request)
        if request.method == "POST":
            self.batches.append({"requests": json.loads(request.content)["requests"], "left": self.waits})
            return httpx2.Response(200, json=self.show(len(self.batches) - 1))
        n = int(path.split("msgbatch_")[1].split("/")[0])
        if not path.endswith("/results"):
            self.batches[n]["left"] -= 1
            return httpx2.Response(200, json=self.show(n))
        lines = []
        for r in reversed(self.batches[n]["requests"]):
            kind = self.fail.get(r["custom_id"], "succeeded")
            result = {"type": kind} | ({"message": self.answer(r["params"])[1]} if kind == "succeeded" else {"error": {"type": "error", "error": {"type": "api_error", "message": "가짜 오류"}, "request_id": "req_fake"}} if kind == "errored" else {})
            lines.append(json.dumps({"custom_id": r["custom_id"], "result": result}, ensure_ascii=False))
        return httpx2.Response(200, content="\n".join(lines).encode())

    def show(self, n: int) -> dict:
        ended, count = self.batches[n]["left"] < 0, len(self.batches[n]["requests"])
        return {"id": f"msgbatch_{n}", "type": "message_batch", "processing_status": "ended" if ended else "in_progress", "archived_at": None, "cancel_initiated_at": None, "created_at": "2026-12-09T00:00:00Z",
                "ended_at": "2026-12-09T00:30:00Z" if ended else None, "expires_at": "2026-12-10T00:00:00Z", "results_url": f"https://api.anthropic.com/v1/messages/batches/msgbatch_{n}/results" if ended else None,
                "request_counts": {"processing": 0 if ended else count, "succeeded": count if ended else 0, "errored": 0, "canceled": 0, "expired": 0}}


def table(rows: list[dict]) -> str:
    return "| 차례 | 문의 | 분류 | 주문 | 할 처리 | 표시 |\n|---|---|---|---|---|---|\n" + "\n".join(
        f"| {n} | {r['id']} | {r['kind']} | {len(r['facts']['orders'])} | {r['draft']['todo'] if r['draft'] else '-'} | {', '.join(r['flags']) or '-'} |" for n, r in enumerate(rows, 1))


def main() -> None:
    config.LOG_PATH = config.LOG_PATH.with_name("fake.jsonl")
    letters, today = inbox.load(), date(2026, 12, 9)
    room = Mailroom(letters)
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        if sys.argv[1:] == ["--batch"]:
            run, client = inbox.submit(letters, client=room.client(), today=today), room.client()
            for n in range(1, 6):
                if run.stage == "끝":
                    break
                before = run.stage
                moved = inbox.advance(run, client=client, db_path=db)
                print(f"{n}번째로 받으러 감: {before} → {run.stage if moved else '아직 끝나지 않았다'}")
        else:
            run = inbox.Run(f"fake-{datetime.now():%Y%m%d-%H%M%S}", today.isoformat(), "끝", None, False, inbox.run_now(letters, client=room.async_client(), db_path=db, today=today))
            run.save()
    print(f"실행 {run.id} · 문의 {len(run.rows)}건 · 모델 호출 {sum(len(b['requests']) for b in room.batches) or len(room.requests)}번 · 값 {sum(r['cost_usd'] for r in run.rows) * config.USD_TO_KRW:.2f}원(가짜 토큰)\n")
    print(table(run.rows))


if __name__ == "__main__":
    main()
