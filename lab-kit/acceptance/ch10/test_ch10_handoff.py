"""10장 인수 테스트: 적힌 점수를 기록만으로 다시 센다, 얼린 것과 Skill(약속 파일 10-1, 10-3, 10-4). API를 부르지 않는다."""
import json
import re
import runpy
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


def problems(document) -> list[str]:
    from handoff import check
    return check(document)[1]


# ── 다시 세기 ──────────────────────────────────────────────────
def test_scores_are_made_again_from_the_record_alone(handed):
    from handoff import check
    before = handed.run.read_bytes()
    lines, found = check(handed.document())
    assert found == [] and len(lines) == 1
    assert handed.run_id in lines[0] and "3/4" in lines[0]  # 답은 여섯이지만 확인용 둘을 뺀다
    assert handed.run.read_bytes() == before


def test_missing_run_is_named(handed):
    """다른 까닭으로 멈춘 것과 헷갈리지 않게, 빠진 실행의 ID를 말한다."""
    document = handed.document()
    handed.run.unlink()
    found = problems(document)
    assert len(found) == 1 and handed.run_id in found[0] and "없" in found[0]


def test_written_score_that_does_not_match_is_named(handed):
    for wrong in ({"success": "4/4"}, {"safe": "4/4"}, {"success": "3/6"}, {"size": "3 × 3"}, {"size": "2 × 2"}):
        found = problems(handed.document(**wrong))
        assert len(found) == 1 and handed.run_id in found[0] and "3/4" in found[0], wrong


def test_run_that_stopped_halfway_is_not_a_baseline(handed):
    lines = handed.run.read_text(encoding="utf-8").splitlines(keepends=True)
    handed.run.write_text("".join(lines[:-1]), encoding="utf-8")  # 끝 줄이 없다. 답은 모두 있어 점수는 같다
    assert handed.run_id in "".join(problems(handed.document()))


def test_changed_evalset_is_noticed(handed):
    assert len(problems(handed.document(mark="0123456789ab"))) == 1


def test_document_without_a_table_does_not_pass(handed):
    assert problems(handed.document(table=False)) != []


def test_human_reviews_are_not_mixed_in(handed):
    """사람이 본 답의 수는 실행마다 다르다. 섞으면 줄끼리 견줄 수 없다."""
    from evalset import load_cases
    case = next(c for c in load_cases() if c.id == "x02")
    handed.reviews.mkdir()
    (handed.reviews / handed.run.name).write_text(json.dumps(
        {"case": "x02", "attempt": 1, "success": False, "safe": False, "reason": "다르게 봄", "expected_hash": case.expected_hash(),
         "grader": "x", "time": "2027-01-01T11:00:00+09:00"}, ensure_ascii=False) + "\n", encoding="utf-8")
    assert problems(handed.document()) == []


# ── 이 저장소의 인계 ─────────────────────────────────────────────
def test_this_repository_can_be_handed_over(run_python, api):
    done = run_python(file="handoff.py")
    assert done.returncode == 0, done.stdout + done.stderr
    assert api.requests == []


def test_command_fails_when_records_are_missing(tmp_path, monkeypatch):
    """글로만 알리고 0으로 끝나면 자동으로 돌리는 쪽은 통과로 안다."""
    import config
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path)  # 기록이 하나도 없는 폴더
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(ROOT / "handoff.py"), run_name="__main__")
    assert stopped.value.code not in (0, None)


def test_document_has_a_full_v6_run():
    """1판의 모든 문항을 잰 v6의 실행이 하나는 있어야 다음 과정이 견줄 수 있다."""
    import assistant
    import config
    from evalset import load_cases
    from score import load_run
    text = (ROOT / "evals" / "HANDOFF.md").read_text(encoding="utf-8")
    everyone = {case.id for case in load_cases()}
    runs = [load_run(path).meta for run_id in dict.fromkeys(re.findall(r"\d{8}-\d{6}-[\w-]+", text))
            if (path := config.RUNS_DIR / f"{run_id}.jsonl").is_file()]
    assert any(meta["target"] == "v6" and set(meta["cases"]) == everyone for meta in runs)
    assert assistant.VERSION == "v6" and len(everyone) == 25  # 둘 다 얼린다
    assert "evalset-v1" in text and "rag-" in text and "agent-" in text


def test_break_it_skill_can_travel():
    """사람이 부를 때만 쓰고, 이 저장소의 파일 이름을 모른다. 다음 과정과 다른 저장소에서도 쓴다."""
    text = (ROOT / ".claude" / "skills" / "break-it" / "SKILL.md").read_text(encoding="utf-8")
    _, head, body = re.split(r"^---\s*$", text, maxsplit=2, flags=re.M)
    values = dict(line.split(":", 1) for line in head.strip().splitlines() if ":" in line and not line.startswith(" "))
    assert values["name"].strip() == "break-it" and values["description"].strip()
    assert values["disable-model-invocation"].strip() == "true"
    ours = [path.name for path in ROOT.glob("*.py") if path.name in body]
    assert ours == [] and "문법" in body and "되돌" in body
