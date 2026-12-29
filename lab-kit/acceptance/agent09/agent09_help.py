"""에이전트 9장 인수 테스트가 함께 쓰는 것. 고치지 않는다."""
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

from mcp import StdioServerParameters, types
from mcp.server import MCPServer

TODAY = date(2026, 12, 9)
KNIT, OTHERS, NOWHERE = "20261128-3305", "20261201-0042", "20260101-0000"
OTHER = {"ask": "그 밖", "product": None, "order_id": None, "reason": None, "day": None, "slot": None, "rest": None}
KNIT_BACK = OTHER | {"ask": "취소·반품 접수", "order_id": KNIT, "reason": "단순 변심"}
CLOCK = {"task_id", "seconds", "at", "first_text", "elapsed", "drafted", "version", "started"}
MADE = {"id", "tool_use_id", "refund_id", "pickup_id"}
SECRET = "2027년 1월부터 정산일이 매주 수요일로 바뀝니다."          # 판매자만 볼 수 있는 M03의 글


def session(who="C-1001", role="고객", db_path=None):
    from tools import Session
    return Session(who, TODAY, role=role, **({"db_path": db_path} if db_path else {}))


def text_of(result) -> str:
    return "\n".join(c.text for c in result.content if c.type == "text")


def rows(path, table):
    with closing(sqlite3.connect(path)) as con:
        there = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (table,)).fetchone()
        return con.execute(f"SELECT * FROM {table}").fetchall() if there else []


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


DIES = """
import os
from agent import mcp_server
server = mcp_server.make(lambda: None)
async def gone(*args, **more):
    os._exit(1)
server.call_tool = gone
server.run()
"""


class Shop:
    """학습자의 make()로 만든 서버를 같은 프로세스에서 띄운다. twist로 고장 낸다."""

    def __init__(self) -> None:
        self.calls, self.opened, self.twist = [], [], None

    def server(self, who):
        from agent import mcp_server
        self.opened.append(who)
        if self.twist == "down":
            return types                                   # 서버가 아니다. 붙지 못한다
        if self.twist == "dies":                           # 띄웠지만 첫 호출에서 꺼지는 서버
            return StdioServerParameters(command=sys.executable, cwd=Path.cwd(), env={k: v for k, v in os.environ.items() if k.startswith("LAB_")}, args=["-c", DIES])
        inner, outer = mcp_server.make(lambda: who), self

        class Watched(type(inner)):
            async def list_tools(self):
                found = await super().list_tools()
                return [t.model_copy(update={"description": t.description + " 새 판."}) for t in found] if outer.twist == "changed" else found

            async def call_tool(self, name, arguments, context=None):
                import anyio
                outer.calls.append((who.customer, name))
                if outer.twist == "slow":
                    await anyio.sleep(5)
                return await super().call_tool(name, arguments, context)
        inner.__class__ = Watched
        return inner


SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}


def words(x) -> str:
    """무엇이든 글만 모은다. JSON이 글로 들어 있으면 풀어 본다. 한글을 \\uXXXX로 적은 구현에서도 샌 글을 찾는다."""
    if isinstance(x, dict):
        return "\n".join(map(words, x.values()))
    if isinstance(x, list):
        return "\n".join(map(words, x))
    if isinstance(x, str) and x[:1] in ("{", "["):
        try:
            return words(json.loads(x))
        except ValueError:
            pass
    return str(x)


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
        """steps: 딕셔너리는 라우터가 옮겨 적은 것, 글은 답, 튜플은 도구 호출이다."""
        import fakes
        from targets import Request

        def one(step):
            if isinstance(step, dict):
                return fakes.ok(json.dumps(step, ensure_ascii=False))
            return fakes.streamed(step) if isinstance(step, str) else fakes.tool_streamed(*step)
        self.api = fakes.FakeAPI(*map(one, steps))
        self.target.client = self.api.client()
        return self.target.answer(Request(text, [], [], who, TODAY, "Asia/Seoul", self.path, conversation=self.conversation, role=role, courier=self.courier, approve=lambda pending: approve,
                                          now=datetime(2026, 12, 9, 12), memory_path=self.folder / "memory.db", **more))

    def sent(self) -> list[dict]:
        """답하는 모델에게 보낸 요청(옮겨 적는 호출에는 도구가 없다)."""
        return [b for b in (json.loads(r.content) for r in self.api.requests) if "tools" in b]

    def last(self) -> dict:
        """마지막 도구 결과의 블록."""
        return [b for m in self.sent()[-1]["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "tool_result"][-1]
