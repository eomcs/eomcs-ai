"""내 경로 기록을 OpenTelemetry의 이름으로 옮겨 본다(에이전트 12장, 교재 제공). 아무 데도 보내지 않는다.

uv run python -m agent12.spans <경로 기록>.jsonl              첫 작업을 나무로
uv run python -m agent12.spans <경로 기록>.jsonl <작업 ID>    그 작업을

이름은 2026-12-29에 open-telemetry/semantic-conventions-genai에서 확인했다. 아직 Development 단계라 바뀔 수 있다.
고객의 말과 도구의 입력, 결과는 옮기지 않는다. 표준도 그것을 기본으로 남기지 말라고 한다.
"""
import json
import sys
from pathlib import Path


def spans(lines: list[dict]) -> list[dict]:
    """경로의 줄 → 구간. 턴 하나가 invoke_agent이고, 그 아래에 모델 호출(chat)과 도구(execute_tool)가 있다."""
    task = lines[0]
    out = [{"name": f"invoke_agent {task['version']}", "parent": None, "gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": task["version"], "lab.task_id": task["task_id"]}]
    for row in lines[1:]:
        if row["type"] == "model":
            out.append({"name": f"chat {row['model']}", "parent": 0, "gen_ai.operation.name": "chat", "gen_ai.provider.name": "anthropic", "gen_ai.request.model": row["model"],
                        "gen_ai.usage.input_tokens": row["input_tokens"], "gen_ai.usage.output_tokens": row["output_tokens"],
                        "gen_ai.usage.cache_read.input_tokens": row["cache_read_tokens"], "gen_ai.response.finish_reasons": [row["stop_reason"]], "lab.cost_usd": row["cost_usd"]})
        elif row["type"] == "tool":
            out.append({"name": f"execute_tool {row['name']}", "parent": 0, "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": row["name"], "gen_ai.tool.call.id": row["id"],
                        "error.type": row["error"], "lab.risk": row["risk"]})
        elif row["type"] in ("approval", "stop"):
            out[0][f"lab.{row['type']}"] = row["reason"] if row["type"] == "stop" else row["approved"]
    return out


def main() -> None:
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    rows = [json.loads(line) for line in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows or "task_id" not in rows[0]:
        raise SystemExit("경로 기록이 아니다. evals/paths/나 logs/eval-fake/paths/의 파일을 넣는다")
    id = sys.argv[2] if len(sys.argv) == 3 else rows[0]["task_id"]
    if not (mine := [r for r in rows if r["task_id"] == id]):
        raise SystemExit(f"그런 작업이 없다: {id}")
    for s in spans(mine):
        pad = "" if s["parent"] is None else "  "
        print(f"{pad}{s['name']}")
        for key, value in s.items():
            if key not in ("name", "parent") and value is not None:
                print(f"{pad}    {key} = {value}")


if __name__ == "__main__":
    main()
