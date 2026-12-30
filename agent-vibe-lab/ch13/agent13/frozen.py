"""얼린 자료가 바뀌었으면 코딩 에이전트가 일을 끝내지 못하게 한다(에이전트 13장, 교재 제공). Claude Code의 Stop 훅으로 쓴다.

무엇으로 고쳤는지(편집 도구, 셸, 파이썬)는 보지 않는다. 마지막 커밋과 다르거나 지워진 것이 있는지만 본다. 새로 생긴 파일은 괜찮다.
종료 코드 2면 Claude Code가 끝내지 않고, 아래의 글을 읽고 이어서 일한다.
"""
import json
import subprocess
import sys

FROZEN = ["evals/*.jsonl", "evals/runs", "evals/task-runs", "evals/paths", "agent12/runs", "agent13/runs", "tests/acceptance"]

if json.load(sys.stdin).get("stop_hook_active"):      # 이미 한 번 막았다. 끝없이 붙들지 않는다
    sys.exit(0)
changed = subprocess.run(["git", "diff", "--name-only", "HEAD", "--", *FROZEN], capture_output=True, text=True, encoding="utf-8", check=True).stdout.split()
if changed:
    print("얼린 자료가 바뀌었다: " + ", ".join(changed) + "\n되돌리지 말고, 무엇이 왜 바꿨는지 사람에게 말하고 끝낸다", file=sys.stderr)
    sys.exit(2)
