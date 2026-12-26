"""4장 인수 테스트: 평가 실행기와 실행 기록(약속 파일 4-5, 4-6). 평가 대상은 가짜라서 API를 부르지 않는다."""
import dataclasses
import os
import re
import shutil
import sqlite3
import subprocess
from contextlib import closing
from datetime import date, datetime
from pathlib import Path

import pytest

import config
import shop
from runner import run_eval
from targets import Answer

ROOT = Path(config.HERE).resolve()
ANSWER_COLUMNS = {"text", "status", "model", "detail", "attachments_read", "input_tokens", "output_tokens", "cost_usd",
                  "cost_complete", "first_text", "elapsed"}


# ── 무엇을 넘기고 무엇을 적는가 ──────────────────────────────────
def test_request_carries_only_the_question(write_cases, make_case, stub):
    turn = {"customer": "컵이 깨졌어요.", "assistant": "죄송합니다."}
    cases = write_cases(make_case("x01", customer=None, today="2026-12-31", timezone="UTC", history=[turn],
                                  attachments=["images/mug-broken.jpg"]))
    target = stub("답")
    run_eval(target, cases, repeats=1)
    [request] = target.requests
    assert (request.text, request.customer, request.today, request.timezone) == (cases[0].text, None, date(2026, 12, 31), "UTC")
    assert (request.history[0].customer, request.history[0].assistant) == (turn["customer"], turn["assistant"])
    assert [Path(p).resolve() for p in request.attachments] == [(shop.DATA_DIR / "images/mug-broken.jpg").resolve()]
    given = {name: str(getattr(request, name)) for name in dir(request) if not name.startswith("_")}
    assert not {"expected", "id", "holdout", "case"} & given.keys() and "14일" not in "".join(given.values())


def test_record_has_meta_answers_and_end(write_cases, make_case, stub, read_run, folders):
    cases = write_cases(make_case("x01"), make_case("x02"))
    path = run_eval(stub("답"), cases, repeats=2)
    assert path.parent == folders / "runs" and re.fullmatch(r"\d{8}-\d{6}-\w+-stub\.jsonl", path.name)
    meta, *answers, end = read_run(path)
    assert (meta["type"], meta["run_id"], meta["target"], meta["settings"]) == ("meta", path.stem, "stub", {"model": "stub-model"})
    assert (meta["cases"], meta["repeats"], meta["evalset"]) == (["x01", "x02"], 2, "cases.jsonl")
    assert {"evalset_hash", "data_hash", "commit", "dirty", "sdk", "python"} <= meta.keys()
    assert datetime.fromisoformat(meta["started"]).tzinfo and datetime.fromisoformat(end["finished"]).tzinfo
    assert end["type"] == "end" and all(a["type"] == "answer" for a in answers)
    assert all(ANSWER_COLUMNS <= a.keys() for a in answers)
    assert [a["input_hash"] for a in answers] == [case.input_hash() for case in cases] * 2
    assert (answers[0]["text"], answers[0]["cost_usd"], answers[0]["input_tokens"]) == ("답", 0.001, None)


def test_runs_go_round_and_round(write_cases, make_case, stub, read_run):
    """한 문항을 몰아서 하면 서버가 잠깐 붐빈 때에 그 문항의 답이 모두 걸린다."""
    path = run_eval(stub("답"), write_cases(make_case("x01"), make_case("x02")), repeats=2)
    order = [(r["case"], r["attempt"]) for r in read_run(path) if r["type"] == "answer"]
    assert order == [("x01", 1), ("x02", 1), ("x01", 2), ("x02", 2)]


def test_two_runs_never_share_a_file(write_cases, make_case, stub, tmp_path):
    cases = write_cases(make_case("x01"))
    paths = {run_eval(stub("답"), cases, repeats=1, out_dir=tmp_path / "새 폴더") for _ in range(5)}
    assert len(paths) == 5 and all(p.parent == tmp_path / "새 폴더" for p in paths)


def test_targets_are_interchangeable_and_new_columns_are_kept(write_cases, make_case, stub, read_run):
    """실행기를 고치지 않고 바꿔 낀다. 다음 과정의 도우미가 더한 칸도 그대로 적는다."""
    @dataclasses.dataclass(frozen=True)
    class NewAnswer(Answer):
        added_later: list = dataclasses.field(default_factory=list)

    cases = write_cases(make_case("x01"))
    old = read_run(run_eval(stub("답", name="v2"), cases, repeats=1))
    new = read_run(run_eval(stub(NewAnswer("답", "ok", added_later=[{"doc": "D2"}]), name="rag-v1"), cases, repeats=1))
    assert (old[0]["target"], new[0]["target"]) == ("v2", "rag-v1")
    assert new[1]["added_later"] == [{"doc": "D2"}] and "added_later" not in old[1]


# ── 처음 상태 ──────────────────────────────────────────────────
def test_every_answer_starts_from_the_first_state(write_cases, make_case, stub):
    """환불 접수 도구가 앞의 답에서 데이터를 바꿔도 다음 답은 처음 상태에서 시작한다."""
    seen = []

    def messes_up(request):
        with closing(sqlite3.connect(request.db_path)) as con, con:
            seen.append((con.execute("SELECT count(*) FROM shipments").fetchone()[0],
                         con.execute("SELECT name FROM customers WHERE customer_id = 'C-1001'").fetchone()[0]))
            con.execute("DELETE FROM shipments")
            con.execute("UPDATE customers SET name = '바뀜'")
        return "답"

    cases = write_cases(make_case("x01"), make_case("x02", db_setup=["UPDATE customers SET name = '메모'", "DELETE FROM shipments"]))
    before = shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None
    run_eval(stub(messes_up), cases, repeats=2)
    assert seen[0][0] > 0 and seen == [(seen[0][0], "김하늘"), (0, "메모")] * 2
    assert (shop.DB_PATH.read_bytes() if shop.DB_PATH.exists() else None) == before  # 진짜 data/shop.db는 그대로다


# ── 멈춤과 실패 ─────────────────────────────────────────────────
@pytest.mark.parametrize("error", [KeyError("버그"), KeyboardInterrupt()], ids=["버그", "Ctrl+C"])
def test_received_answers_survive_a_stop(write_cases, make_case, stub, read_run, folders, error):
    """버그를 '오류' 칸에 숨기지 않는다. 그 앞에 받은 답은 남고, 끝 줄은 없다."""
    cases = write_cases(make_case("x01"), make_case("x02"))
    with pytest.raises(type(error)):
        run_eval(stub("첫 답", error), cases, repeats=1)
    [path] = (folders / "runs").glob("*.jsonl")
    assert [r["type"] for r in read_run(path)] == ["meta", "answer"]


def test_failed_answers_are_recorded_like_others(write_cases, make_case, stub, read_run):
    path = run_eval(stub(Answer("안내", "timeout", detail="temporary: APITimeoutError")), write_cases(make_case()), repeats=1)
    answer = read_run(path)[1]
    assert (answer["status"], answer["cost_usd"], answer["cost_complete"]) == ("timeout", None, False)  # 0이 아니라 모름이다


def test_missing_attachment_stops_before_the_first_question(write_cases, make_case, stub):
    """반쯤 돈을 쓴 뒤에야 알면 늦다."""
    target = stub("답")
    with pytest.raises(FileNotFoundError):
        run_eval(target, write_cases(make_case("x01"), make_case("x02", attachments=["images/없는-사진.jpg"])), repeats=1)
    assert target.requests == []


def test_nothing_to_run_is_an_error(write_cases, make_case, stub):
    cases = write_cases(make_case())
    for args in ((cases, 0), ([], 1)):
        with pytest.raises(ValueError):
            run_eval(stub("답"), args[0], repeats=args[1])


# ── 어떤 코드로 쟀는가 ───────────────────────────────────────────
def test_commit_and_dirty(tmp_path):
    """저장소를 임시 폴더에 복제해 본다. 기록이 쌓인 것은 변경이 아니고, 코드를 고친 것은 변경이다."""
    repo = tmp_path / "copy"
    names = subprocess.run(["git", "ls-files", "-co", "--exclude-standard", "-z", "--", "*.py", "data", "evals/*.jsonl", ".gitignore"],
                           cwd=ROOT, capture_output=True, text=True, encoding="utf-8").stdout.split("\0")
    for name in filter(None, names):
        if (ROOT / name).is_file() and not name.startswith("tests/"):
            (repo / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, repo / name)

    def git(*args):
        done = subprocess.run(["git", "-c", "user.name=lab", "-c", "user.email=lab@example.com", *args], cwd=repo,
                              capture_output=True, text=True, encoding="utf-8")
        assert done.returncode == 0, done.stderr
        return done.stdout.strip()

    def measure() -> tuple[str, str]:
        code = ("import json, evalset, runner, targets\n"
                "class T:\n    name = 't'\n    settings = lambda self: {}\n"
                "    answer = lambda self, request: targets.Answer('답', 'ok')\n"
                "path = runner.run_eval(T(), evalset.load_cases()[:1], repeats=1)\n"
                "meta = json.loads(path.read_text(encoding='utf-8').splitlines()[0])\n"
                "print('META', meta['commit'], meta['dirty'])")
        import sys
        done = subprocess.run([sys.executable, "-B", "-c", code], cwd=repo, env=os.environ | {"PYTHONPATH": str(repo), "PYTHONUTF8": "1"},
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        assert done.returncode == 0, done.stderr
        return tuple(done.stdout.split("META ")[1].split())

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "base")
    head = git("rev-parse", "HEAD")
    results = [measure(), measure()]
    assert all(head.startswith(commit) and len(commit) >= 7 for commit, _ in results)
    assert [dirty for _, dirty in results] == ["False", "False"]  # 둘째 실행 때는 첫 기록이 evals/runs에 있다
    (repo / "새_모듈.py").write_text("x = 1\n", encoding="utf-8")
    assert measure()[1] == "True"


# ── 명령 ──────────────────────────────────────────────────────
def records(folder: Path) -> list[Path]:
    return sorted(folder.glob("*.jsonl")) if folder.exists() else []


def test_fake_run_is_kept_apart_and_uses_no_network(api, program, write_cases, make_case, read_run, folders):
    write_cases(*(make_case(f"x{n:02}") for n in range(1, 21)))
    done = program("runner.py", "assistant", "--fake")
    assert done.returncode == 0, done.stderr
    [path] = records(folders / "fake-runs")
    assert path.name in done.stdout and records(folders / "runs") == []
    lines = read_run(path)
    assert len(lines) == 62 and {a["status"] for a in lines[1:-1]} == {"ok"}  # 60번은 한 번에 부를 수 있는 30번을 넘는다
    assert lines[0]["settings"]["fake"] is True
    assert api.requests == [] and not (folders / "logs" / "calls.jsonl").exists() and not (folders / "eval-calls.jsonl").exists()


def test_real_run_is_recorded_in_evals(api, program, write_cases, make_case, read_run, folders):
    write_cases(make_case("x01"), make_case("x02"), make_case("x03"))
    done = program("runner.py", "assistant", "--only", "x01,x03", "--repeats", "2")
    assert done.returncode == 0, done.stderr
    [path] = records(folders / "runs")
    meta, *answers, end = read_run(path)
    assert (meta["cases"], meta["repeats"], len(answers), len(api.requests)) == (["x01", "x03"], 2, 4, 4)
    assert (folders / "eval-calls.jsonl").exists() and not (folders / "logs" / "calls.jsonl").exists()


def test_call_limit_covers_the_fallback_model(api, program, write_cases, make_case, read_run, folders):
    """기본 모델이 모두 실패하고 대신 쓸 모델이 답해도 한도에 걸려 멈추지 않는다."""
    write_cases(make_case("x01"))
    api.fail(529, "overloaded_error", times=config.MAX_RETRIES + 1)
    done = program("runner.py", "assistant", "--repeats", "1")
    assert done.returncode == 0, done.stderr
    assert read_run(records(folders / "runs")[0])[1]["status"] == "ok"


@pytest.mark.parametrize("args", [["assistant", "--only", "x99"], ["그런-도우미는-없다"], ["assistant", "--repeats", "0"]],
                         ids=["없는 문항", "없는 평가 대상", "0번"])
def test_wrong_command_asks_nothing(api, program, write_cases, make_case, folders, args):
    write_cases(make_case("x01"))
    done = program("runner.py", *args)
    assert done.returncode != 0 and api.requests == [] and records(folders / "runs") == []
    assert "Traceback" not in done.stderr
