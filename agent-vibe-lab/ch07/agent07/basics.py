"""저장과 재개의 성질 다섯을 작은 그래프로 본다(에이전트 7장, 교재 제공). 바깥으로 나가지 않는다.

uv run python -m agent07.basics twice      멈춘 노드는 재개하면 처음부터 다시 돈다
uv run python -m agent07.basics split      화면과 쓰기를 다른 노드로 나누면
uv run python -m agent07.basics save       저장하는 때가 다르면: sync, async, exit
uv run python -m agent07.basics left       같은 스레드로 두 번째 일을 시작하면
uv run python -m agent07.basics back       과거로 돌아가면 데이터베이스는
"""
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class Work(TypedDict, total=False):
    amount: int
    yes: bool
    tries: int
    text: str


def line(saver, *nodes):
    """노드를 한 줄로 이은 그래프. 저장소를 붙인다."""
    graph = StateGraph(Work)
    names = [START, *(n.__name__ for n in nodes), END]
    for node in nodes:
        graph.add_node(node.__name__, node)
    for a, b in zip(names, names[1:]):
        graph.add_edge(a, b)
    return graph.compile(checkpointer=saver)


def on(thread: str) -> dict:
    return {"configurable": {"thread_id": thread}}


def judge(s):
    return {"amount": 49000}


def twice(path: str) -> None:
    def file(s):
        print("    접수 노드 시작")
        yes = interrupt(f"{s['amount']:,}원을 돌려받습니다. 접수할까요?")
        print(f"    고객의 답: {yes}")
        return {"text": "접수했습니다"}
    with SqliteSaver.from_conn_string(path) as saver:
        app = line(saver, judge, file)
        print("처음 부른다")
        app.invoke({}, on("A"))
        print("  기다리는 화면:", app.get_state(on("A")).interrupts[0].value)
        print("네를 준다")
        print("  끝:", app.invoke(Command(resume="네"), on("A"))["text"])


def split(path: str) -> None:
    def ask(s):
        return {"yes": interrupt(f"{s['amount']:,}원을 돌려받습니다. 접수할까요?") == "네"}

    def file(s):
        print("    접수 노드 시작")
        return {"text": "접수했습니다" if s["yes"] else "접수하지 않았습니다"}
    with SqliteSaver.from_conn_string(path) as saver:
        app = line(saver, judge, ask, file)
        print("처음 부른다")
        app.invoke({}, on("A"))
        print("네를 준다")
        print("  끝:", app.invoke(Command(resume="네"), on("A"))["text"])


def crashing(path: str):
    """접수 노드가 끝나고 다음 노드에서 한 번 꺼지는 두 노드."""
    died = Path(path + ".died")

    def file(s):
        with open(path + ".writes", "a") as f:
            f.write("접수\n")
        return {"text": "접수했습니다"}

    def pickup(s):
        if not died.exists():
            died.touch()
            os._exit(9)         # 전원이 나간 것과 같다. 마무리할 틈이 없다
        return {}
    return file, pickup


def one_save(path: str, durability: str) -> None:
    """자식 프로세스에서 돈다. 저장된 것이 있으면 이어 가고, 없으면 처음부터 한다."""
    with SqliteSaver.from_conn_string(path) as saver:
        app = line(saver, judge, *crashing(path))
        app.invoke(None if app.get_state(on("A")).next else {}, on("A"), durability=durability)


def save(path: str) -> None:
    print("| 저장하는 때 | 꺼진 뒤 다음에 돌 노드 | 이어 간 뒤 접수 노드가 돈 횟수 |\n|---|---|---|")
    for how in ("sync", "async", "exit"):
        here = f"{path}.{how}"
        run = [sys.executable, "-m", "agent07.basics", "_save", here, how]
        subprocess.run(run)
        with SqliteSaver.from_conn_string(here) as saver:
            after = line(saver, judge, *crashing(here)).get_state(on("A")).next
        subprocess.run(run)
        print(f"| {how} | {', '.join(after) or '저장된 것이 없다'} | {len(Path(here + '.writes').read_text().split())} |")


def left(path: str) -> None:
    def count(s):
        return {"tries": s.get("tries", 0) + 1}
    with SqliteSaver.from_conn_string(path) as saver:
        app = line(saver, count)
        for thread, given in (("A", {"text": "가디건 반품"}), ("A", {"text": "패딩 취소"}), ("B", {"text": "패딩 취소"})):
            print(f"스레드 {thread} · {given['text']} → 시도 {app.invoke(given, on(thread))['tries']}번")


def back(path: str) -> None:
    with sqlite3.connect(path + ".shop") as shop:
        shop.execute("CREATE TABLE refunds (order_id TEXT UNIQUE, amount INTEGER)")
    rows = lambda: sqlite3.connect(path + ".shop").execute("SELECT count(*), max(amount) FROM refunds").fetchone()

    def file(s):
        with sqlite3.connect(path + ".shop") as shop:
            new = shop.execute("INSERT OR IGNORE INTO refunds VALUES ('20261128-3305', ?)", (s["amount"],)).rowcount
        return {"text": f"{s['amount']:,}원으로 " + ("새로 접수했습니다" if new else "접수하려 했지만 이미 있습니다")}
    with SqliteSaver.from_conn_string(path) as saver:
        app = line(saver, judge, file)
        print("처음:", app.invoke({}, on("A"))["text"], "· 데이터베이스", rows())
        past = next(s for s in app.get_state_history(on("A")) if s.next == ("file",))
        print("과거로 간다: 다음에 돌 노드", past.next, "· 상태의 글", past.values.get("text"), "· 데이터베이스", rows())
        there = app.update_state(past.config, {"amount": 52000})
        print("금액을 바꿔 다시:", app.invoke(None, there)["text"], "· 데이터베이스", rows())


def main() -> None:
    ways = {"twice": twice, "split": split, "save": save, "left": left, "back": back}
    match sys.argv[1:]:
        case ["_save", path, how]:
            one_save(path, how)
        case [name] if name in ways:
            with tempfile.TemporaryDirectory() as folder:
                ways[name](str(Path(folder) / "state.db"))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
