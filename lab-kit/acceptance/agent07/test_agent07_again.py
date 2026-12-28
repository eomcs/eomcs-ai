"""약속 28-6: 되풀이한 까닭을 근거로만 가른다."""
import json
from copy import deepcopy
from pathlib import Path

import pytest

WHY = {"a1": "모델의 잘못", "a2": "중단 뒤 복구", "a3": "폴백", "a4": "고객의 재요청", "a5": "실행기의 재시도", "a6": "원인 미확인", "a7": "원인 미확인"}


@pytest.fixture
def cases():
    lines = Path("data/agent/again-v1.jsonl").read_text(encoding="utf-8").splitlines()
    return {c["id"]: c for c in map(json.loads, lines)}


@pytest.mark.parametrize("id", WHY)
def test_the_seven_cases(cases, id):
    from agent.again import CAUSES, cause
    assert cause(cases[id]["lines"], cases[id]["attempts"]) == WHY[id] and WHY[id] in CAUSES and len(CAUSES) == 6


def test_the_call_id_proves_nothing(cases):
    from agent.again import cause
    for id, case in cases.items():
        lines = deepcopy(case["lines"])
        for n, line in enumerate(lines):
            if line["type"] == "tool":
                line["id"] = "same"
        assert cause(lines, case["attempts"]) == WHY[id], id


def test_two_in_one_breath_is_not_ignoring_a_success(cases):
    """한 번의 응답에서 둘을 요청했다. 앞의 성공을 본 적이 없다."""
    from agent.again import cause
    lines = deepcopy(cases["a1"]["lines"])
    for line in lines:
        if line["type"] == "tool":
            line["round"] = 1
    assert cause(lines, cases["a1"]["attempts"]) == "원인 미확인"


def test_another_order_is_not_again(cases):
    from agent.again import cause
    lines = deepcopy(cases["a1"]["lines"])
    first = next(line for line in lines if line["type"] == "tool")
    first["result"]["order_id"] = first["input"]["order_id"] = "20261203-1188"
    assert cause(lines, cases["a1"]["attempts"]) == "원인 미확인"


def test_a_real_recovery_is_seen_in_the_real_path(talk):
    from agent import cuts
    from agent.again import cause
    from agent07_help import ASK_CANCEL, CANCEL

    def die():
        raise cuts.Cut
    first = talk.ask(ASK_CANCEL, CANCEL)
    with pytest.raises(cuts.Cut), cuts.at("커밋 뒤", die):
        talk.resume("승인", screen=first.screen)
    done = talk.resume("이어서")
    assert cause(done.path) == "중단 뒤 복구"
