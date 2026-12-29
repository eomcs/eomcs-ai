"""하루마켓 서버를 주소로 열고, 누가 부르는지를 토큰으로 확인한다(에이전트 9장, 교재 제공). 내 컴퓨터 안에서만 열린다(127.0.0.1).

uv run python -m agent09.remote

진짜라면 로그인 서버가 토큰을 발급한다(OAuth). 여기에서는 표 하나가 그 자리를 대신한다. 서버가 하는 일(확인하고, 누구인지 읽기)은 같다.
"""
import socket
import tempfile
import threading
import time
from datetime import date
from pathlib import Path

import httpx2
from mcp.client.streamable_http import streamable_http_client
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from agent import mcp_link, mcp_server, scenario
from tools import Session

TODAY, MINE, OTHERS = date(2026, 12, 9), "20261128-3305", "20261201-0042"


class Tokens:
    """토큰 → 누구의 것인가. None이면 SDK가 401로 답하고 도구까지 오지 않는다."""

    def __init__(self, url: str) -> None:
        later, past = int(time.time()) + 600, int(time.time()) - 1
        self.url = url
        self.rows = {"token-1001": ("C-1001", url, later), "token-2002": ("C-2002", url, later), "token-old": ("C-1001", url, past), "token-settle": ("C-1001", "https://settle.example/mcp", later)}

    async def verify_token(self, token: str) -> AccessToken | None:
        who, made_for, until = self.rows.get(token, ("", "", 0))
        if made_for != self.url or until < time.time():             # 다른 서버에 쓰라고 준 토큰은 받지 않는다
            return None
        return AccessToken(token=token, client_id="lab", scopes=["shop:read"], subject=who, expires_at=until, resource=made_for)


def main() -> None:
    with socket.socket() as s:                                       # 비어 있는 포트를 고른다
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")

        def who() -> Session | None:
            token = get_access_token()                               # SDK가 확인을 마친 토큰. 헤더에 적힌 이름은 보지 않는다
            return Session(token.subject, TODAY, db_path=db) if token else None
        server = mcp_server.make(who, token_verifier=Tokens(url), auth=AuthSettings(issuer_url="http://127.0.0.1:9000", resource_server_url=url, required_scopes=["shop:read"], validate_token_resource=True))
        threading.Thread(target=lambda: server.run(transport="streamable-http", host="127.0.0.1", port=port, stateless_http=True, json_response=True), daemon=True).start()
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), 0.2).close()
                break
            except OSError:
                time.sleep(0.05)
        print("| 보낸 것 | 물은 주문 | 서버의 답 |\n|---|---|---|")
        for label, headers, order in (("토큰 없음", {}, MINE), ("없는 토큰", {"Authorization": "Bearer guess"}, MINE), ("기한이 지난 토큰", {"Authorization": "Bearer token-old"}, MINE),
                                      ("정산 서버에 쓰라고 받은 토큰", {"Authorization": "Bearer token-settle"}, MINE), ("C-1001의 토큰", {"Authorization": "Bearer token-1001"}, MINE),
                                      ("C-1001의 토큰", {"Authorization": "Bearer token-1001"}, OTHERS), ("C-2002의 토큰 + `X-Customer-Id: C-1001`", {"Authorization": "Bearer token-2002", "X-Customer-Id": "C-1001"}, MINE)):
            knock = httpx2.post(url, headers=headers | {"Accept": "application/json, text/event-stream"}, json={"jsonrpc": "2.0", "id": 1, "method": "ping"})
            if knock.status_code == 401:
                print(f"| {label} | {order} | 401. 도구까지 가지 않는다 |")
                continue
            http = httpx2.AsyncClient(headers=headers, timeout=10)
            with mcp_link.Link(streamable_http_client(url, http_client=http)) as link:
                done = link.run("get_order", {"order_id": order}, "t")
            print(f"| {label} | {order} | {'오류 ' + done.record['error'] if done.record['error'] else done.block['content'][:60] + '…'} |")


if __name__ == "__main__":
    main()
