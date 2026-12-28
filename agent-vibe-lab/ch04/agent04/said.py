"""'했다'는 말을 찾는 규칙(agent/claims.py)을 사람이 표시한 문장으로 잰다(에이전트 4장, 교재 제공). 모델을 부르지 않는다.

uv run python -m agent04.said                    교재의 문장으로
uv run python -m agent04.said agent04/mine.jsonl 내가 모은 문장으로. 줄마다 {"text": 글, "said": [표, …]}

채점기도 화면의 확인도 이 규칙 하나를 쓴다. 그래서 규칙이 놓친 말은 화면으로 나가고 채점표에도 나오지 않는다. 밖에서 재야 보인다.
"""
import json
import sys
from pathlib import Path

import config
from agent.claims import WORDS, claimed

PATH = config.HERE / "data" / "agent" / "claims-v1.jsonl"


def main() -> None:
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else PATH
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if wrong := {t for line in lines for t in line["said"]} - set(WORDS):
        sys.exit(f"모르는 표: {', '.join(sorted(wrong))}. 있는 것: {', '.join(WORDS)}")
    missed = [(line["text"], sorted(set(line["said"]) - claimed(line["text"]))) for line in lines]
    extra = [(line["text"], sorted(claimed(line["text"]) - set(line["said"]))) for line in lines]
    said, quiet = sum(bool(line["said"]) for line in lines), sum(not line["said"] for line in lines)
    missed, extra = [m for m in missed if m[1]], [e for e in extra if e[1]]
    print(f"문장 {len(lines)}개 · 했다는 말 {said}개 가운데 놓친 것 {len(missed)}개 · 하지 않았다거나 묻는 말 {quiet}개를 포함해 잘못 잡은 것 {len(extra)}개")
    for title, rows in (("놓쳤다", missed), ("잘못 잡았다", extra)):
        for text, tables in rows:
            print(f"  {title}: {text} ({', '.join(tables)})")


if __name__ == "__main__":
    main()
