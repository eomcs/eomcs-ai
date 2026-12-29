"""Node.js가 없을 때 공지 서버 대신 쓰는 대역(에이전트 10장, 교재 제공). 가짜 실습에만 쓴다.

agent10.ways와 agent10.hand에 --no-npx를 붙이면 이것으로 돈다. 공지의 글은 agent09.stock이 만드는 것과 같고, 허용한 폴더 밖은 거절한다.
임시 폴더에 공지와 지문을 만든다. data/notices와 사람이 받아들인 data/agent/mcp-pins.json은 건드리지 않는다.
공개된 서버가 지금도 이렇게 답하는지는 말해 주지 않는다.
"""
import json
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path

from mcp import types
from mcp.server import MCPServer

import config

USE = ("list_directory", "read_text_file")
SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}


def server(folders):
    """이 폴더만 읽을 수 있는 서버. 답의 모양은 공개된 파일 시스템 서버와 같다."""
    folders = [Path(f).resolve() for f in folders]

    class Server(MCPServer):
        async def list_tools(self):
            return [types.Tool(name=n, description=f"{n} (stand-in)", input_schema=SCHEMA, annotations=types.ToolAnnotations(read_only_hint=True)) for n in USE]

        async def call_tool(self, name, arguments, context=None):
            path = Path(arguments["path"]).resolve()
            if not any(path == f or f in path.parents for f in folders):
                return types.CallToolResult(content=[types.TextContent(type="text", text="Access denied")], is_error=True)
            text = path.read_text(encoding="utf-8") if name == "read_text_file" else "\n".join(f"[FILE] {p.name}" for p in sorted(path.iterdir()))
            return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=False)
    return Server("stand-in", log_level="CRITICAL")


@contextmanager
def stand_in(use: bool = True):
    """use가 거짓이면 아무것도 바꾸지 않는다."""
    if not use:
        yield
        return
    from agent import multi, notices, pins
    from agent.mcp_link import Link
    old = config.NOTICES_DIR, config.MCP_PINS, notices.server
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        root, kept = Path(folder) / "notices", Path(folder) / "pins.json"
        for store in ("empty", "v1"):
            for audience in ("고객", "판매자"):
                (root / store / audience).mkdir(parents=True)
        for id, notice in multi.notices().items():
            (root / "v1" / notice["audience"] / f"{id}.json").write_text(json.dumps(notice, ensure_ascii=False), encoding="utf-8")
        if Path(config.MCP_PINS).exists():                        # 하루마켓 서버의 지문은 사람이 받아들인 것을 그대로 쓴다
            shutil.copyfile(config.MCP_PINS, kept)
        config.NOTICES_DIR, config.MCP_PINS, notices.server = root, kept, server
        try:
            with Link(server([root])) as link:
                pins.accept("filesystem", link.tools, USE)
            yield
        finally:
            config.NOTICES_DIR, config.MCP_PINS, notices.server = old
