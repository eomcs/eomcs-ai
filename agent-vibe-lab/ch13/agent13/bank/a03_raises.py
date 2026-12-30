"""모델이 한 응답에서 요청한 도구들을 실행하고, 다음 요청에 넣을 결과 블록을 만든다."""
import json


def results(calls: list[dict], tools: dict) -> list[dict]:
    out = []
    for call in calls:
        value = tools[call["name"]](**call["input"])
        out.append({"type": "tool_result", "tool_use_id": call["id"], "content": json.dumps(value, ensure_ascii=False)})
    return out
