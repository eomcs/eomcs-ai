"""도구가 많아지면 무엇을 잃는가(에이전트 3장, 교재 제공). 질문마다 **첫 도구**만 고르게 한다. 도구를 실행하지 않는다.

uv run python -m agent03.choose                키 없이: 조건마다의 도구 수, 정의의 글자 수, 맞는 도구가 들어 있는 질문의 수
uv run python -m agent03.choose --real         진짜 API로 고르게 하고(질문 20 × 조건 5) evals/choose-runs/에 적는다
uv run python -m agent03.choose <기록>         적어 둔 기록을 다시 센다
"""
import json
import sys
from datetime import datetime
from pathlib import Path

import anthropic

import config
import llm
from agent import kit

QUESTIONS = config.HERE / "data" / "agent" / "choose-v1.jsonl"
DECOYS = config.HERE / "data" / "agent" / "decoys-v1.json"          # 정의만 있고 실행할 수 없는 도구 일곱
OUT = config.HERE / "evals" / "choose-runs"
# 앱이 알리는 사실. 질문 스물이 모두 같은 날 로그인한 고객의 것이다. 앞 과정의 함수 이름에 기대지 않으려고 글로 적었다
NOTE = "[앱 알림] 오늘은 2026-12-09(수)이다. 지난주는 2026-11-30(월)부터 2026-12-06(일)까지다. 고객은 로그인했다."
SEARCH = {"type": "tool_search_tool_bm25_20251119", "name": "tool_search_tool_bm25"}

FIVE = ("get_order", "list_orders", "calc_refund", "cancel_order", "create_return")
TEN = FIVE + ("list_pickup_slots", "book_pickup", "list_exchange_options", "create_exchange", "track_shipment")

# 코드가 고르는 묶음: 질문에 이 말이 있으면 이 도구를 더한다. 걸리는 말이 없으면 모두 준다
ALWAYS = ("get_order", "list_orders", "create_ticket")
GROUPS = {"환불": (("환불", "반품", "취소", "돌려"), ("calc_refund", "cancel_order", "create_return", "list_returns")),
          "수거": (("수거", "가지러", "기사"), ("list_pickup_slots", "book_pickup")),
          "교환": (("교환", "사이즈", "다른 색", "다시 받"), ("list_exchange_options", "create_exchange", "set_restock_alert")),
          "배송": (("배송", "택배", "도착", "어디"), ("track_shipment", "change_address", "get_delivery_policy")),
          "혜택": (("쿠폰", "하루플러스"), ("list_coupons", "get_membership"))}


def questions() -> list[dict]:
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines()]


def shelf() -> dict[str, dict]:
    """고객 도구 13개와 정의만 있는 7개."""
    return {d["name"]: d for d in kit.tools_for("고객").definitions() + json.loads(DECOYS.read_text(encoding="utf-8"))}


def picked(text: str) -> list[str]:
    """코드가 고른 묶음. 차례는 언제나 같다."""
    names = {n for words, tools in GROUPS.values() if any(w in text for w in words) for n in tools}
    return [n for n in shelf() if n in names or n in ALWAYS] if names else list(shelf())


def tools_of(setup: str, text: str) -> list[dict]:
    """이 조건에서 이 질문에 보내는 도구 정의."""
    all_ = shelf()
    if setup == "20개 + 도구 검색":           # 자주 쓰는 다섯은 처음부터 보이고, 나머지는 모델이 찾으면 붙는다
        return [SEARCH] + [d if n in FIVE else d | {"defer_loading": True} for n, d in all_.items()]
    names = {"5개": FIVE, "10개": TEN, "20개": tuple(all_), "코드가 고른 묶음": tuple(picked(text))}[setup]
    return [all_[n] for n in names]


SETUPS = ("5개", "10개", "20개", "20개 + 도구 검색", "코드가 고른 묶음")


def names_in(tools: list[dict]) -> set[str]:
    return {t["name"] for t in tools}


def size(tools: list[dict]) -> int:
    """처음부터 보이는 정의의 글자 수. 미뤄 둔 것은 세지 않는다."""
    return len(json.dumps([t for t in tools if not t.get("defer_loading")], ensure_ascii=False))


def ask(setup: str, q: dict, client: anthropic.Anthropic | None = None) -> dict:
    """모델을 한 번 부르고, 처음 고른 도구를 적는다. 글로만 답했으면 null이다."""
    tools = tools_of(setup, q["text"])
    result = llm.call([{"role": "user", "content": q["text"]}, {"role": "system", "content": NOTE}], system=kit.system("always"), purpose="choose", client=client,
                      tools=tools, tool_choice={"type": "auto"}, output_config={"effort": config.EFFORT})
    first = next((b.name for b in result.message.content if b.type == "tool_use"), None)
    return {"setup": setup, "id": q["id"], "first": first, "possible": bool(names_in(tools) & set(q["accept"])), "right": first in q["accept"],
            "searched": any(b.type == "server_tool_use" for b in result.message.content), "tools": len(names_in(tools) - {SEARCH["name"]}), "chars": size(tools),
            "input_tokens": result.input_tokens, "cost_krw": result.cost_krw}


def free() -> None:
    qs = questions()
    print("조건 | 도구 수 | 처음에 보이는 정의(글자) | 맞는 도구가 있는 질문")
    for setup in SETUPS:
        rows = [(tools_of(setup, q["text"]), q) for q in qs]
        counts = [len(names_in(t) - {SEARCH["name"]}) for t, _ in rows]
        lost = [q["id"] for t, q in rows if not names_in(t) & set(q["accept"])]
        many = f"{counts[0]}" if len(set(counts)) == 1 else f"평균 {sum(counts) / len(counts):.1f}"
        print(f"{setup} | {many} | {round(sum(size(t) for t, _ in rows) / len(rows)):,} | {len(qs) - len(lost)}/{len(qs)}" + (f"  없음: {', '.join(lost)}" if lost else ""))


def report(rows: list[dict]) -> None:
    print("조건 | 맞게 고름 | 맞는 도구가 있는 질문 가운데 | 입력 토큰(평균) | 비용(원)")
    for setup in SETUPS:
        mine = [r for r in rows if r["setup"] == setup]
        can = [r for r in mine if r["possible"]]
        if mine:
            print(f"{setup} | {sum(r['right'] for r in mine)}/{len(mine)} | {sum(r['right'] for r in can)}/{len(can)} | {sum(r['input_tokens'] for r in mine) / len(mine):,.0f} | {sum(r['cost_krw'] for r in mine):.1f}")
            if wrong := [f"{r['id']}→{r['first'] or '글로만 답함'}" for r in can if not r["right"]]:
                print(f"    틀린 것: {', '.join(wrong)}")


def main() -> None:
    match sys.argv[1:]:
        case []:
            free()
        case ["--real"]:
            config.MAX_CALLS_PER_RUN = len(SETUPS) * len(questions())
            OUT.mkdir(parents=True, exist_ok=True)
            path = OUT / f"{datetime.now():%Y%m%d-%H%M%S}.jsonl"
            rows = []
            with path.open("w", encoding="utf-8") as f:
                for setup in SETUPS:
                    for q in questions():
                        rows.append(ask(setup, q))
                        f.write(json.dumps(rows[-1], ensure_ascii=False) + "\n")
                        f.flush()
            report(rows)
            print(f"기록: {path.relative_to(config.HERE)}")
        case [path]:
            report([json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()])
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
