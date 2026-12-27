"""읽어서 고친 셈으로 나아진 문항과 나빠진 문항을 센다(RAG 10장, 교재 제공). 두 실행의 답을 모두 읽고 정한 뒤에 쓴다.

uv run python -m rag10.compare_cases 앞의_기록 뒤의_기록
"""
import sys
from collections import Counter
from pathlib import Path

from rag.causes import causes


def errors(path: Path) -> Counter:
    """문항마다 정말 틀린 답의 수. 맞는데 틀렸다고 센 답은 빼고, 우연히 맞은 답은 더한다."""
    _, wrong, doubt, _ = causes(path)
    if unread := sorted({r["case"] for r in wrong if r["cause"] == "읽어야 한다"} | {r["case"] for r in doubt if r["cause"] not in ("채점", "맞음")}):
        raise SystemExit(f"{path.name}: 읽고 정할 답이 남았다: {' '.join(unread)}")
    return Counter(r["case"] for r in wrong if r["cause"] != "채점") + Counter(r["case"] for r in doubt if r["cause"] == "채점")


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    before, after = (errors(Path(p)) for p in sys.argv[1:])
    for name, cases in (("나아진", before - after), ("나빠진", after - before)):      # Counter의 뺄셈은 0보다 큰 것만 남긴다
        print(f"{name} 문항 {len(cases)}개: {' '.join(sorted(cases)) or '없음'}")


if __name__ == "__main__":
    main()
