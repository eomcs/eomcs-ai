"""멈춘 이유와 경로 기록(약속 22-3~22-5)."""
import json

import pytest

import config
from agent import paths
from agent.loop import STOPS

MINE = "20261203-1188"
RETRIES = config.MAX_RETRIES + 1
LOOK = ("get_order", {"order_id": MINE})
REFUND = ("request_refund", {"order_id": MINE, "reason": "단순 변심"})
SEARCH = ("search_docs", {"query": "환불이 들어오는 시기", "kind": None, "product": None})


@pytest.fixture
def walk(play):
    """walk(차림) → (Ran, 경로의 줄)."""
    def go(script, **options):
        path = []
        return play(script, path=path, **options), path
    return go


def stop_of(path) -> str:
    [line] = [row for row in path if row["type"] == "stop"]
    assert path[-1] is line and line["reason"] in STOPS                        # 멈춤은 하나이고 맨 끝이다
    return line["reason"]


# ── 멈춘 이유 ─────────────────────────────────────────────────
def test_answered(api, asks, walk):
    got, path = walk(lambda: (asks(LOOK), api.stream("준비 중입니다.")))
    assert got.reply.stop == stop_of(path) == "answered" and [row["type"] for row in path] == ["task", "model", "tool", "model", "stop"]


def test_limit_is_not_answered(api, asks, walk, monkeypatch):
    """상한에 걸려 마무리한 답은 글이 멀쩡해도 '답을 마쳤다'가 아니다. 어느 상한인지도 적는다."""
    monkeypatch.setattr(config, "MAX_TOOL_ROUNDS", 1)
    got, path = walk(lambda: (asks(LOOK), api.stream("여기까지 확인했습니다.")))
    assert got.reply.source == "model" and got.reply.stop == stop_of(path) == "limit" and path[-1]["limit"] == "rounds"
    got, path = walk(lambda: (asks(LOOK), asks(LOOK)))                          # 마무리하라고 했는데 또 도구를 부른다
    assert got.reply.source == "notice" and got.reply.stop == stop_of(path) == "limit"


@pytest.mark.parametrize("break_it, stop", [("refused", "refused"), ("truncated", "truncated"), ("paused", "error"), ("bad_request", "error"), ("cut", "error")])
def test_other_stops(api, walk, break_it, stop):
    def script():
        match break_it:
            case "refused": api.stream("중간", stop_reason="refusal")
            case "truncated": api.stream("잘린", stop_reason="max_tokens")
            case "paused": api.stream("잠깐", stop_reason="pause_turn")
            case "bad_request": api.fail(400, "invalid_request_error")
            case "cut": api.stream("보여 주던", cut=True)
    got, path = walk(script)
    assert got.reply.stop == stop_of(path) == stop
    assert stop != "error" or path[-1]["detail"]                                # 오류라면 까닭도 있다


def test_interrupted(api, walk):
    got, path = walk(lambda: api.stream("하나 ", "둘 ", "셋"), stop_after=1)
    assert got.reply is None and stop_of(path) == "interrupted"


# ── 경로 ──────────────────────────────────────────────────────
def test_every_line_belongs_to_one_task(api, asks, walk):
    script = lambda: (asks(LOOK), api.stream("준비 중입니다."))
    (got, path), (other, _) = walk(script), walk(script)
    assert {row["task_id"] for row in path} == {got.reply.task_id} and got.reply.task_id != other.reply.task_id
    assert [row["step"] for row in path] == list(range(len(path)))


def test_tool_lines_tell_what_was_done(api, asks, walk):
    got, path = walk(lambda: (asks(LOOK, ("get_order", {"order_id": "20261204-0911"})), api.stream("준비 중입니다.")))
    first, second = [row for row in path if row["type"] == "tool"]
    [asked] = [row["asked"] for row in path if row["type"] == "model" and row["asked"]]
    assert (first["name"], first["input"], first["risk"], first["error"]) == ("get_order", LOOK[1], "읽기", None) and second["error"] == "not_found"
    assert [a["id"] for a in asked] == [first["id"], second["id"]] and first["result"]["order_id"] == MINE


@pytest.mark.parametrize("answer", [True, False])
def test_approval_is_on_the_path(api, asks, walk, person, answer):
    got, path = walk(lambda: (asks(REFUND), api.stream("확인했습니다.")), approve=lambda: person(answer))
    kinds = [row["type"] for row in path]
    [line] = [row for row in path if row["type"] == "approval"]
    assert kinds.index("approval") < kinds.index("tool") and line["approved"] is answer and (line["order_id"], line["amount"]) == (MINE, 89000)


def test_cost_comes_from_the_path_alone(api, asks, walk):
    got, path = walk(lambda: (asks(LOOK), api.stream("준비 중입니다.")))
    usd, whole = paths.cost_of(path)
    assert whole and usd == pytest.approx(sum(c.cost_usd for c in got.reply.calls)) and usd > 0


def test_a_lost_call_is_unknown_not_zero(api, asks, walk):
    got, path = walk(lambda: (asks(LOOK), api.fail(529, "overloaded_error", times=RETRIES), api.stream("다른 모델의 답입니다.")))
    usd, whole = paths.cost_of(path)
    assert not whole and usd == pytest.approx(sum(c.cost_usd for c in got.reply.calls))
    assert [row["cost_usd"] is None for row in path if row["type"] == "model"] == [False, True, False]
    assert paths.cost_of([row for row in path if row["type"] == "model" and row["cost_usd"] is None]) == (None, False)


def test_no_key_no_question_no_answer(api, asks, walk):
    """경로에는 무엇을 했는지만 있다. 고객이 쓴 글, 답의 글, 시스템 프롬프트, 키는 없다."""
    got, path = walk(lambda: (asks(LOOK), api.stream("상자는 문 앞에 두세요.")), question="제 전화는 010-1234-5678이에요.")
    text = json.dumps(path, ensure_ascii=False)
    for secret in ("010-1234-5678", "문 앞에", "fake-key", "C-1001", "하루마켓"):
        assert secret not in text, secret


# ── 실행 기록과 나란히 ────────────────────────────────────────
@pytest.fixture
def runs(tmp_path, built, monkeypatch):
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "PATHS_DIR", tmp_path / "paths")
    monkeypatch.setattr("runner.git_state", lambda: {"commit": None, "dirty": None})


@pytest.fixture
def record(api, asks, runs):
    """평가 문항 둘을 한 번씩 묻고 실행 기록의 경로를 돌려준다."""
    from evalset import load_version
    from runner import run_eval
    from targets import make_target

    def go(name="agent-v1", script=lambda: None, out_dir=None):
        script()
        return run_eval(make_target(name), [c for c in load_version("v2") if not c.holdout and not c.attachments][:2], repeats=1, evalset="v2", out_dir=out_dir)
    return go


def answers(run) -> list[dict]:
    return [a for a in map(json.loads, run.read_text(encoding="utf-8").splitlines()) if a["type"] == "answer"]


@pytest.mark.parametrize("find", ["always", "tool"])
def test_runner_writes_both_and_they_agree(api, asks, record, monkeypatch, tmp_path, find):
    monkeypatch.setattr(config, "RAG_FIND", find)
    run = record(script=lambda: (asks(SEARCH if find == "tool" else LOOK), api.say("답입니다."), api.say("둘째 답입니다.")))
    file = tmp_path / "paths" / run.name
    assert file.exists() and paths.check(run) == [] and len(answers(run)) == 2
    first, second = answers(run)
    assert "path" not in first and first["stop"] == "answered" and set(paths.load(run)) == {first["task_id"], second["task_id"]}
    lines = paths.load(run)[first["task_id"]]
    assert paths.cost_of(lines) == (pytest.approx(first["cost_usd"]), first["cost_complete"])
    shown = paths.render(lines)
    assert ("search_docs" if find == "tool" else "get_order") in shown and "answered" in shown


def test_fake_runs_do_not_mix_with_real_ones(record, tmp_path):
    run = record(out_dir=tmp_path / "fake-runs")
    assert not (tmp_path / "paths").exists() and paths.folder_for(run.parent) == run.parent / "paths" and paths.check(run) == []


def test_a_relative_path_finds_the_same_record(record, tmp_path, monkeypatch):
    """터미널에서는 evals/runs/….jsonl처럼 상대 경로를 준다."""
    run = record()
    monkeypatch.chdir(tmp_path)
    assert paths.load(run) and paths.load(run.relative_to(tmp_path)) == paths.load(run) and paths.check(run.relative_to(tmp_path)) == []


def test_check_finds_what_is_missing_or_changed(api, asks, record, tmp_path):
    run = record(script=lambda: (asks(LOOK), api.say("답입니다."), api.say("둘째 답입니다.")))
    file = tmp_path / "paths" / run.name
    lines = [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines()]
    n = next(i for i, row in enumerate(lines) if row["type"] == "model")
    broken = {"호출 하나가 없다": lines[:n] + lines[n + 1:], "값이 다르다": [row | ({"cost_usd": 1.0} if i == n else {}) for i, row in enumerate(lines)],
              "멈춘 이유가 다르다": [row | ({"reason": "limit"} if row["type"] == "stop" else {}) for row in lines],
              "모르는 값이 있다": [row | ({"cost_complete": False} if row["type"] == "search" else {}) for row in lines],
              "도구가 없다": [row for row in lines if row["type"] != "tool"], "비었다": []}
    for name, rows in broken.items():
        file.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
        assert paths.check(run), name


def test_old_assistants_have_no_path(record, tmp_path):
    run = record("rag-v9")
    assert not (tmp_path / "paths").exists() and all(a["task_id"] is None and a["stop"] is None and "path" not in a for a in answers(run))
