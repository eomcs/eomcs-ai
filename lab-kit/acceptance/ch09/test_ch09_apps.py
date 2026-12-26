"""9장 인수 테스트: 평가 대상 portable-*, 실행 기록, 대응표(약속 파일 9-6)."""
import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

import config
from targets import make_target

MINE = "20261203-1188"
NAMES = ["portable-anthropic", "portable-openai", "portable-local"]
START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.EVAL_LOG_PATH = tmp / "calls.jsonl", tmp / "eval-calls.jsonl"
config.RUNS_DIR, config.REVIEWS_DIR, config.FAKE_RUNS_DIR = tmp / "runs", tmp / "reviews", tmp / "fake-runs"
for argv in {commands!r}:
    sys.argv = argv
    runpy.run_path(argv[0], run_name="__main__")
"""


def request_for(db, text="언제 와요?", attachments=()):
    return SimpleNamespace(text=text, history=[], attachments=list(attachments), customer="C-1001", today=date(2026, 12, 9),
                           timezone="Asia/Seoul", db_path=db)


def test_fake_runs_touch_no_server(run_python, api, openai_api, tmp_path):
    commands = [["runner.py", name, "--fake", "--only", "o01,p05,b04", "--repeats", "1"] for name in NAMES]
    done = run_python(START.format(commands=commands))
    assert done.returncode == 0, done.stdout + done.stderr
    assert api.requests == [] and openai_api.requests == []
    records = [[json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] for p in (tmp_path / "fake-runs").glob("*.jsonl")]
    assert sorted(r[0]["target"] for r in records) == sorted(NAMES)
    for meta, *answers, end in records:
        assert meta["target"] == "portable-" + meta["settings"]["provider"] and meta["sdk_openai"] and meta["sdk"]
        assert [a["status"] for a in answers] == ["ok"] * 3 and [a["first_text"] for a in answers] == [None] * 3
        assert [t["name"] for a in answers for t in a["tool_calls"]] == ["get_order"]
    score = run_python(START.format(commands=[["score.py", *map(str, (tmp_path / "fake-runs").glob("*.jsonl"))]]))
    assert score.returncode == 0, score.stdout + score.stderr


def test_answer_adds_up_the_calls(openai_api, db):
    openai_api.say(openai_api.call("get_order", {"order_id": MINE}))
    openai_api.say("준비 중입니다.")
    got = make_target("portable-openai").answer(request_for(db))
    assert (got.status, got.text, got.input_tokens, got.output_tokens, got.cost_complete) == ("ok", "준비 중입니다.", 2000, 400, True)
    assert got.cost_usd == pytest.approx(0.0004) and got.first_text is None and got.model == "gpt-6-luna-served"
    assert [t["result"]["order_id"] for t in got.tool_calls] == [MINE] and len(got.rounds) == 2


def test_lost_call_is_unknown_cost(openai_api, db):
    openai_api.say(openai_api.call("get_order", {"order_id": MINE}))
    openai_api.fail(400, "bad", times=1)
    got = make_target("portable-openai").answer(request_for(db))
    assert got.status == "error" and got.cost_usd == pytest.approx(0.0002) and got.cost_complete is False


def test_server_without_usage_is_unknown_cost(openai_api, db):
    openai_api.say("네.", usage=None)
    got = make_target("portable-local").answer(request_for(db))
    assert (got.status, got.input_tokens, got.cost_usd, got.cost_complete) == ("ok", None, None, False)


def test_attachments_are_an_error_not_a_skip(api, openai_api, db):
    path = Path(config.HERE) / "data" / "images" / "mug-broken.jpg"
    for name in NAMES:
        got = make_target(name).answer(request_for(db, attachments=[path]))
        assert got.status == "error" and got.detail and got.attachments_read == []
    assert api.requests == [] and openai_api.requests == []


def test_settings_show_what_is_the_same(monkeypatch):
    v6 = make_target("assistant").settings()
    for name in NAMES:
        got = make_target(name).settings()
        assert all(got[k] == v6[k] for k in ("system_hash", "tools_hash", "handbook", "max_tokens"))
        assert got["provider"] and got["model"] and "effort" in got and "fake-openai-key" not in json.dumps(got)
    monkeypatch.delenv("OPENAI_API_KEY")
    assert all(make_target(name).settings()["provider"] for name in NAMES)  # 키가 없는 사람도 평가 대상을 만들 수 있다


def test_every_row_of_the_table_has_its_source():
    text = (Path(config.HERE) / "docs" / "providers.md").read_text(encoding="utf-8")
    rows = [line for line in text.splitlines() if re.match(r"\|\s*\d+\s*\|", line)]
    official = re.compile(r"https://(developers\.openai\.com|platform\.openai\.com|platform\.claude\.com|docs\.ollama\.com)/")
    assert len(rows) >= 8, "대응표의 줄이 여덟보다 적다"
    assert [row for row in rows if not official.search(row)] == [], "공식 문서의 주소가 없는 줄이 있다"
    assert re.search(r"20\d\d-\d\d-\d\d", text), "확인한 날짜가 없다"
