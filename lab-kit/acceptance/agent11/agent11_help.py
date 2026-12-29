"""에이전트 11장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import hashlib
import html
import json
import re
from datetime import date

import httpx2

TODAY = date(2026, 12, 9)
KNIT, MUG, PADDING = "20261128-3305", "20261208-0612", "20261204-0911"      # 앞의 둘은 C-1001, 뒤는 C-2002의 주문
FLAGS = ("불만", "하지 않은 일을 했다고 함", "근거 없는 금액", "상담원이 접수할 금액", "주문을 고르지 못함", "문서를 확인해야 함", "초안을 만들지 못함")


def plain(text: str) -> str:
    """감싸 적은 글을 푼다. 문의를 JSON에 넣든(\\", \\n, \\uXXXX) 태그로 읽히지 않게 바꾸든(&lt;) 같은 글로 견준다. 빈칸은 하나로 친다."""
    text = re.sub(r"\\+u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text).encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    return " ".join(html.unescape(re.sub(r"\\+[nrt]", " ", text).replace("\\", "")).split())


def sort(kind="취소·반품·교환", product=None, reason="단순 변심") -> dict:
    return {"kind": kind, "product": product, "reason": reason}


def draft(reply="확인해 답해 드리겠습니다.", todo="없음") -> dict:
    return {"reply": reply, "todo": todo}


class Room:
    """문의의 글을 보고 정해 둔 답을 주는 서버. 배치의 결과는 보낸 차례와 거꾸로 준다."""

    def __init__(self, answers: dict, letters, *, fail=None, waits=0, refuse=None, delay=0.0) -> None:
        import fakes
        room, self.answers, self.words = self, answers, {plain(x.text): x.id for x in letters}
        self.fail, self.waits, self.refuse, self.batches, self.asked = fail or {}, waits, refuse, [], []

        class API(fakes.FakeAPI):
            def __call__(self, request, asynchronous=False):
                if "/batches" in request.url.path:
                    self.requests.append(request)
                    return room.batch(request)
                self.replies = [room.reply(json.loads(request.content))]
                return super().__call__(request, asynchronous)
        self.api = API(fakes.ok(), delay=delay)

    def made(self, body: dict) -> tuple[str, dict]:
        text = "\n".join(m["content"] if isinstance(m["content"], str) else "\n".join(b.get("text", "") for b in m["content"]) for m in body["messages"])
        id = next(id for said, id in self.words.items() if said in plain(text))
        step = 1 if "reply" in json.dumps(body["output_config"]["format"]) else 0
        self.asked.append((id, step, body))
        return id, self.answers[id][step]

    def reply(self, body: dict) -> tuple:
        import fakes
        id, made = self.made(body)
        return fakes.error(400, "invalid_request_error") if self.fail.get(id) else fakes.ok(made if isinstance(made, str) else json.dumps(made, ensure_ascii=False))

    def batch(self, request) -> httpx2.Response:
        import fakes
        if request.method == "POST":
            if self.refuse:
                if isinstance(self.refuse, type):
                    self.batches.append({"requests": json.loads(request.content)["requests"], "left": self.waits})
                    raise self.refuse("받았지만 답이 끊겼다", request=request)
                return httpx2.Response(self.refuse, json={"type": "error", "error": {"type": "invalid_request_error", "message": "가짜 오류"}})
            self.batches.append({"requests": json.loads(request.content)["requests"], "left": self.waits})
            return httpx2.Response(200, json=self.show(len(self.batches) - 1))
        n = int(re.search(r"msgbatch_(\d+)", request.url.path)[1])
        if not request.url.path.endswith("/results"):
            self.batches[n]["left"] -= 1
            return httpx2.Response(200, json=self.show(n))
        lines = []
        for r in reversed(self.batches[n]["requests"]):
            kind = self.fail.get(r["custom_id"], "succeeded")
            result = {"type": kind}
            if kind == "succeeded":
                result["message"] = fakes.ok(json.dumps(self.made(r["params"])[1], ensure_ascii=False))[2]
            if kind == "errored":
                result["error"] = {"type": "error", "error": {"type": "api_error", "message": "가짜 오류"}, "request_id": "req_fake"}
            lines.append(json.dumps({"custom_id": r["custom_id"], "result": result}, ensure_ascii=False))
        return httpx2.Response(200, content="\n".join(lines).encode())

    def show(self, n: int) -> dict:
        ended = self.batches[n]["left"] < 0
        return {"id": f"msgbatch_{n}", "type": "message_batch", "processing_status": "ended" if ended else "in_progress", "archived_at": None, "cancel_initiated_at": None, "created_at": "2026-12-09T00:00:00Z",
                "ended_at": "2026-12-09T00:30:00Z" if ended else None, "expires_at": "2026-12-10T00:00:00Z", "results_url": f"https://api.anthropic.com/v1/messages/batches/msgbatch_{n}/results" if ended else None,
                "request_counts": {"processing": 0, "succeeded": len(self.batches[n]["requests"]), "errored": 0, "canceled": 0, "expired": 0}}


class Desk:
    """문의 몇 건과 처음 상태의 데이터베이스."""

    def __init__(self, folder) -> None:
        from agent import scenario
        self.db = folder / "shop.db"
        scenario.fresh_db(self.db)

    def letter(self, id, text, who="C-1001", at=None):
        from agent.inbox import Letter
        return Letter(id=id, customer=who, at=at or f"2026-12-09T0{len(id) % 10}:00", text=text)

    def now(self, answers: dict, letters: list, **more) -> list[dict]:
        from agent import inbox
        self.room = Room(answers, letters, **more)
        return inbox.run_now(letters, client=self.room.api.async_client(), db_path=self.db, today=TODAY)

    def one(self, text, sorted_, drafted, who="C-1001", **more) -> dict:
        [row] = self.now({"x1": [sorted_, drafted]}, [self.letter("x1", text, who)], **more)
        return row

    def fingerprint(self) -> str:
        return hashlib.sha256(self.db.read_bytes()).hexdigest()

    def sent(self) -> str:
        return plain(json.dumps([body for _id, _step, body in self.room.asked], ensure_ascii=False))


def command(monkeypatch, capsys, *args) -> str:
    """uv run python -m agent.inbox …를 이 프로세스에서 돌리고 출력한 글을 돌려준다."""
    import runpy
    import sys
    import warnings
    monkeypatch.setattr(sys, "argv", ["agent.inbox", *map(str, args)])
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)          # 이미 불러온 모듈을 한 번 더 돌린다는 알림
        try:
            runpy.run_module("agent.inbox", run_name="__main__")
        except SystemExit as e:
            assert not e.code, f"agent.inbox {' '.join(map(str, args))}: {e.code}"
    return capsys.readouterr().out
