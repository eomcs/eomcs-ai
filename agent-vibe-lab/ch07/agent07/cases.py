"""접수가 되풀이된 사례를 읽기 좋게 펼친다(에이전트 7장, 교재 제공). 까닭은 알려 주지 않는다.

uv run python -m agent07.cases             일곱 사례 모두
uv run python -m agent07.cases a2 a4       고른 것만
"""
import json
import sys

import config

PATH = config.HERE / "data" / "agent" / "again-v1.jsonl"


def told(row: dict) -> str:
    match row["type"]:
        case "task":
            return "작업 시작"
        case "model":
            return f"모델  {row['model']} · {row['attempt']}번째 모델의 {row['round']}번째 호출 · {row['stop_reason'] or '응답을 받지 못했다'}" + "".join(f" · {a['name']}({a['id']})을 부탁" for a in row["asked"])
        case "approval":
            return f"승인  {row['order_id']} · " + ("승인" if row["approved"] else "거절")
        case "resume":
            return f"재개  {row['how']} · {row['at']}에서"
        case "tool":
            by = "코드가 불렀다" if row["attempt"] == 0 else f"{row['attempt']}번째 모델의 {row['round']}번째 호출이 불렀다"
            return f"도구  {row['name']}({row['id']}) · {by} · {row['result']['refund_id']} · already={row['result']['already']}"
        case _:
            return f"멈춤  {row['reason']}"


def main() -> None:
    cases = [json.loads(line) for line in PATH.read_text(encoding="utf-8").splitlines()]
    if unknown := set(sys.argv[1:]) - {c["id"] for c in cases}:
        sys.exit(f"없는 사례: {', '.join(sorted(unknown))}\n{__doc__}")
    for c in cases:
        if len(sys.argv) > 1 and c["id"] not in sys.argv[1:]:
            continue
        tried = "실행 기록 없음" if c["attempts"] is None else " / ".join(f"시도 {a['try']}: {', '.join(a['tasks'])}" for a in c["attempts"])
        print(f"\n{c['id']} · {tried}")
        for row in c["lines"]:
            print(f"  {row['task_id']:<3} {row['step']} {told(row)}")


if __name__ == "__main__":
    main()
