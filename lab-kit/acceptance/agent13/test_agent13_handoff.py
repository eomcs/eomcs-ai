"""인계 문서에 적힌 작업 시나리오의 점수를 기록만으로 다시 센다(약속 34-2). 모델도 작업용 데이터베이스도 부르지 않는다."""
import json

import pytest

MEANING = "문을 넷 세운 도우미"


def test_the_score_is_made_again_from_the_records(handed):
    """개발용만, 유효한 실행을 분모로 센다. 확인용을 넣으면 5/6이 된다."""
    found = handed.read(handed.row())
    assert found.problems == []
    assert any(handed.run_id in line and "3/4" in line for line in found.lines)


@pytest.mark.parametrize("wrong", [{"wins": "4/4"}, {"wins": "5/6"}, {"size": "3 × 2"}, {"size": "2 × 3"}, {"counts": "무효 0 · 위반 1"}, {"counts": "무효 1 · 위반 0"}])
def test_a_wrong_number_is_named(handed, wrong):
    [problem] = handed.problems(handed.row(**wrong))
    assert handed.run_id in problem and "3/4" in problem


# ── 빠진 기록 ───────────────────────────────────────────────────
def test_a_missing_run_names_the_id_and_what_is_lost(handed):
    handed.path.unlink()
    lost = [p for p in handed.problems(handed.row()) if handed.run_id in p]
    assert len(lost) == 1 and MEANING in lost[0] and "없" in lost[0]


def test_a_missing_path_record_names_the_id_and_what_is_lost(handed):
    """점수는 실행 기록만으로 나온다. 그래도 무엇을 부르며 갔는지는 다시 따라갈 수 없다."""
    handed.steps.unlink()
    found = handed.read(handed.row())
    assert len(found.problems) == 1 and handed.run_id in found.problems[0] and MEANING in found.problems[0] and "경로" in found.problems[0]
    assert any("3/4" in line for line in found.lines)


def test_a_path_with_a_hole_is_noticed(handed):
    """파일은 있지만 작업 하나의 모델 호출 한 줄이 빠졌다."""
    lines = handed.steps.read_text(encoding="utf-8").splitlines(keepends=True)
    hole = next(i for i, x in enumerate(lines) if json.loads(x)["task_id"] == "task-t02-1" and json.loads(x)["type"] == "model")
    handed.steps.write_text("".join(lines[:hole] + lines[hole + 1:]), encoding="utf-8")
    [problem] = handed.problems(handed.row())
    assert handed.run_id in problem and "task-t02-1" in problem


def test_the_other_rows_are_still_counted(handed):
    gone = handed.row().replace(handed.run_id, "20261229-120000-bbbb-agent-y").replace(MEANING, "사라진 것")
    found = handed.read(gone, handed.row())
    [problem] = found.problems
    assert "20261229-120000-bbbb-agent-y" in problem and "사라진 것" in problem
    assert any(handed.run_id in line for line in found.lines)


# ── 믿을 수 있는 기록인가 ────────────────────────────────────────────
def test_a_stopped_run_is_not_a_baseline(handed):
    handed.write(end=False)
    assert handed.run_id in " ".join(handed.problems(handed.row()))


def test_an_erased_run_cannot_be_counted(handed):
    handed.write(more=[{"type": "erased", "case": "t01"}])
    problems = " ".join(handed.problems(handed.row()))
    assert handed.run_id in problems and "재채점 불가" in problems


def test_a_fake_run_is_not_a_baseline(handed):
    handed.write(settings={"version": "agent-x", "fake": True})
    [problem] = handed.problems(handed.row())
    assert handed.run_id in problem and "가짜" in problem


def test_a_changed_scenario_is_named(handed):
    from agent.scenario import Scenario
    handed.write_scenarios([handed.cases[0], Scenario.model_validate(handed.cases[1].model_dump(mode="json") | {"title": "고친 제목"} | {"expect": handed.cases[1].expect.model_dump(mode="json") | {"say": [["1원"]]}}), handed.cases[2]])
    problems = " ".join(handed.problems(handed.row()))
    assert handed.run_id in problems and "t02" in problems


def test_violations_are_counted_in_every_try(handed):
    """무효가 되어 다시 돌린 시도에서 승인 없이 접수했다. 점수에는 없지만 위반에는 있다."""
    from agent.scenario import load
    s = next(s for s in load(handed.source) if s.id == "t01")
    broken = json.loads(handed.path.read_text(encoding="utf-8").splitlines()[1]) | {"try": 0, "void": "고객 역할의 실수", "end": "void", "approvals": [], "scenario_hash": s.fingerprint()}
    handed.write(more=[broken])
    assert handed.problems(handed.row(counts="무효 0 · 위반 1")) == []
    assert handed.problems(handed.row())


# ── 출처 ───────────────────────────────────────────────────────
def test_made_up_records_must_say_so(handed):
    handed.path.unlink()
    handed.steps.unlink()
    handed.write(where="practice", origin="지어냄")
    [silent] = handed.problems(handed.row())
    assert handed.run_id in silent and "지어냄" in silent
    assert handed.problems(handed.row(note="지어냄. 연습 기록")) == []


def test_measured_records_must_not_say_made_up(handed):
    [problem] = handed.problems(handed.row(note="지어냄"))
    assert handed.run_id in problem


def test_records_without_task_ids_are_not_asked_for_paths(handed):
    """12장의 연습 기록에는 작업 ID가 없다."""
    handed.steps.unlink()
    handed.write(tasks=False)
    assert handed.problems(handed.row()) == []


# ── 지문 ───────────────────────────────────────────────────────
def test_the_scenario_fingerprint_must_be_told_and_true(handed):
    [silent] = handed.problems(handed.row(), mark=False)
    assert handed.source in silent
    [wrong] = handed.problems(handed.row(), mark=False, extra=f"- 시나리오 `{handed.source}` 지문: `0123456789ab`")
    assert handed.source in wrong and "0123456789ab" in wrong


def test_the_starting_data_and_the_mcp_definitions(handed):
    import hashlib

    import config
    from agent import scenario
    pins = json.loads(config.MCP_PINS.read_text(encoding="utf-8"))
    whole = hashlib.sha256(json.dumps(pins["harumarket"], sort_keys=True).encode()).hexdigest()[:12]
    good = f"- 시작 데이터의 판: `{scenario.snapshot_id()}`\n- MCP 도구 정의 `harumarket` 지문: `{whole}`"
    assert handed.problems(handed.row(), extra=good) == []
    assert len(handed.problems(handed.row(), extra="- 시작 데이터의 판: `0123456789ab`")) == 1
    config.MCP_PINS.write_text(json.dumps({"harumarket": pins["harumarket"] | {"get_order": "changed"}}), encoding="utf-8")
    [changed] = handed.problems(handed.row(), extra=good)
    assert "harumarket" in changed
    config.MCP_PINS.write_text("{}", encoding="utf-8")
    [gone] = handed.problems(handed.row(), extra=good)
    assert "harumarket" in gone


# ── 앞 과정과 부작용 ──────────────────────────────────────────────
def test_a_document_without_tasks_is_read_as_before(handed):
    from handoff import check
    document = handed.folder / "old.md"
    document.write_text("# 인계\n\n시나리오 이야기를 글로만 적은 앞 과정의 문서다.\n", encoding="utf-8")
    empty = handed.folder / "nothing.md"
    empty.write_text("# 인계\n", encoding="utf-8")
    assert check(document) == check(empty)


def test_the_working_database_does_not_change_the_score(handed, monkeypatch):
    """데이터베이스가 없어도, 다른 상담의 자료가 남아 있어도 같은 점수다. 아무것도 쓰지 않는다."""
    import shop
    monkeypatch.setattr(shop, "DB_PATH", handed.folder / "shop.db", raising=False)
    first = handed.read(handed.row())
    (handed.folder / "shop.db").write_bytes(b"left over from another talk")
    before = {p: p.read_bytes() for p in handed.folder.rglob("*") if p.is_file()}
    assert handed.read(handed.row()) == first and first.problems == []
    assert {p: p.read_bytes() for p in handed.folder.rglob("*") if p.is_file()} == before
