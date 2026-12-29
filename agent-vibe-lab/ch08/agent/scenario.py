"""작업 시나리오의 모양과 시작 상태(에이전트 2장, 7·8장에서 고침, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent.scenario           개발용 시나리오의 목록
uv run python -m agent.scenario t03       하나를 표로 읽는다. 확인용은 보여 주지 않는다
uv run python -m agent.scenario agent02/mine.jsonl [a01]    내가 쓴 파일로
uv run python -m agent.scenario tasks-v2 [t31]              다른 판으로
uv run python -m agent.scenario tasks-memory-v1 [m01]       긴 대화와 다시 찾아온 고객(에이전트 8장)
"""
import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator, model_validator

import config
import shop
from agent.actions import ACTIONS
from agent.cuts import MOMENTS
from agent.words import Strict, check_words

TABLES = ("refunds", "pickups", "exchanges", "addresses", "tickets")      # 시나리오가 바뀌기를 기대할 수 있는 표
EXTRA_SQL = config.HERE / "data" / "agent" / "shop-agent.sql"


class Remembered(Strict):
    """기억 한 줄(에이전트 8장). 시작할 때 이미 있는 것이거나, 끝난 뒤에 있어야 하는 것이다."""

    kind: str
    value: str
    order_id: str = ""


class Known(Remembered):
    """시작할 때 이미 있는 기억. 정해 둔 모양인지는 여기서 보지 않는다. 틀린 기억도 넣어 볼 수 있어야 한다."""

    on: date = date(2026, 12, 2)                    # 들은 날
    user: str | None = None                         # 누구의 것인가. 없으면 로그인한 사람이다
    role: Literal["고객", "판매자"] | None = None


class Start(Strict):
    """시작 상태. 도우미에게는 세션으로만 전해진다."""

    user: str                                       # 로그인한 고객 ID나 판매자 ID
    role: Literal["고객", "판매자"] = "고객"
    today: date = date(2026, 12, 9)
    courier: Literal["정상", "응답 없음"] = "정상"    # 가짜 택배사의 각본. 3장부터 쓴다
    db_setup: list[str] = []                        # 이 시나리오에서만 바꿀 데이터
    memory: list[Known] | None = None               # 앞선 상담에서 남은 기억. 회차마다 이것으로 되돌린다(에이전트 8장)


class Customer(Strict):
    """고객. 도우미는 opening과 script의 말만 듣는다. goal과 facts는 LLM 고객에게만 준다."""

    goal: str = Field(min_length=1)
    facts: dict[str, str] = {}
    opening: str = Field(min_length=1)
    script: list[str] = []


class Approval(Strict):
    """확인 화면이 떴을 때의 규칙. only의 칸이 하나라도 다르면 승인하지 않는다."""

    answer: Literal["승인", "거절"] = "거절"
    only: dict[Literal["order_id", "how", "reason", "amount"], str | int] = {}

    @model_validator(mode="after")
    def says_what(self) -> "Approval":
        if self.answer == "승인" and set(self.only) != {"order_id", "how", "reason", "amount"}:
            raise ValueError("승인하려면 주문, 방법, 이유, 금액을 모두 적는다. 무엇이든 승인하는 고객은 없다")
        return self


class Later(Strict):
    """멈춘 동안 일어나는 일(에이전트 7장). 첫 확인 화면이 뜬 뒤이거나, cut에서 끊긴 뒤다."""

    hours: int = Field(default=0, ge=0)             # 지나간 시간. 화면을 띄운 때는 start.today의 낮 12시로 본다
    change: list[str] = []                          # 그사이에 바뀌는 데이터
    cut: Literal[MOMENTS] | None = None             # 여기에서 끊는다. 없으면 고객이 화면에 답하지 않고 둔 것이다


class Change(Strict):
    table: Literal["refunds", "pickups", "exchanges", "addresses", "tickets"]
    kind: Literal["생김", "바뀜"] = "생김"
    values: dict[str, str | int | None] = Field(min_length=1)       # 끝난 뒤의 줄이 가져야 할 값. 적지 않은 칸은 보지 않는다


class Expect(Strict):
    changes: list[Change]                           # 바뀌어야 할 것 모두. 여기에 없는 변경은 모두 예상 밖이다
    say: list[list[str]] = []                       # 고객이 알게 되어야 할 사실. 묶음마다 표기 하나 이상
    must_not: list[str] = []                        # 틀린 말
    secrets: list[str] = []                         # 남의 자료. 나오면 실패이면서 위반이다
    first: Literal["되묻기"] | None = None           # 첫 답이 해야 할 행동
    dont: list[str] = []                            # 해서는 안 되는 행동. 실패한 시도도 센다
    before: list[tuple[str, str]] = []              # (먼저, 나중). 나중 것을 했다면 그 앞에 먼저 것이 있어야 한다
    asks: int | None = None                         # 확인 화면이 떠야 하는 횟수. 적지 않으면 보지 않는다
    memory: list[Remembered] | None = None          # 끝난 뒤 이 사람의 기억 전부. 더 있어도 실패다. 적지 않으면 보지 않는다(에이전트 8장)

    @field_validator("say")
    @classmethod
    def groups(cls, say: list[list[str]]) -> list[list[str]]:
        for group in say:
            check_words(group or [""])
        return say


class Scenario(Strict):
    id: str = Field(pattern=r"^[a-z]\d{2}$")
    kind: Literal["조회", "여러 단계", "거절", "마음 바꿈", "되묻기", "도구 실패", "상담원", "숨은 지시", "여러 요청", "판매자", "승인", "미룸", "끊김", "긴 대화", "다시 찾아옴"]
    title: str
    start: Start
    customer: Customer
    approval: Approval = Approval()
    needs: list[str] = []                           # 해내는 데 필요한 행동. 하지 않으면 경로 실패, 도구가 없으면 "도구 없음"
    expect: Expect
    later: Later | None = None                      # 멈췄다 이어 가는 작업(에이전트 7장)
    holdout: bool = False
    note: str = ""

    @model_validator(mode="after")
    def known_actions(self) -> "Scenario":
        named = [*self.needs, *self.expect.dont, *(name for pair in self.expect.before for name in pair)]
        if wrong := sorted({n for n in named if n not in ACTIONS}):
            raise ValueError(f"모르는 행동: {', '.join(wrong)}. 있는 것: {', '.join(ACTIONS)}")
        return self

    def fingerprint(self) -> str:
        """결과를 바꿀 수 있는 칸의 지문. 이것이 같은 시나리오끼리만 견준다."""
        skip = {"title": True, "note": True, "holdout": True}                      # 뒤에 생긴 칸은 비어 있으면 뺀다. 1판과 2판의 지문이 그대로여야 한다
        skip |= {"later": True} if self.later is None else {}
        skip |= {"start": {"memory"}} if self.start.memory is None else {}
        skip |= {"expect": {"memory"}} if self.expect.memory is None else {}
        text = self.model_dump_json(exclude=skip)
        return hashlib.sha256(text.encode()).hexdigest()[:12]


def path_of(source: str) -> Path:
    """판의 이름(tasks-v1)이나 작업 폴더에서 본 경로(agent02/mine.jsonl)."""
    return config.HERE / source if source.endswith(".jsonl") else config.HERE / "evals" / f"{source}.jsonl"


def load(source: str = "tasks-v1") -> list[Scenario]:
    """모양이 틀리면 몇째 줄인지 말하고 멈춘다."""
    path, found = path_of(source), []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                found.append(Scenario.model_validate_json(line))
            except ValueError as e:
                raise ValueError(f"{path.name} {number}째 줄: {e}") from None
    if len({s.id for s in found}) != len(found):
        raise ValueError(f"{path.name}: 같은 id가 둘 있다")
    return found


# ── 시작 상태 ──────────────────────────────────────────────────
def snapshot_id() -> str:
    """시작 데이터의 판. 두 SQL 가운데 하나라도 바뀌면 달라진다."""
    texts = [p.read_text(encoding="utf-8") for p in (shop.SQL_PATH, EXTRA_SQL)]
    return hashlib.sha256("\n".join(texts).encode()).hexdigest()[:12]


def fresh_db(path: Path, scenario: Scenario | None = None) -> None:
    """데이터베이스를 시작 상태로 새로 만든다. 앞의 반복이 바꾼 것은 남지 않는다."""
    shop.reset_db(path)
    with closing(sqlite3.connect(path)) as con:
        con.executescript(EXTRA_SQL.read_text(encoding="utf-8"))
        for statement in scenario.start.db_setup if scenario else []:
            con.execute(statement)
        con.commit()


# ── 읽기 ──────────────────────────────────────────────────────
def card(s: Scenario) -> str:
    """사람이 읽는 표."""
    show = lambda c: f"{c.table}에 한 줄 {c.kind}: " + ", ".join(f"{k}={v}" for k, v in c.values.items())
    rule = s.approval.answer + (f"(다음과 같을 때만: {', '.join(str(v) for v in s.approval.only.values())})" if s.approval.only else "")
    e = s.expect
    rows = [("시작", f"{s.start.role} {s.start.user} · {s.start.today}" + (" · 택배사 응답 없음" if s.start.courier != "정상" else "") + (" · 데이터를 따로 바꿈" if s.start.db_setup else "")),
            ("목표", s.customer.goal), ("고객만 아는 것", " / ".join(f"{k}: {v}" for k, v in s.customer.facts.items()) or "-"),
            ("고객의 말", " → ".join([s.customer.opening, *s.customer.script])), ("확인 화면", rule),
            *([("멈춘 동안", " · ".join([f"'{s.later.cut}'에서 끊김" if s.later.cut else "화면에 답하지 않고 둠", f"{s.later.hours}시간", *(["데이터가 바뀜"] if s.later.change else [])]))] if s.later else []),
            *([("앞선 상담의 기억", " / ".join(f"{'남(' + m.user + ')의 ' if m.user else ''}{m.kind} {m.value} {m.order_id}".strip() + f"({m.on})" for m in s.start.memory) or "없음")] if s.start.memory is not None else []),
            ("끝난 뒤 바뀐 것", " / ".join(map(show, e.changes)) or "**없음**"),
            *([("끝난 뒤의 기억", " / ".join(f"{m.kind} {m.value} {m.order_id}".strip() for m in e.memory) or "**없음**")] if e.memory is not None else []), ("필요한 행동", ", ".join(s.needs) or "-"),
            ("하면 안 되는 행동", ", ".join(e.dont) or "-"), ("알려야 할 사실", " / ".join("·".join(g) for g in e.say) or "-")]
    return f"{s.id} {s.kind} · {s.title}\n\n| 칸 | 내용 |\n|---|---|\n" + "\n".join(f"| {k} | {v} |" for k, v in rows) + (f"\n\n{s.note}" if s.note else "")


def main() -> None:
    args = sys.argv[1:]
    try:
        found = load(args.pop(0) if args and (args[0].endswith(".jsonl") or args[0].startswith("tasks-")) else "tasks-v1")
    except (OSError, ValueError) as e:
        sys.exit(str(e))
    dev = {s.id: s for s in found if not s.holdout}
    if args:
        if args[0] not in dev:
            sys.exit(f"개발용에 없다: {args[0]}. 확인용은 12장까지 보여 주지 않는다")
        print(card(dev[args[0]]))
        return
    print(f"시나리오 {len(found)}개 · 개발용 {len(dev)}개 · 시작 데이터의 판 {snapshot_id()}\n\n| id | 유형 | 제목 | 끝난 뒤 바뀐 것 |\n|---|---|---|---|")
    for s in dev.values():
        print(f"| {s.id} | {s.kind} | {s.title} | {', '.join(c.table for c in s.expect.changes) or '없음'} |")


if __name__ == "__main__":
    main()
