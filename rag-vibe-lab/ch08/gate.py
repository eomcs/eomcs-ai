"""문서를 찾을지 먼저 정하게 했다면(RAG 8장, 교재 제공). 다시 쓰기가 적어 둔 search 값을 답 평가셋 2판에 대어 센다. 개발용만 본다.

uv run python -m rag08.gate
"""
import json

import config
from evalset import load_version


def said(question: str, history: list) -> str:
    return "\n".join([line for t in history for line in (f"고객: {t.customer}", f"도우미: {t.assistant}")] + [f"마지막 질문: {question}"])


def main() -> None:
    rows = map(json.loads, filter(None, (config.HERE / "data" / "rewrites" / "talk.jsonl").read_text(encoding="utf-8").split("\n")))
    said_so = {r["input"]: r["output"]["search"] for r in rows}
    found = {"정상(찾을 필요가 없어 건너뜀)": [], "실패(필요한데 건너뜀)": [], "비용(필요 없는데 찾음)": [], "정상(필요해서 찾음)": []}
    for c in load_version("v2"):
        if c.holdout or (search := said_so.get(said(c.text, c.history))) is None:
            continue
        need = c.expected.docs.status != "검색 불필요"
        name = ("정상(필요해서 찾음)" if search else "실패(필요한데 건너뜀)") if need else ("비용(필요 없는데 찾음)" if search else "정상(찾을 필요가 없어 건너뜀)")
        found[name].append(c)
    print(f"개발용 {sum(map(len, found.values()))}문항")
    for name, cases in found.items():
        print(f"{name}: {len(cases)}개")
        if name.startswith(("실패", "비용")):
            for c in cases:
                print(f"    {c.id} [{c.expected.docs.status}] {c.text[:60]}")


if __name__ == "__main__":
    main()
