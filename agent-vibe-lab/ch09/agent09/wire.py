"""MCP가 주고받는 글을 그대로 본다(에이전트 9장, 교재 제공). SDK의 클라이언트를 쓰지 않고 줄 하나씩 손으로 보낸다.

uv run python -m agent09.wire            묻는 줄(→)과 답하는 줄(←)
"""
import json
import subprocess
import sys

ABOUT = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientInfo": {"name": "hand", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}
ASKS = [("server/discover", {}), ("tools/list", {}), ("tools/call", {"name": "add_days", "arguments": {"day": "2026-12-09", "days": 7}}), ("tools/call", {"name": "add_days", "arguments": {"day": "내일", "days": 7}})]


def serve() -> None:
    """도구가 하나인 서버. 함수의 서명이 스키마가 되고 주석이 설명이 된다."""
    from datetime import date, timedelta

    from mcp.server import MCPServer
    server = MCPServer("toy", log_level="CRITICAL")

    @server.tool()
    def add_days(day: str, days: int) -> str:
        """날짜에 며칠을 더한다. day는 2026-12-09 같은 모양이다."""
        return (date.fromisoformat(day) + timedelta(days=days)).isoformat()
    server.run()


def main() -> None:
    server = subprocess.Popen([sys.executable, "-m", "agent09.wire", "serve"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    for id, (method, params) in enumerate(ASKS, 1):
        print(f"→ {method} {json.dumps(params, ensure_ascii=False)}")
        server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": id, "method": method, "params": params | {"_meta": ABOUT}}, ensure_ascii=False) + "\n")      # 줄 하나가 메시지 하나다
        server.stdin.flush()
        answer = json.loads(server.stdout.readline())
        found = answer.get("result") or answer["error"]
        for key in ("_meta", "cacheScope", "ttlMs", "resultType"):          # 읽기 쉽게 이 넷은 빼고 보인다
            found.pop(key, None)
        print(f"← {json.dumps(found, ensure_ascii=False)}\n")
    server.stdin.close()                                        # 더 물을 것이 없다. 서버가 스스로 끝난다
    server.wait(10)


if __name__ == "__main__":
    serve() if sys.argv[1:] == ["serve"] else main()
