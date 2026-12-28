"""정해 둔 순간에 끊는다(에이전트 7장, 교재 제공). 제품 코드는 이 파일을 모른다. 실행기와 테스트만 쓴다.

with cuts.at("커밋 뒤", die): ...        그 순간에 die()를 부른다. 프로세스를 끄거나(os._exit) 예외를 던진다
with cuts.at(None, die, log): ...       끊지 않고 쓰기만 센다

시도는 접수를 적으려 한 것과, 적으려다 이미 있는 접수를 돌려받은 것이다. 반영은 커밋한 것이다.

"승인 전"은 여기에 없다. 확인 화면이 떠 있을 때는 이미 멈춰 있으므로 그냥 끄면 된다.
"""
import json
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

import shop
from agent import shop_tools
from agent.courier import Courier
from conversation import Conversation

BEFORE, DURING, AFTER, SAVED, TALKING, COURIER = MOMENTS = ("쓰기 전", "커밋 전", "커밋 뒤", "상태 저장 뒤", "답하는 중", "택배사 뒤")


class Cut(BaseException):
    """한 프로세스 안에서 끊긴 것을 흉내 낸다. Exception이 아니므로 제품의 오류 처리가 받지 않는다."""


class Watched:
    """쓰는 연결을 감싼다. 환불 접수를 적으려 한 것과 커밋한 것을 센다."""

    def __init__(self, con, hit: Callable[[str], None], note: Callable[[str], None]) -> None:
        self._con, self._hit, self._note, self._wrote = con, hit, note, False

    def __getattr__(self, name: str):
        return getattr(self._con, name)

    def execute(self, sql: str, *rest):
        if "INSERT INTO refunds" in sql:
            self._wrote = True
            self._note("시도")
        return self._con.execute(sql, *rest)

    def __enter__(self):
        self._con.__enter__()
        return self

    def __exit__(self, *error):
        if self._wrote and error[0] is None:
            self._hit(DURING)
        done = self._con.__exit__(*error)
        if self._wrote and error[0] is None:
            self._note("반영")
            self._hit(AFTER)
        return done


@contextmanager
def at(moment: str | None, die: Callable[[], None], log: Path | None = None):
    """log를 주면 시도와 반영을 한 줄씩 적는다. 프로세스가 죽어도 남는다."""
    if moment is not None and moment not in MOMENTS:
        raise ValueError(f"모르는 순간: {moment}. 있는 것: {', '.join(MOMENTS)}")
    left, done = [moment], []

    def note(what: str) -> None:
        done.append(what)
        if log:
            with open(log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"일": what}, ensure_ascii=False) + "\n")

    def hit(now: str) -> None:
        if left == [now]:
            left.clear()                    # 한 번만 끊는다
            die()

    connect, put, add_turn, book = shop.connect_rw, SqliteSaver.put, Conversation.add_turn, Courier.book
    writes = {name: getattr(shop_tools, name) for name in ("cancel_order", "create_return")}

    def noticed(tool):
        def run(*args, **more):
            got = tool(*args, **more)
            if got["already"]:
                note("시도")
            return got
        return run

    def watched(*args, **more):
        hit(BEFORE)
        return Watched(connect(*args, **more), hit, note)

    def saved(self, *args, **more):
        got = put(self, *args, **more)
        if "반영" in done:                   # 접수한 노드가 끝나고 그 상태가 저장된 바로 뒤
            hit(SAVED)
        return got

    def talked(self, *args, **more):
        hit(TALKING)
        return add_turn(self, *args, **more)

    def booked(self, *args, **more):
        got = book(self, *args, **more)
        hit(COURIER)
        return got
    shop.connect_rw, SqliteSaver.put, Conversation.add_turn, Courier.book = watched, saved, talked, booked
    for name, tool in writes.items():
        setattr(shop_tools, name, noticed(tool))
    try:
        yield done
    finally:
        for name, tool in writes.items():
            setattr(shop_tools, name, tool)
        shop.connect_rw, SqliteSaver.put, Conversation.add_turn, Courier.book = connect, put, add_turn, book


def tries(log: Path) -> dict[str, int]:
    """{"시도": 적으려 한 횟수, "반영": 커밋한 횟수}."""
    lines = [json.loads(line)["일"] for line in Path(log).read_text(encoding="utf-8").splitlines()] if Path(log).exists() else []
    return {name: lines.count(name) for name in ("시도", "반영")}
