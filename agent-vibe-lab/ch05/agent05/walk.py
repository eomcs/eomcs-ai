"""같은 작업을 여러 번 실행한 길을 상태 그림 위에서 읽는다(에이전트 5장, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent05.walk                              지어낸 다섯 번. 종이의 그림 위에 펜으로 따라 그린다
uv run python -m agent05.walk --moves                      위의 길을 화살표로 바꾸고, 내 전이표에 없는 것에 ✗를 붙인다
uv run python -m agent05.walk <작업 기록>.jsonl t03 [--moves]     내 기록에서 시나리오 하나의 길
"""
import json
import sys
from pathlib import Path

import config

WALKS = config.HERE / "data" / "agent" / "walks-v1.jsonl"
STATE_OF = {"get_order": "주문 확인", "list_orders": "주문 확인", "calc_refund": "가능 판정", "list_pickup_slots": "수거 예약", "book_pickup": "수거 예약", "create_ticket": "상담원 이관"}
FILE = ("cancel_order", "create_return")


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def walk_of(turns: list[dict]) -> list[list[str]]:
    """턴마다 들른 상태. 도구가 알려 주는 것만 안다. 묻기만 하고 멈춘 턴은 빈 목록이다."""
    out = []
    for turn in turns:
        here = []
        for call in turn["tool_calls"]:
            here += ["승인 대기", *(["접수"] if call["error"] is None else [])] if call["name"] in FILE else [STATE_OF.get(call["name"], "그림에 없음")]
        out.append([s for i, s in enumerate(here) if i == 0 or here[i - 1] != s])
    return out


def draw(turns: list[dict]) -> str:
    lines = []
    for n, turn in enumerate(turns, 1):
        did = ", ".join(c["name"] + (f"✗{c['error']}" if c["error"] else "") for c in turn["tool_calls"]) or "(도구 없음)"
        lines.append(f"   턴 {n}  {did}")
    return "\n".join(lines)


def arrows(turns: list[dict]) -> tuple[list[str], list[str]]:
    """(화살표, 전이표로 설명되지 않는 화살표). 도구를 쓰지 않는 상태(사유, 사진, 금액 확정)는 기록에 없으므로 건너뛴 것을 용서한다."""
    from agent.flow import MOVES
    ways = {(a, b) for a, b, *_ in MOVES}
    silent = {"사유", "사진", "금액 확정"}

    def reach(a: str, b: str, seen=()) -> bool:
        return (a, b) in ways or any(m in silent and m not in seen and reach(m, b, (*seen, m)) for x, m in ways if x == a)
    stops = [(s, i) for turn in walk_of(turns) for i, s in enumerate(turn)]
    pairs = [(a, b) for (a, _), (b, i) in zip(stops, stops[1:]) if a != b and not (i == 0 and b == "주문 확인")]       # 새 턴을 처음부터 다시 걷는 것은 화살표가 아니다
    return [f"{a} → {b}" for a, b in pairs], [f"{a} → {b}" for a, b in pairs if not reach(a, b)]


def main() -> None:
    args = [a for a in sys.argv[1:] if a != "--moves"]
    if len(args) not in (0, 2):
        sys.exit(__doc__)
    try:
        lines = rows(Path(args[0]) if args else WALKS)
    except OSError as e:
        sys.exit(str(e))
    tries = [r for r in lines if r["type"] == "attempt" and (not args or r["case"] == args[1])]
    if not tries:
        sys.exit(f"그 시나리오의 기록이 없다: {args[1]}")
    for r in tries:
        print(f"{r['round']}번 · 턴 {len(r['turns'])} · 도구 {sum(len(t['tool_calls']) for t in r['turns'])}번")
        if "--moves" in sys.argv:
            all_, wrong = arrows(r["turns"])
            print("\n".join(f"   {'✗' if a in wrong else ' '} {a}" for a in all_))
        else:
            print(draw(r["turns"]))
    if not args:
        print("\n지어낸 길이다. 진짜 모델이 이렇게 한다는 뜻이 아니다")


if __name__ == "__main__":
    main()
