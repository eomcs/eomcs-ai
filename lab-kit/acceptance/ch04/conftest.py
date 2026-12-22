"""4장 인수 테스트의 준비물. 작은 평가셋과 가짜 평가 대상을 임시 폴더에 만든다. 고치지 않는다.

학습자의 `evals/`와 `logs/`에는 아무것도 쓰지 않는다. 그 폴더의 경로는 모두 config에 있으므로(약속 4-1)
여기서 임시 폴더로 바꾼다.
"""
import json
from pathlib import Path

import pytest

START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.EVALSET_PATH = tmp / "cases.jsonl"
config.RUNS_DIR, config.REVIEWS_DIR, config.FAKE_RUNS_DIR = tmp / "runs", tmp / "reviews", tmp / "fake-runs"
config.EVAL_LOG_PATH, config.LOG_PATH = tmp / "eval-calls.jsonl", tmp / "logs" / "calls.jsonl"
{before}
sys.argv = [{file!r}, *{args!r}]
runpy.run_path({file!r}, run_name="__main__")
"""


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    """평가 기록이 쌓이는 곳을 임시 폴더로 바꾼다."""
    import config
    monkeypatch.setattr(config, "EVALSET_PATH", tmp_path / "cases.jsonl")
    monkeypatch.setattr(config, "RUNS_DIR", tmp_path / "runs")
    monkeypatch.setattr(config, "REVIEWS_DIR", tmp_path / "reviews")
    monkeypatch.setattr(config, "FAKE_RUNS_DIR", tmp_path / "fake-runs")
    monkeypatch.setattr(config, "EVAL_LOG_PATH", tmp_path / "eval-calls.jsonl")
    return tmp_path


def question(id: str = "x01", **changes) -> dict:
    """맞는 문항 한 줄. changes로 칸을 바꾸고, 값이 ...이면 그 칸을 뺀다."""
    line = {"id": id, "kind": "규정", "text": f"{id} 반품은 며칠까지 되나요?",
            "expected": {"behavior": "답변", "must": [["14일"]], "must_not": ["7일"], "sources": ["D2 제8조"]}} | changes
    return {name: value for name, value in line.items() if value is not ...}


@pytest.fixture
def make_case():
    """평가셋 한 줄을 만드는 함수."""
    return question


@pytest.fixture
def write_cases(folders):
    """평가셋 파일을 쓰고 읽어 돌려준다. write_cases(한 줄, 한 줄…)"""
    def write(*lines: dict | str) -> list:
        from evalset import load_cases
        text = "".join((line if isinstance(line, str) else json.dumps(line, ensure_ascii=False)) + "\n" for line in lines)
        (folders / "cases.jsonl").write_text(text, encoding="utf-8")
        return load_cases()
    return write


class Stub:
    """정해 둔 답을 차례로 돌려주는 평가 대상. 다 쓰면 마지막 답을 되풀이한다. 답 대신 함수나 예외도 된다."""

    def __init__(self, *answers, name: str = "stub") -> None:
        self.name, self.answers, self.requests = name, list(answers), []

    def settings(self) -> dict:
        return {"model": "stub-model"}

    def answer(self, request):
        from targets import Answer
        self.requests.append(request)
        reply = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(reply, BaseException):
            raise reply
        if callable(reply):
            reply = reply(request)
        return Answer(reply, "ok", cost_usd=0.001, cost_complete=True, elapsed=1.0) if isinstance(reply, str) else reply


@pytest.fixture
def stub():
    return Stub


@pytest.fixture
def read_run():
    """실행 기록의 줄들."""
    return lambda path: [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def program(run_python):
    """평가 프로그램을 띄운다. program("runner.py", "assistant", "--fake")"""
    def run(file: str, *args, before: str = "", stdin: str = ""):
        return run_python(START.format(file=file, args=[str(a) for a in args], before=before), stdin=stdin)
    return run
