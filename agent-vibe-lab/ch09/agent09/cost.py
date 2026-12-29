"""같은 조회를 직접 부를 때와 MCP로 부를 때의 시간을 잰다(에이전트 9장, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent09.cost
"""
import statistics
import tempfile
import time
from datetime import date
from pathlib import Path

from agent import kit, mcp_link, mcp_server, scenario
from tools import Session

TIMES, ASKED = 200, ("get_order", {"order_id": "20261128-3305"})


def measure(run) -> tuple[float, float, str]:
    """(가운데 값, 95번째 백분위, 결과의 글). 밀리초."""
    run()                                                        # 첫 번째는 빼고 잰다
    spent = []
    for _ in range(TIMES):
        start = time.perf_counter()
        done = run()
        spent.append((time.perf_counter() - start) * 1000)
    return statistics.median(spent), sorted(spent)[int(TIMES * 0.95)], done.block["content"]


def main() -> None:
    name, given = ASKED
    with tempfile.TemporaryDirectory() as folder:
        scenario.fresh_db(db := Path(folder) / "shop.db")
        who = Session("C-1001", date(2026, 12, 9), db_path=db)
        straight = kit.tools_for("고객")
        rows = [("직접", 0.0, *measure(lambda: straight.run(name, given, "t", who)))]
        for label, where in (("MCP, 같은 프로세스", mcp_server.make(lambda: who)), ("MCP, stdio", mcp_link.shop_server(who))):
            start = time.perf_counter()
            with mcp_link.Link(where) as link:
                attach = time.perf_counter() - start
                rows.append((label, attach, *measure(lambda: link.run(name, given, "t"))))
    print(f"{name} {TIMES}번\n\n| 부르는 길 | 붙는 시간 | 한 번(가운데 값) | 한 번(95%) | 결과의 글 |\n|---|---:|---:|---:|---|")
    for label, attach, middle, high, text in rows:
        print(f"| {label} | {f'{attach:.2f}초' if attach else '-'} | {middle:.2f}ms | {high:.2f}ms | {'같다' if text == rows[0][4] else '**다르다**'} |")


if __name__ == "__main__":
    main()
