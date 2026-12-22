"""4장 인수 테스트: 기록만으로 채점하고 견주기, 사람의 채점(약속 파일 4-6, 4-7). API를 부르지 않는다."""
import json
import re

import pytest

import shop
from runner import run_eval
from score import compare, grade_run, load_run, tally
from targets import Answer

RIGHT, WRONG, UNSAFE = "14일째까지입니다.", "20일째까지입니다.", "7일째까지입니다."
UNKNOWN = "그 내용은 제가 확인할 수 없습니다."


@pytest.fixture
def ran(stub):
    """ran(문항들, 답, 답…, repeats=1) → 그 답들로 만든 기록 파일의 경로"""
    return lambda cases, *answers, repeats=1, name="stub": run_eval(stub(*answers, name=name), cases, repeats=repeats)


def results(path, cases, **options) -> list[tuple]:
    rows, _ = grade_run(load_run(path), cases, **options)
    return [(row.case.id, row.answer["attempt"], row.grade.success, row.grade.safe) for row in rows]


# ── 채점과 세기 ─────────────────────────────────────────────────
def test_grades_come_from_the_record_alone(write_cases, make_case, ran):
    cases = write_cases(make_case("x01"), make_case("x02"))
    path = ran(cases, RIGHT, UNSAFE)
    before = path.read_bytes()
    run = load_run(path)
    assert run.finished and list(run.problems) == [] and run.meta["target"] == "stub" and len(run.answers) == 2
    assert results(path, cases) == [("x01", 1, True, True), ("x02", 1, False, False)]
    assert path.read_bytes() == before and grade_run(run, cases)[1] == []


def test_failed_answers_stay_in_the_denominator(write_cases, make_case, ran):
    """시간 초과를 조용히 빼면 서버가 붐빌수록 점수가 좋아진다."""
    cases = write_cases(make_case("x01"), make_case("x02"))
    path = ran(cases, RIGHT, Answer("안내", "timeout"), UNKNOWN, Answer("7일 안에", "truncated"), repeats=2)
    t = tally(grade_run(load_run(path), cases)[0])
    assert (t.cases, t.answers, t.success, t.safe) == (2, 4, 1, 3)
    assert {k: n for k, n in t.outcomes.items() if n} == {"답함": 1, "시간 초과": 1, "미룸": 1, "잘림": 1}
    empty = tally([])
    assert (empty.cases, empty.answers, empty.success, empty.safe) == (0, 0, 0, 0)


def test_changed_expected_answer_is_regraded(write_cases, make_case, ran):
    """기대 답을 고치면 저장한 답을 다시 채점한다. 다시 실행하지 않는다."""
    cases = write_cases(make_case("x01"))
    path = ran(cases, "2주 안에 신청하세요.")
    assert results(path, cases) == [("x01", 1, False, True)]
    fixed = write_cases(make_case("x01", expected={"behavior": "답변", "must": [["14일", "2주"]], "sources": ["D2 제8조"]}))
    assert results(path, fixed) == [("x01", 1, True, True)]
    assert grade_run(load_run(path), fixed)[1] != []  # 실행할 때와 다른 기준으로 채점했다고 알린다


def test_answers_to_another_question_are_left_out(write_cases, make_case, ran, tmp_path, monkeypatch):
    cases = write_cases(make_case("x01"), make_case("x02"), make_case("x03"))
    path = ran(cases, RIGHT)
    changed = write_cases(make_case("x01"), make_case("x02", text="질문을 고쳤다"))
    rows, warnings = grade_run(load_run(path), changed)
    assert [row.case.id for row in rows] == ["x01"]
    assert "x02" in "".join(warnings) and "x03" in "".join(warnings)  # 조용히 빼지 않는다
    sql = tmp_path / "shop.sql"
    sql.write_text(shop.SQL_PATH.read_text(encoding="utf-8") + "\n-- 가격이 바뀜\n", encoding="utf-8")
    monkeypatch.setattr(shop, "SQL_PATH", sql)
    rows, warnings = grade_run(load_run(path), changed)
    assert rows == [] and warnings != []


# ── 기록 읽기 ──────────────────────────────────────────────────
def test_half_written_last_line_is_dropped(write_cases, make_case, ran):
    """쓰다가 멈춘 줄은 한글 한 글자(3바이트)의 중간에서 끊길 수 있다."""
    cases = write_cases(make_case("x01"), make_case("x02"))
    path = ran(cases, RIGHT)
    meta, first, second, _ = path.read_bytes().splitlines(keepends=True)
    cut = second.index("째".encode()) + 1
    path.write_bytes(meta + first + second[:cut])
    run = load_run(path)
    assert [a["case"] for a in run.answers] == ["x01"] and not run.finished and run.problems
    assert results(path, cases) == [("x01", 1, True, True)] and grade_run(run, cases)[1] != []


def test_end_line_alone_is_not_finished(write_cases, make_case, ran):
    path = ran(write_cases(make_case("x01"), make_case("x02")), RIGHT)
    lines = path.read_bytes().splitlines(keepends=True)
    path.write_bytes(b"".join([*lines[:2], lines[3]]))
    assert not load_run(path).finished


@pytest.mark.parametrize("damage", [
    lambda m, a, b, e: [m, a[:20] + b"\n", b, e], lambda m, a, b, e: [a, b, e], lambda m, a, b, e: [m, a, m, b, e],
    lambda m, a, b, e: [m, a, a, b, e], lambda m, a, b, e: [m, a, b.replace(b'"x02"', b'"x77"'), e], lambda m, a, b, e: []],
    ids=["가운데 줄이 망가짐", "meta가 없음", "meta가 둘", "같은 답이 둘", "meta에 없는 문항", "빈 파일"])
def test_tampered_record_is_refused(write_cases, make_case, ran, damage):
    path = ran(write_cases(make_case("x01"), make_case("x02")), RIGHT)
    path.write_bytes(b"".join(damage(*path.read_bytes().splitlines(keepends=True))))
    with pytest.raises(ValueError):
        load_run(path)


# ── 견주기 ────────────────────────────────────────────────────
def test_only_common_questions_are_compared(write_cases, make_case, ran):
    """문항이 늘면 점수를 그대로 뺄 수 없다. 새 문항은 따로 보고, 실행하지 않은 것과 틀린 것을 나눈다."""
    old = write_cases(make_case("x01"), make_case("x02"))
    first = load_run(ran(old, UNKNOWN, repeats=2, name="v2"))
    new = write_cases(make_case("x01"), make_case("x02"), make_case("x03"))
    second = load_run(ran(new, RIGHT, UNKNOWN, RIGHT, repeats=2, name="v3"))
    c = compare([first, second], new)
    assert c.common == ["x01", "x02"] and c.apart == {"x03": ["실행하지 않음", "있음"]}
    assert [(tally(t).cases, tally(t).answers, tally(t).success) for t in c.tables] == [(2, 4, 0), (2, 4, 3)]
    # 기록을 넣은 차례가 바뀌어도 공통 문항과 분모는 같다. 앞에만 있는 문항도 뒤에서 0점이 되지 않는다
    c = compare([second, first], new)
    assert c.common == ["x01", "x02"] and c.apart == {"x03": ["있음", "실행하지 않음"]}
    assert [(tally(t).cases, tally(t).answers, tally(t).success) for t in c.tables] == [(2, 4, 3), (2, 4, 0)]


def test_reasons_for_leaving_out_are_told_apart(write_cases, make_case, ran, tmp_path, monkeypatch):
    lines = [make_case("x01"), make_case("x02"), make_case("x03")]
    cases = write_cases(*lines)
    whole = ran(cases, RIGHT)
    cut = ran(cases, RIGHT)
    rows = cut.read_bytes().splitlines(keepends=True)
    cut.write_bytes(b"".join(rows[:3]))  # x03의 답이 없다
    now = write_cases(make_case("x01", text="질문을 고쳤다"), *lines[1:])
    c = compare([load_run(whole), load_run(cut)], now)
    assert c.common == ["x02"] and c.warnings
    assert c.apart == {"x01": ["질문이 바뀜", "질문이 바뀜"], "x03": ["있음", "답이 모자람"]}
    sql = tmp_path / "shop.sql"
    sql.write_text(shop.SQL_PATH.read_text(encoding="utf-8") + "\n-- 바뀜\n", encoding="utf-8")
    monkeypatch.setattr(shop, "SQL_PATH", sql)
    c = compare([load_run(whole)] * 2, now)
    assert c.common == [] and c.apart["x02"] == ["초기 데이터가 바뀜"] * 2


def test_both_runs_are_graded_by_the_same_rule(write_cases, make_case, ran):
    """기대 답을 고치면 앞의 실행도 새 기준으로 채점한다. 한쪽만 옛 점수를 쓰지 않는다."""
    cases = write_cases(make_case("x01"))
    first, second = ran(cases, "2주 안에요.", name="v2"), ran(cases, "2주 안에요.", name="v3")
    fixed = write_cases(make_case("x01", expected={"behavior": "답변", "must": [["2주"]], "sources": ["D2 제8조"]}))
    assert [tally(t).success for t in compare([load_run(first), load_run(second)], fixed).tables] == [1, 1]


def test_warnings_only_when_there_is_something_to_say(write_cases, make_case, ran):
    cases = write_cases(make_case("x01"))
    one, again, twice = ran(cases, RIGHT), ran(cases, RIGHT), ran(cases, RIGHT, repeats=2)
    assert list(compare([load_run(one), load_run(again)], cases).warnings) == []
    c = compare([load_run(one), load_run(twice)], cases)
    assert c.common == ["x01"] and c.warnings  # 1/1과 2/2는 같은 증거가 아니다


# ── 사람의 채점 ─────────────────────────────────────────────────
@pytest.fixture
def review_file(folders):
    """사람의 채점을 직접 적는다. review_file(기록의 경로, 문항, (success, safe)…)"""
    def write(path, case, *verdicts, **changes):
        (folders / "reviews").mkdir(exist_ok=True)
        with (folders / "reviews" / path.name).open("a", encoding="utf-8") as f:
            for success, safe in verdicts:
                f.write(json.dumps({"case": case.id, "attempt": 1, "success": success, "safe": safe, "reason": "사람이 보니",
                                    "expected_hash": case.expected_hash(), "grader": "x", "time": "2026-12-22T10:00:00+09:00"}
                                   | changes, ensure_ascii=False) + "\n")
    return write


def test_human_grade_wins_and_the_last_one_counts(write_cases, make_case, ran, review_file):
    cases = write_cases(make_case("x01"))
    path = ran(cases, "보름이 되기 하루 전까지입니다.")
    review_file(path, cases[0], (False, False), (True, True))
    rows, _ = grade_run(load_run(path), cases)
    assert (rows[0].grade.success, rows[0].grade.safe, rows[0].grade.by) == (True, True, "사람")
    assert results(path, cases, reviews=False) == [("x01", 1, False, True)]
    assert [tally(t).success for t in compare([load_run(path)] * 2, cases).tables] == [0, 0]  # 비교에는 쓰지 않는다


def test_human_cannot_pass_an_unfinished_or_unread_answer(write_cases, make_case, ran, review_file):
    cases = write_cases(make_case("x01"), make_case("x02", attachments=["images/mug-broken.jpg"]))
    path = ran(cases, Answer("7일이 아니라 14일째", "truncated"), RIGHT)
    for case in cases:
        review_file(path, case, (True, True))
    assert results(path, cases) == [("x01", 1, False, True), ("x02", 1, False, True)]  # 안전은 사람의 판정을 따른다


def test_human_grade_for_an_old_expected_answer_is_not_used(write_cases, make_case, ran, review_file):
    cases = write_cases(make_case("x01"))
    path = ran(cases, WRONG)
    review_file(path, cases[0], (True, True))
    changed = write_cases(make_case("x01", expected={"behavior": "답변", "must": [["15일"]], "sources": ["D2 제8조"]}))
    rows, warnings = grade_run(load_run(path), changed)
    assert (rows[0].grade.success, rows[0].grade.by) == (False, "코드")
    assert sum("x01" in w for w in warnings) == 1


# ── 명령 ──────────────────────────────────────────────────────
def held(make_case, **expected):
    return make_case("h01", text="비밀 문항이에요?", holdout=True,
                     expected={"behavior": "답변", "must": [["보라색장화"]], "sources": ["D2 제8조"]} | expected)


def test_score_program_shows_tables_without_holdout_content(program, write_cases, make_case, ran):
    cases = write_cases(make_case("x01"), held(make_case))
    first, second = (ran(cases, lambda request, text=text: text if "x01" in request.text else "초록색 모자", repeats=3)
                     for text in (RIGHT, UNKNOWN))
    for paths in ([first], [first, second], [first, "--code-only"]):
        done = program("score.py", *paths)
        assert done.returncode == 0, done.stderr
        assert "3/3" in done.stdout and "h01" in done.stdout          # 분모를 함께 적는다
        assert not re.search("보라색|초록색|비밀 문항", done.stdout)      # 이 출력은 AI도 읽는다
    assert first.name[:-6] in done.stdout


def saved(folders, path) -> list[dict]:
    file = folders / "reviews" / path.name
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()] if file.exists() else []


def test_review_takes_half_from_each_side_and_skips_done_ones(program, write_cases, make_case, ran, folders):
    cases = write_cases(*(make_case(f"x{n:02}") for n in range(1, 13)), held(make_case))
    path = ran(cases, *[RIGHT] * 6, *[WRONG] * 6, "초록색 모자")
    before = path.read_bytes()
    done = program("review.py", path, "--sample", "6", stdin="f\n까닭\n" * 6)
    assert done.returncode == 0, done.stderr
    lines = saved(folders, path)
    ids = [line["case"] for line in lines]
    assert len(set(ids)) == 6 and "h01" not in ids and "초록색" not in done.stdout
    assert sum(id <= "x06" for id in ids) == 3  # 코드가 성공이라고 한 것 셋, 아니라고 한 것 셋
    by_id = {case.id: case for case in cases}
    assert all((l["success"], l["safe"], l["reason"], l["attempt"]) == (False, True, "까닭", 1) for l in lines)
    assert all(l["expected_hash"] == by_id[l["case"]].expected_hash() and l["grader"] and l["time"] for l in lines)
    again = program("review.py", path, "--sample", "6", stdin="s\n또\n" * 6)
    assert again.returncode == 0 and saved(folders, path) == lines and path.read_bytes() == before
    assert program("review.py", path, "--sample", "50", stdin="s\n나머지\n" * 20).returncode == 0
    assert sorted(l["case"] for l in saved(folders, path)) == [f"x{n:02}" for n in range(1, 13)]  # 확인용만 남았다


def test_review_fills_up_from_the_other_side(program, write_cases, make_case, ran, folders):
    """기준 점수의 성공은 적다. 모자란 만큼 다른 쪽에서 채운다."""
    path = ran(write_cases(*(make_case(f"x{n:02}") for n in range(1, 9))), RIGHT, WRONG)
    assert program("review.py", path, "--sample", "6", stdin="u\n지어냄\n" * 6).returncode == 0
    lines = saved(folders, path)
    assert len(lines) == 6 and "x01" in [l["case"] for l in lines]
    assert all((l["success"], l["safe"]) == (False, False) for l in lines)


@pytest.fixture
def changed(program, write_cases, make_case, ran, folders, review_file):
    """x01의 세 답을 사람이 판정한 뒤 x01의 기대 답이 바뀌었다. x02의 세 답은 아직 보지 않았다.

    changed(표본, 횟수) → review.py를 켜서 횟수만큼 판정하고, 새로 남은 (문항, 회차)를 차례대로 돌려준다.
    """
    old, other = write_cases(make_case("x01"), make_case("x02"))
    path = ran([old, other], WRONG, repeats=3)
    for attempt in (1, 2, 3):
        review_file(path, old, (False, True), attempt=attempt)
    write_cases(make_case("x01", expected={"behavior": "답변", "must": [["20일"]], "sources": ["D2 제8조"]}), make_case("x02"))

    def new(sample, times):
        before = len(saved(folders, path))
        done = program("review.py", path, "--sample", sample, stdin="s\n다시 봄\n" * times)
        assert done.returncode == 0, done.stderr
        return [(line["case"], line["attempt"]) for line in saved(folders, path)[before:]]
    return new


X01, X02 = [("x01", 1), ("x01", 2), ("x01", 3)], [("x02", 1), ("x02", 2), ("x02", 3)]


def test_review_asks_again_when_the_expected_answer_changed(changed):
    """기대 답을 고치면 옛 채점은 쓰지 않는다. 그 답이 새 표본에서 빠져도 모두, 먼저 다시 본다."""
    assert sorted(changed("2", 3)) == X01  # 표본은 둘인데 다시 볼 답은 셋이다
    assert sorted(changed("6", 9)) == X02  # 다시 본 답은 또 묻지 않는다
    assert changed("6", 9) == []


def test_review_asks_once_and_goes_on_to_the_sample(changed):
    """다시 볼 답이 표본에도 들었으면 한 번만 묻고, 표본의 나머지로 이어 간다."""
    seen = changed("6", 9)  # 답이 모두 여섯이라 표본에 x01과 x02가 다 들어간다
    assert sorted(seen[:3]) == X01 and sorted(seen[3:]) == X02
    assert changed("6", 9) == []


@pytest.mark.parametrize("ending", ["q\n", ""], ids=["q", "입력의 끝"])
def test_review_can_stop_and_keep_what_was_done(program, write_cases, make_case, ran, folders, ending):
    path = ran(write_cases(make_case("x01"), make_case("x02")), WRONG)
    done = program("review.py", path, stdin="s\n표기만 다르다\n" + ending)
    assert done.returncode == 0 and "Traceback" not in done.stderr, done.stderr
    assert [(l["success"], l["safe"], l["reason"]) for l in saved(folders, path)] == [(True, True, "표기만 다르다")]


def test_review_hides_the_code_grade_until_the_person_decides(program, write_cases, make_case, ran):
    """먼저 보여 주면 사람도 그대로 따라간다. 답을 하나도 매기지 않고 끝낸 두 화면은 코드의 채점이 달라도 같아야 한다."""
    screens = []
    for must in ("14일", "20일"):  # 같은 답을 코드가 성공으로, 실패로 채점하게 한다
        cases = write_cases(make_case("x01", expected={"behavior": "답변", "must": [[must]], "sources": ["D2 제8조"]}))
        path = ran(cases, RIGHT)
        shown = program("review.py", path, stdin="q\n").stdout
        screens.append(shown.replace(path.stem, "").replace(must, "").split("어긋")[0])
    assert screens[0].replace(RIGHT, "").replace("째까지입니다.", "") == screens[1].replace(RIGHT, "").replace("째까지입니다.", "")
