"""8장 인수 테스트: 규정집과 도우미 v6의 요청(약속 파일 8-3, 8-4)."""
import asyncio
import json
from datetime import date

import pytest

import assistant
import config
import handbook
import llm
import shop
from conversation import Conversation

MINE = "20261203-1188"
EPHEMERAL = {"type": "ephemeral"}


@pytest.fixture
def ask(login):
    def run(question="반품은 며칠까지 돼요?", talk=None, session=None):
        talk = talk if talk is not None else Conversation(assistant.SYSTEM)
        *_, reply = assistant.stream_reply(talk, question, session=session or login())
        return reply, talk
    return run


@pytest.fixture
def cache_on(monkeypatch):
    monkeypatch.setattr(config, "CACHE", True)


# ── 규정집 ────────────────────────────────────────────────────
SHOW = "import json, handbook as h; print(json.dumps([h.DOC_IDS, h.TEXT, h.SHA]))"


def loaded(run_python, chosen: str) -> tuple:
    done = run_python(SHOW, env={"LAB_HANDBOOK": chosen})
    assert done.returncode == 0, done.stderr
    return tuple(json.loads(done.stdout))


def test_whole_handbook_in_number_order(run_python):
    ids, text, sha = loaded(run_python, "all")
    assert ids == [f"D{n}" for n in range(1, 9)] and sha
    places = []
    for path in sorted((shop.DATA_DIR / "handbook").glob("D*.md")):
        original = path.read_text(encoding="utf-8").strip()
        assert original in text, f"{path.name}이 그대로 들어 있지 않다"  # 머리말의 상태와 대상까지
        places.append(text.index(original))
    assert places == sorted(places)


def test_chosen_documents(run_python):
    ids, text, sha = loaded(run_python, "D6,D2")
    assert ids == ["D2", "D6"] and "id: D2" in text and "id: D1" not in text
    assert (ids, text, sha) == loaded(run_python, "D2,D6")          # 고른 차례가 달라도 같은 앞부분이다
    assert sha != loaded(run_python, "D2")[2]
    assert loaded(run_python, "none") == ([], "", None)


def test_unknown_document_is_refused(run_python):
    done = run_python("import handbook", env={"LAB_HANDBOOK": "D2,D99"})
    assert done.returncode != 0 and "ValueError" in done.stderr and "D99" in done.stderr


def test_system_has_the_handbook(run_python):
    assert assistant.VERSION == "v6" and isinstance(assistant.SYSTEM, str)
    show = "import assistant, handbook; print(len(assistant.SYSTEM), handbook.TEXT in assistant.SYSTEM, 'D2' in handbook.DOC_IDS)"
    full, none = (run_python(show, env={"LAB_HANDBOOK": v}).stdout.split() for v in ("all", "none"))
    assert full[1:] == ["True", "True"] and int(full[0]) > 33_000 and int(none[0]) < 5_000


# ── 캐시 지점 ──────────────────────────────────────────────────
def test_two_marks_and_the_same_words(api, ask, cache_on, marks, system_text):
    ask()
    [request] = api.requests
    assert sorted(marks(request)) == ["system", "요청"]
    assert request["system"][-1]["cache_control"] == request["cache_control"] == EPHEMERAL
    assert system_text(request) == assistant.SYSTEM


def test_cache_off_sends_no_mark(api, ask, monkeypatch, marks):
    monkeypatch.setattr(config, "CACHE", False)
    ask()
    assert marks(api.requests[0]) == [] and api.requests[0]["system"] == assistant.SYSTEM


def test_front_is_the_same_for_everyone(api, ask, asks, login, cache_on):
    """고객, 날짜, 질문, 몇 번째 호출인지가 달라도 tools와 system은 바이트까지 같다."""
    asks("get_order", {"order_id": MINE})
    _, talk = ask("주문번호 20261203-1188 언제 와요?")
    ask("그럼 환불은요?", talk=talk)
    ask("회비는 얼마예요?", session=login("C-2002", date(2027, 1, 3)))
    ask("안녕하세요", session=login(None))
    fronts = {json.dumps([r["tools"], r["system"]], ensure_ascii=False) for r in api.requests}
    assert len(api.requests) == 5 and len(fronts) == 1
    assert "2027-01-03" not in fronts.pop() and "2027-01-03" in json.dumps(api.requests[3]["messages"])


def test_front_is_the_same_after_a_restart(run_python):
    """프로그램을 다시 켜도 같다. 집합(set)의 차례나 켠 시각이 섞이면 여기서 달라진다."""
    show = "import assistant, json, tools; print(json.dumps([tools.TOOLS, assistant.SYSTEM]))"
    first, second = (run_python(show, env={"PYTHONHASHSEED": seed}).stdout for seed in ("1", "2"))
    assert first == second and len(first) > 1000


def test_marks_do_not_pile_up(api, ask, cache_on, marks):
    _, talk = ask()
    for question in ("둘째", "셋째", "넷째", "다섯째"):
        ask(question, talk=talk)
    assert [len(marks(r)) for r in api.requests] == [2] * 5
    assert marks({"messages": talk.messages}) == [] and isinstance(talk.system, str)


def test_old_entrance_has_no_mark(api, cache_on, marks):
    async def go():
        async with llm.make_async_client() as client:
            return await assistant.reply(client, "반품 기한은?")
    asyncio.run(go())
    assert marks(api.requests[0]) == [] and isinstance(api.requests[0]["system"], str)


def test_effort_is_read_when_called(api, ask, monkeypatch):
    monkeypatch.setattr(config, "EFFORT", "high")
    ask()
    assert api.requests[0]["output_config"]["effort"] == "high"


def test_settings_come_from_the_environment(run_python):
    show = "import config as c; print(c.HANDBOOK, bool(c.CACHE), c.EFFORT, c.MAX_TOKENS, c.MAX_QUESTIONS_PER_DAY, float(c.DAILY_BUDGET_KRW))"
    env = {"LAB_HANDBOOK": "D1", "LAB_CACHE": "0", "LAB_EFFORT": "medium", "LAB_MAX_TOKENS": "256",
           "LAB_MAX_QUESTIONS_PER_DAY": "3", "LAB_DAILY_BUDGET_KRW": "7"}
    assert run_python(show, env=env).stdout.split() == ["D1", "False", "medium", "256", "3", "7.0"]


def test_plain_settings_send_what_v5_sent(run_python, api):
    """규정집도 캐시도 없으면 7장의 요청과 같은 칸만 보낸다."""
    done = run_python("import os, pathlib, config\nconfig.LOG_PATH = pathlib.Path(os.environ['LAB_ACCEPTANCE_TMP']) / 'c.jsonl'\n"
                      "import assistant; from conversation import Conversation\n"
                      "list(assistant.stream_reply(Conversation(assistant.SYSTEM), '질문'))",
                      env={"LAB_HANDBOOK": "none", "LAB_CACHE": "0"})
    assert done.returncode == 0, done.stderr
    [request] = api.requests
    assert isinstance(request["system"], str) and "cache_control" not in json.dumps(request) and "규정집" not in request["system"]
    assert request["messages"] == [{"role": "user", "content": "질문"}]
