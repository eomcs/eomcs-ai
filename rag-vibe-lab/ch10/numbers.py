"""보고서의 숫자를 기록과 견준다(RAG 10장, 교재 제공). 고치지 않고 의심스러운 줄만 보인다.

uv run python -m rag10.numbers report.md rag10/runs     15초쯤 걸린다

줄마다 본다: ① 분수나 비율이 있는데 실행 ID가 없다 ② 그런 실행이 없다 ③ 그 실행의 개발용 표에 없는 분수다
④ 재지 않은 것(값, 시간)을 숫자나 단정으로 적었다. ID는 전체를 적거나 가운데의 네 글자(b969)만 적어도 된다.
여기에 걸리지 않았다고 맞는 숫자는 아니다. 있는 숫자를 엉뚱한 자리에 쓴 것은 사람이 찾는다.
"""
import re
import sys
from pathlib import Path

from evalset import load_version, version_of
from rag.versus import versus
from score import grade_run, load_run, tally

UNMEASURED, PRICE = "미측정", "답 하나의 값"
FRACTION, RATE = re.compile(r"\d+/\d+"), re.compile(r"\d+(?:\.\d+)?%(?!p)")
CLAIMS = re.compile(r"(비용|값|요금|속도|응답 시간|지연|첫 글자).{0,25}(줄|늘|빨라|느려|절감|개선|낮|단축|싸|저렴)")


def table_of(path: Path, holdout: bool) -> dict[str, str]:
    """rag.versus의 표에서 이 실행의 칸. 약속 20-3에 적힌 표의 모양만 쓴다. 견줄 둘이 있어야 하므로 같은 실행을 두 번 준다."""
    rows = [line.strip().strip("|").split("|") for line in versus([path, path], holdout=holdout).splitlines() if line.startswith("|")]
    table = {cells[0].strip(" *"): cells[-1].strip() for cells in rows[2:]}
    if not any(name.startswith(PRICE) for name in table):
        raise SystemExit(f"rag.versus의 표에 '{PRICE}'으로 시작하는 줄이 없다. 약속 20-3의 표와 견준다")
    return table


def facts(path: Path) -> tuple[str, set[str], bool]:
    """실행 하나의 ID, 표에 나오는 분수 모두, 값과 시간을 쟀는가."""
    run = load_run(path)
    cases = load_version(version_of(run.meta))
    rows, _ = grade_run(run, cases, reviews=False)
    found, timed = set(), True
    for holdout in (False, True):
        part = [r for r in rows if r.case.holdout == holdout]
        if part:
            table = table_of(path, holdout)
            found |= set(FRACTION.findall(" ".join(table.values())))
            timed = timed and all(UNMEASURED not in cell for name, cell in table.items() if name.startswith(PRICE))
        if not holdout:                                           # 문항의 성적은 개발용만
            found |= {f"{t.success}/{t.answers}" for id in {r.case.id for r in part} for t in [tally(r for r in part if r.case.id == id)]}
    return run.meta["run_id"], found, timed


def main() -> None:
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    runs = {id: (found, timed) for id, found, timed in map(facts, sorted(Path(sys.argv[2]).glob("*.jsonl")))}
    short = {id.split("-")[2]: id for id in runs}
    bad = 0
    header: list[str] = []
    for n, line in enumerate(Path(sys.argv[1]).read_text(encoding="utf-8").splitlines(), 1):
        full = re.findall(r"\d{8}-\d{6}-[0-9a-f]{4}(?:-[\w-]+)?", line)
        ids = [i for i in runs if i in line] + [short[s] for s in re.findall(r"\b[0-9a-f]{4}\b", line) if s in short]
        header = [] if not line.startswith("|") else header or ids      # 표는 머리줄의 ID를 물려받는다
        ids, numbers, says = ids or header, FRACTION.findall(line), []
        if unknown := [f for f in full if f not in runs]:
            says.append(f"없는 실행: {' '.join(unknown)}")
        if (numbers or RATE.search(line)) and not ids:
            says.append("숫자에 실행 ID가 없다")
        elif wrong := [x for x in numbers if not any(x in runs[i][0] for i in ids)]:
            says.append(f"그 실행의 표에 없는 분수: {' '.join(wrong)}")
        if (hit := CLAIMS.search(line)) and UNMEASURED not in line and "어림" not in line and not any(runs[i][1] for i in ids or runs):
            says.append(f"재지 않은 것을 단정했다: '{hit.group(0)}'")
        if says:
            bad += 1
            print(f"{n}번째 줄: {line.strip()[:90]}\n    " + "\n    ".join(says))
    print(f"\n의심스러운 줄 {bad}개. 나머지 숫자가 맞다는 뜻은 아니다")


if __name__ == "__main__":
    main()
