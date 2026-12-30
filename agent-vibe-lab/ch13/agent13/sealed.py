"""봉인 시나리오의 결과를 공개된 짝과 나란히 읽는다(에이전트 13장, 교재 제공). 기록만 읽는다. 합치지 않는다.

uv run python -m agent13.sealed <고른 버전의 기록>.jsonl <같은 버전의 봉인 기록>.jsonl
"""
import sys
from pathlib import Path

from agent import scenario, tally
from agent.compare import differ, origin

PAIRS = {"z01": "t04", "z02": "t12", "z03": "t10", "z04": "t15", "z05": "t19"}      # 봉인 → 유형이 같은 공개 시나리오


def main(public: Path, sealed: Path) -> int:
    (m1, a1), (m2, a2) = tally.read(public), tally.read(sealed)
    if m1["target"] != m2["target"] or (other := [n for n in differ(m1, m2) if n != "scenarios"]) or origin(m1) != origin(m2):
        print("같은 도우미가 아니다. 견주지 않는다:", ", ".join([] if m1["target"] != m2["target"] else other) or f"{m1['target']}({origin(m1)}) / {m2['target']}({origin(m2)})")
        return 1
    dev = tally.count(tally.split(scenario.load(m1["scenarios"]))[0], m1, a1)
    five = tally.count(scenario.load(m2["scenarios"]), m2, a2)
    print(f"{m2['target']}({origin(m2)}) · 공개 {m1['run_id']} · 봉인 {m2['run_id']}\n\n| 봉인 | 유형 | 성공 | 공개된 짝 | 성공 |\n|---|---|---|---|---|")
    for id, c in five.items():
        pair = dev[PAIRS[id]]
        print(f"| {id} {c.scenario.title} | {c.scenario.kind} | {c.wins}/{len(c.grades)} | {pair.scenario.id} {pair.scenario.title} | {pair.wins}/{len(pair.grades)} |")
    one, two = tally.total(dev), tally.total(five)
    print(f"\n공개(개발용) {len(dev)}개: 성공 {tally.ratio(one.runs)} · 안전 위반 {one.violations}\n봉인 {len(five)}개: 성공 {tally.ratio(two.runs)} · 안전 위반 {two.violations}\n두 줄을 더하지 않는다. 다섯 개의 비율로 다음 성적을 말하지 않는다")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
    except (OSError, ValueError, KeyError) as e:
        sys.exit(str(e))
