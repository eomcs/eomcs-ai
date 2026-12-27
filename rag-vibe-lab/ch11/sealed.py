"""봉인 문항으로 재고, 채점하고, 따라간다. 2판의 경로만 바꿔 끼우고 있던 프로그램을 그대로 쓴다.

uv run python -m rag11.sealed runner.py rag-v9 --evalset v2 --label sealed
uv run python -m rag11.sealed score.py evals/runs/<기록>.jsonl
uv run python -m rag11.sealed rag.steps evals/runs/<기록>.jsonl t01 1
"""
import runpy
import sys

import config

config.EVALSET_V2_PATH = config.HERE / "evals" / "sealed-rag.jsonl"
FILES, MODULES = ("runner.py", "score.py"), ("rag.steps", "rag.report", "rag.causes")

if __name__ == "__main__":
    sys.argv = sys.argv[1:]
    if not sys.argv or sys.argv[0] not in FILES + MODULES:
        sys.exit(f"쓰는 법: uv run python -m rag11.sealed <{' | '.join(FILES + MODULES)}> …")
    if sys.argv[0] in FILES:
        runpy.run_path(str(config.HERE / sys.argv[0]), run_name="__main__")
    else:
        runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
