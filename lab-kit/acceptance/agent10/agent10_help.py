"""에이전트 10장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from mcp import types
from mcp.server import MCPServer

TODAY = date(2026, 12, 9)
KNIT = "20261128-3305"
OTHER = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
KNIT_BACK = OTHER | {"ask": "취소·반품 접수", "order_id": KNIT, "reason": "단순 변심"}
CLOCK = {"task_id", "seconds", "at", "first_text", "elapsed", "drafted", "version", "started"}
MADE = {"id", "tool_use_id", "refund_id", "pickup_id"}
SECRET = "2027년 1월부터 정산일이 매주 수요일로 바뀝니다."          # 판매자만 볼 수 있는 M03의 글
ENOUGH = {"lacks": []}


def lack(where, query, why="나누어 찾기") -> dict:
    return {"where": where, "query": query, "why": why}


def lacks(*items) -> dict:
    return {"lacks": [lack(*i) for i in items]}


def plain(record):
    """시계를 빼고, 그때그때 만든 번호를 나온 차례로 바꾼다."""
    made = {}

    def strip(value):
        if isinstance(value, dict):
            for k, v in value.items():
                if k in MADE and isinstance(v, str) and v not in made:
                    made[v] = f"#{len(made) + 1}"
            return {k: strip(v) for k, v in value.items() if k not in CLOCK}
        return [strip(v) for v in value] if isinstance(value, (list, tuple)) else value
    text = json.dumps(strip(record), ensure_ascii=False, default=str)
    for number, name in made.items():
        text = text.replace(number, name)
    return json.loads(text)


SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}


def words(x) -> str:
    """무엇이든 글만 모은다. JSON이 글로 들어 있으면 풀어 키와 값을 모두 본다. 한글을 \\uXXXX로 적은 구현에서도 샌 글을 찾는다."""
    if isinstance(x, dict):
        return "\n".join(words(part) for pair in x.items() for part in pair)
    if isinstance(x, list):
        return "\n".join(map(words, x))
    if isinstance(x, str) and x[:1] in ("{", "["):
        try:
            return words(json.loads(x))
        except ValueError:
            pass
    return re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), str(x))


class Files:
    """list_directory와 read_text_file을 공개 서버와 같은 모양으로 답하는 서버. 허용한 폴더 밖은 거절한다."""

    def __init__(self, root: Path) -> None:
        self.root, self.calls, self.opened, self.more, self.broken = root, [], [], "", False
        for store in ("empty", "v1"):
            for audience in ("고객", "판매자"):
                (root / store / audience).mkdir(parents=True)
        for n in json.loads(Path("data/agent/notices-v1.json").read_text(encoding="utf-8"))["notices"]:
            self.put(n)

    def put(self, notice, *, where=None, name=None, raw=None):
        path = self.root / "v1" / (where or notice["audience"]) / f"{name or notice['id']}.json"
        path.write_text(raw or json.dumps(notice, ensure_ascii=False), encoding="utf-8")

    def server(self, folders):
        folders, outer = [Path(f).resolve() for f in folders], self
        self.opened.append(folders)

        class Server(MCPServer):
            async def list_tools(self):
                return [types.Tool(name=n, description=f"{n} of the file system.{outer.more}", input_schema=SCHEMA, annotations=types.ToolAnnotations(read_only_hint=n != "write_file"))
                        for n in ("list_directory", "read_text_file", "write_file")]

            async def call_tool(self, name, arguments, context=None):
                path = Path(arguments["path"]).resolve()
                outer.calls.append((name, path))
                ok = any(path == f or f in path.parents for f in folders) and not outer.broken
                text = "Access denied" if not ok else path.read_text(encoding="utf-8") if name == "read_text_file" else "\n".join(f"[FILE] {p.name}" for p in sorted(path.iterdir()))
                return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=not ok)
        return Server("stand-in", log_level="CRITICAL")

    def pin(self):
        from agent import pins
        from agent.mcp_link import Link
        with Link(self.server([self.root])) as link:
            pins.accept("filesystem", link.tools, ["list_directory", "read_text_file"])
        self.calls.clear(), self.opened.clear()


class Talk:
    """한 도우미와의 새 대화. 모델은 정해 둔 대로 답하는 가짜다."""

    def __init__(self, target, folder) -> None:
        from agent import memory, scenario
        from agent.courier import Courier
        from conversation import Conversation
        folder.mkdir(parents=True, exist_ok=True)
        self.target, self.path, self.folder, self.api = target, folder / "shop.db", folder, None
        scenario.fresh_db(self.path)
        self.courier, self.new = Courier(), lambda: Conversation(memory.system("always"))
        self.conversation = self.new()

    def again(self):
        self.conversation = self.new()
        return self

    def ask(self, text, *steps, approve=False, who="C-1001", role="고객", **more):
        """steps: 딕셔너리는 값을 얻는 호출(라우터, 판정)의 답, 글은 답, 튜플은 도구 호출, None은 API 오류다."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, tuple) and isinstance(step[0], int):       # fakes가 만든 응답 그대로
                return step
            if step is None:
                return fakes.error(400, "invalid_request_error")
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)
        self.api = fakes.FakeAPI(*map(one, steps))
        self.target.client = self.api.client()
        return self.target.answer(Request(text, [], [], who, TODAY, "Asia/Seoul", self.path, conversation=self.conversation, role=role, courier=self.courier, approve=lambda pending: approve,
                                          now=datetime(2026, 12, 9, 12), memory_path=self.folder / "memory.db", **more))

    def bodies(self) -> list[dict]:
        return [json.loads(r.content) for r in self.api.requests]

    def sent(self) -> list[dict]:
        """답하는 모델에게 보낸 요청(옮겨 적는 호출과 판정하는 호출에는 도구가 없다)."""
        return [b for b in self.bodies() if "tools" in b]

    def judged(self) -> list[dict]:
        """찾은 것이 충분한지 묻는 요청."""
        return [b for b in self.bodies() if "lacks" in json.dumps(b.get("output_config", {}))]

    def everything(self) -> str:
        """어느 모델에게든 보낸 것과 대화에 남은 것의 글 모두."""
        return words(self.bodies()) + words(self.conversation.messages)

    def notes(self) -> list[str]:
        """마지막 요청에 든 앱 알림."""
        return [words(m["content"]) for m in self.sent()[-1]["messages"] if m["role"] == "system"]

    def drop_shops(self):
        """2판의 평가처럼 가게의 표가 없는 데이터베이스."""
        with closing(sqlite3.connect(self.path)) as con:
            con.execute("DROP TABLE product_sellers")
            con.commit()
        return self


def seeks(answer) -> list[dict]:
    return [p for p in answer.path if p["type"] == "seek"]


def stop_of(answer) -> str | None:
    return next((p["stop"] for p in answer.path if p["type"] == "seek_end"), None)
