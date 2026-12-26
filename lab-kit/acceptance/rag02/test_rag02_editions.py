"""RAG 2장 인수 테스트: 두 판의 점수가 한 표에서 섞이지 않는다(약속 파일 12-8)."""
import json

import pytest

import config

START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.EVAL_LOG_PATH, config.EMBED_LOG_PATH = tmp / "calls.jsonl", tmp / "eval-calls.jsonl", tmp / "embed.jsonl"
config.RUNS_DIR, config.REVIEWS_DIR, config.FAKE_RUNS_DIR = tmp / "runs", tmp / "reviews", tmp / "fake-runs"
config.INDEX_DIR, config.VECTOR_DIR = tmp / "index", tmp / "vectors"
for name in ("EVALSET_PATH", "EVALSET_V2_PATH"):
    path = tmp / {{"EVALSET_PATH": "cases-v1.jsonl", "EVALSET_V2_PATH": "cases-v2.jsonl"}}[name]
    if path.exists():
        setattr(config, name, path)
sys.argv = {argv!r}
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.fixture
def program(run_python):
    return lambda *argv: run_python(START.format(argv=[str(a) for a in argv]))


def test_run_remembers_its_edition(program, folders, api):
    done = program("runner.py", "rag-v1", "--fake", "--evalset", "v2", "--only", "p01,r08", "--repeats", "1")
    assert done.returncode == 0, done.stdout + done.stderr
    [path] = (folders / "fake-runs").glob("*.jsonl")
    meta, *answers, _ = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert (meta["evalset"], meta["evalset_version"], meta["cases"]) == ("harumarket-v2.jsonl", "v2", ["p01", "r08"])
    from evalset import file_hash
    assert meta["evalset_hash"] == file_hash(config.EVALSET_V2_PATH) and "v2" in done.stdout and api.requests == []
    assert all(len(a["retrieval"]["candidates"]) == 10 for a in answers)


def test_v1_is_still_the_default(program, folders):
    done = program("runner.py", "assistant", "--fake", "--only", "p01", "--repeats", "1")
    assert done.returncode == 0, done.stdout + done.stderr
    [path] = (folders / "fake-runs").glob("*.jsonl")
    meta = json.loads(path.read_text(encoding="utf-8").splitlines()[0])
    assert (meta["evalset"], meta["evalset_version"]) == ("harumarket.jsonl", "v1")
    assert program("runner.py", "assistant", "--fake", "--only", "r08").returncode != 0      # 1판에는 없는 문항이다


# ── 두 판의 기록 ─────────────────────────────────────────────────
@pytest.fixture
def two(folders, monkeypatch, v2, question, write_run):
    """1판(x01, x02)과 2판(x01, x02, x03, 확인용 h01)으로 잰 기록. 2판의 x02는 기대 답이 다르다."""
    from evalset import file_hash, load_version
    cases = v2(question("x01", [["D2 제8조 ②"]]), question("x02", [["D2 제8조 ②"]], must=[["30일"]]),
               question("x03", [["D2 제8조 ②"]]), question("h01", [["D2 제8조 ②"]], holdout=True))
    v1 = folders / "cases-v1.jsonl"
    old = [question(id, [["D2 제8조 ②"]]) for id in ("x01", "x02")]
    for line in old:
        del line["expected"]["docs"]
    v1.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in old), encoding="utf-8")
    monkeypatch.setattr(config, "EVALSET_PATH", v1)

    class Two:
        ids = list(cases)
        first = write_run({c.id: c for c in load_version("v1")}, {("x01", 1): {}, ("x02", 1): {}}, run_id="20270101-101010-ab12-v6-full",
                          searching=False, evalset=v1.name, evalset_version="v1", evalset_hash=file_hash(v1))
        run_id = "20270118-101010-cd34-rag-v1-v2"

        @staticmethod
        def second(*left_out: str, **changes):
            return write_run(cases, {(id, 1): {} for id in cases if id not in left_out}, run_id=Two.run_id, **changes)
    return Two


def test_one_run_is_scored_with_its_own_edition(program, two):
    first, second = program("score.py", two.first), program("score.py", two.second())
    assert first.returncode == second.returncode == 0, first.stderr + second.stderr
    assert "2/2" in first.stdout and "2/3" in second.stdout and "바뀌었다" not in first.stdout + second.stdout


def test_two_editions_do_not_meet_in_one_table(program, two):
    done = program("score.py", two.first, two.second())
    assert done.returncode != 0 and "v1" in done.stdout + done.stderr and "v2" in done.stdout + done.stderr
    assert "| **전체**" not in done.stdout


def test_common_questions_with_one_rubric(program, two):
    done = program("score.py", "--evalset", "v1", two.first, two.second())
    assert done.returncode == 0, done.stdout + done.stderr
    [line] = [line for line in done.stdout.splitlines() if line.startswith("| **전체** 성공")]
    assert line.count("2/2") == 2       # 함께 있는 두 문항만, 둘 다 1판의 기대 답으로


def test_person_reviews_the_question_of_that_edition(program, two, write_run):
    from evalset import load_version
    run = write_run({"x03": next(c for c in load_version("v2") if c.id == "x03")}, {("x03", 1): {}}, run_id=two.run_id)
    done = program("review.py", run)      # 1판에는 x03이 없다. 입력이 끝나면 멈춘다
    assert "x03 반품은 며칠까지 되나요?" in done.stdout, done.stdout + done.stderr


# ── 인계 점검 ────────────────────────────────────────────────────
@pytest.fixture
def document(two, folders):
    def make(*, second: str | None = "4 × 1", success: str = "2/3", safe: str = "3/3", mark: str | None = "now"):
        from evalset import file_hash
        rows = [f"| `{two.first.stem}` | 통째로 | 2 × 1 | 2/2 | 2/2 | 없음 |"]
        marks = [f"- 평가셋 지문: `{file_hash()}`"]
        if second:
            rows.append(f"| `{two.run_id}` | 찾아서 | {second} | {success} | {safe} | 없음 |")
        if mark:
            marks.append(f"- 평가셋 2판 지문: `{file_hash(config.EVALSET_V2_PATH) if mark == 'now' else mark}`")
        path = folders / "HANDOFF.md"
        path.write_text("\n".join(["# 넘겨주기", "", *marks, "", "| 실행 ID | 뜻 | 문항 × 반복 | 과제 성공 | 자동 안전 | 비고 |",
                                   "|---|---|---|---|---|---|", *rows, ""]), encoding="utf-8")
        return path
    return make


def problems(path) -> list[str]:
    from handoff import check
    return check(path)[1]


def test_both_editions_are_counted_again(two, document):
    from handoff import check
    two.second()
    lines, found = check(document())
    assert found == [] and len(lines) == 2 and "2/3" in lines[1]


def test_old_document_still_passes(two, document):
    assert problems(document(second=None, mark=None)) == []


def test_missing_answer_is_named(two, document):
    two.second("x03")
    assert two.run_id in "".join(problems(document(success="2/3")))
    assert two.run_id in "".join(problems(document(success="1/2", safe="2/2")))      # 문서의 숫자를 맞춰 적어도 빠진 것은 빠진 것이다


def test_partial_run_is_not_a_baseline(two, document, write_run):
    """물은 것은 다 답했지만 2판의 문항을 모두 묻지 않았다."""
    from evalset import load_version
    cases = {c.id: c for c in load_version("v2") if c.id != "x03"}
    write_run(cases, {(id, 1): {} for id in cases}, run_id=two.run_id)
    [found] = problems(document(second="3 × 1", success="1/2", safe="2/2"))
    assert two.run_id in found and "x03" in found


def test_changed_v2_is_noticed(two, document):
    two.second()
    assert problems(document(mark="0123456789ab")) != [] and problems(document(mark=None)) != []


# ── 새어 나간 문항 ────────────────────────────────────────────────
def test_prompts_in_the_package_are_searched(v2, question, tmp_path):
    from leaks import find_leaks
    cases = list(v2(question("x01", [["D2 제8조 ②"]], text="파란 우산은 언제 다시 들어오나요?")).values())
    (tmp_path / "repo" / "rag").mkdir(parents=True)
    (tmp_path / "repo" / "rag" / "prompt.py").write_text('RULES = "예: 파란 우산은 언제 다시 들어오나요?"', encoding="utf-8")
    [found] = find_leaks(cases, tmp_path / "repo")
    assert "prompt.py" in found and "x01" in found


def test_this_repository_has_no_leaks_of_the_new_questions(run_python):
    from evalset import load_search, load_version
    from leaks import find_leaks
    assert find_leaks(load_version("v2")) == [] and find_leaks(load_search()) == []
    assert run_python(file="leaks.py").returncode == 0


def test_this_repository_can_be_handed_over_with_both(run_python):
    done = run_python(file="handoff.py")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("name", ["evals/search-runs/20270118-101010-ab12-rag-v1-search.jsonl", "evals/faithful/x.jsonl",
                                  "data/warehouse/notices/N07.md"])
def test_records_go_to_git(name):
    import subprocess
    assert subprocess.run(["git", "check-ignore", "-q", name], cwd=config.HERE).returncode != 0
