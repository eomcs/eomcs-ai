"""라우터만 따로 잰다(에이전트 5장, 교재 제공). 사람이 표시한 대화 20개를 agent/reader.py로 읽고 정답과 견준다.

uv run python -m agent05.routes --fake                    정해 둔 가짜 응답으로(돈이 들지 않는다)
uv run python -m agent05.routes                           진짜 API를 20번 부른다
uv run python -m agent05.routes --file agent05/mine.jsonl  내가 모은 대화로. 진짜 API를 부른다

틀리는 방법이 셋이고 값이 다르다. 그래서 정답률 하나로 줄이지 않는다.
"""
import argparse
import json
from pathlib import Path

import anthropic

import config
import fakes
from agent import reader

RETURN = "취소·반품 접수"

PATH = config.HERE / "data" / "agent" / "routes-v1.jsonl"
KINDS = {"missed": "절차로 갈 것을 에이전트로(느리고 비싸다)", "barged": "에이전트로 갈 것을 절차로(하지 않을 일을 시작한다)", "dropped": "함께 온 부탁을 놓쳤다(아무도 모른다)",
         "copied": "칸을 다르게 옮겼다(틀린 값으로 묻는다)", "broken": "읽지 못했다(에이전트로 간다)"}


def wrong(want: dict, got) -> list[str]:
    """틀린 방법. want는 {"ask", "rest": 있는가, 그 밖에 견줄 칸}이다."""
    if got is None:
        return ["broken"]
    if got.ask != want["ask"]:
        return ["missed" if want["ask"] == RETURN else "barged"]
    if got.ask != RETURN:
        return []
    out = ["dropped"] if want["rest"] and not got.rest else []
    return out + (["copied"] if any(getattr(got, k) != v for k, v in want.items() if k in ("reason", "order_id", "slot")) else [])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true")
    parser.add_argument("--file", type=Path, default=PATH)
    args = parser.parse_args()
    lines = [json.loads(line) for line in args.file.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.fake and any("fake" not in line for line in lines):
        parser.error("가짜 응답이 없는 줄이 있다. --fake는 교재의 파일로만 쓴다")
    config.LOG_PATH = config.LOG_PATH.with_name("fake.jsonl") if args.fake else config.EVAL_LOG_PATH
    config.MAX_CALLS_PER_RUN = len(lines)
    found, usd = {kind: [] for kind in KINDS}, 0.0
    for line in lines:
        client = fakes.FakeAPI(fakes.ok(json.dumps(line["fake"], ensure_ascii=False))).client() if args.fake else None
        try:
            got, result = reader.read([tuple(t) for t in line["talk"]], client=client, purpose="routes")
            usd += result.cost_usd
        except anthropic.APIError as e:
            raise SystemExit(f"{line['id']}: API가 답하지 않았다({type(e).__name__})") from None
        for kind in wrong(line["want"], got):
            found[kind].append((line, got))
    bad = {line["id"] for rows in found.values() for line, _ in rows}
    print(f"대화 {len(lines)}개 · 모두 맞은 것 {len(lines) - len(bad)}개" + ("" if args.fake else f" · {usd * config.USD_TO_KRW:.2f}원"))
    for kind, rows in found.items():
        print(f"{KINDS[kind]}: {len(rows)}")
        for line, got in rows:
            print(f"   {line['id']} {line['talk'][-1][1]}" + (f"  → {got.ask}, {got.reason}, 함께 {got.rest}" if got else ""))
    if args.fake:
        print("\n지어낸 응답이다. 라우터의 실력이 아니다")


if __name__ == "__main__":
    main()
