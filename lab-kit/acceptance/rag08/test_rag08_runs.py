"""평가 대상 rag-v8, 검색 기록, 견주는 표(약속 18-4, 18-6, 18-7)."""
import json
import subprocess
import sys
from datetime import date

import pytest

import config
from evalset import SearchCase, Turn, load_search
from rag import index
from rag.gains import gains
from rag.search import open_search
from targets import Request, make_target

ASK, BEFORE = "그건 언제 들어와요?", [Turn(customer="카드로 산 옷을 반품했어요.", assistant="접수되었습니다.")]


@pytest.fixture
def built(shelf, embedder, monkeypatch):
    index.save(index.build("rag-v6", index.docs_for("rag-v6"), embedder()))
    monkeypatch.setattr(index, "embedder_for", lambda name: embedder())
    return shelf


@pytest.fixture
def ask(tmp_path):
    import shop
    shop.reset_db(tmp_path / "shop.db")
    return lambda target, history=(): target.answer(Request(text=ASK, history=list(history), attachments=[], customer="C-1001", today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "shop.db"))


def test_answer_is_written_for_the_words_the_customer_used(api, built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_STEPS", "talk+hyde")
    monkeypatch.setattr(config, "REWRITER", "llm")
    api.say('{"question": "카드 환불은 언제 들어와요?", "search": true}')
    api.say('{"passage": "환불은 반품 상품이 도착한 날부터 99일 안에 한다."}')
    api.say("3일 안에 들어옵니다.")
    target = make_target("rag-v8")
    s = target.settings()
    assert (target.name, s["version"], s["retrieval"]["index"], s["retrieval"]["steps"], s["retrieval"]["candidates"]) == ("rag-v8", "rag-v8", "rag-v6", ["talk", "hyde"], 50)
    got = ask(target, BEFORE)
    assert got.status == "ok" and len(api.requests) == 3
    said = json.dumps(api.requests[2], ensure_ascii=False)
    assert "99일" not in said and "카드 환불은 언제 들어와요?" not in said and ASK in said and "3일 안에" in said      # 지어낸 글도, 다듬은 질문도 답하는 모델에게 가지 않는다
    r = got.retrieval
    assert r["steps"]["asked"] == "카드 환불은 언제 들어와요?" and [x["kind"] for x in r["steps"]["rewrites"]] == ["talk", "hyde"]
    assert got.cost_usd > sum(x["cost_usd"] for x in r["steps"]["rewrites"]) > 0 and got.cost_complete
    assert got.elapsed >= r["seconds"] and r["dropped"] == [] and all("wide" in p for p in r["candidates"])
    assert not {p["doc"] for p in r["candidates"]} & {"M2", "S1", "R3", "X1"} and "C-1001" not in json.dumps([s["retrieval"], r], ensure_ascii=False)


def test_unknown_cost_is_not_zero(api, built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_STEPS", "hyde")                                      # 미리 만들어 둔 것이 없다. 원래 질문으로 답한다
    got = ask(make_target("rag-v8"))
    assert got.status == "ok" and got.retrieval["steps"]["rewrites"][0]["error"] and got.retrieval["context"] and not got.cost_complete


def test_budget_leaves_a_mark(api, built, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_BUDGET", 90)
    r = ask(make_target("rag-v8")).retrieval
    assert r["dropped"] and set(r["dropped"][0]) >= {"id", "doc", "ver", "where", "span"}
    assert not {p["id"] for p in r["dropped"]} & {p["id"] for p in r["context"]} and len(r["dropped"]) + len(r["context"]) == 3
    assert ask(make_target("rag-v7")).retrieval["dropped"] == []                          # 앞의 도우미에는 상한이 없다


def test_fake_target_needs_nothing(api, tmp_path, ask, monkeypatch):
    monkeypatch.setattr(config, "RAG_STEPS", "talk+hyde")
    got = ask(make_target("rag-v8", fake=True), BEFORE)
    assert got.status == "ok" and got.retrieval["context"] and not any(x["error"] for x in got.retrieval["steps"]["rewrites"])


def test_search_case_may_carry_a_conversation():
    base = {"id": "s201", "text": "그건요?", "docs": {"status": "근거 있음", "required": [["D2@c2f261 제8조 ②"]]}, "wording": "바꿔 씀", "made_by": "시험"}
    assert SearchCase.model_validate(base).history == []
    assert SearchCase.model_validate(base | {"history": [{"customer": "가", "assistant": "나"}]}).history[0].customer == "가"


@pytest.fixture
def run(built, monkeypatch, folders):
    """run("rag-v8", "--steps", "talk") → 기록의 줄. 문항은 둘이고 둘째에 앞의 대화가 있다."""
    first = json.loads((config.HERE / "evals" / "search-v1.jsonl").read_text(encoding="utf-8").splitlines()[0])
    second = first | {"id": "s201", "text": ASK, "history": [t.model_dump() for t in BEFORE]}
    (folders / "few.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in (first, second)), encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", folders / "few.jsonl")
    row = {"kind": "talk", "input": f"고객: {BEFORE[0].customer}\n도우미: {BEFORE[0].assistant}\n마지막 질문: {ASK}", "output": {"question": "카드 환불은 언제 들어와요?", "search": True}}
    (config.REWRITE_DIR / "talk.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")

    def go(*args):
        from rag.search_run import main
        monkeypatch.setattr(sys, "argv", ["rag.search_run", *args])
        before = set(config.SEARCH_RUNS_DIR.glob("*")) if config.SEARCH_RUNS_DIR.is_dir() else set()
        main()
        [path] = set(config.SEARCH_RUNS_DIR.glob("*.jsonl")) - before
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        return path, rows[0], [r["retrieval"] for r in rows if r["type"] == "answer"]
    return go


def test_search_run_changes_one_step_at_a_time(run):
    path, meta, (first, second) = run("rag-v8", "--steps", "talk")
    s = meta["settings"]["retrieval"]
    assert meta["target"] == "rag-v8" and s["steps"] == ["talk"] and s["candidates"] == 50 and s["budget"] == 2000 and s["filter"] == {"role": "고객", "policy": "current"}
    assert first["steps"]["rewrites"] == [] and second["steps"]["asked"] == "카드 환불은 언제 들어와요?"
    assert all(a["context"] and all("wide" in p for p in a["candidates"]) for a in (first, second))
    base, _, (one, two) = run("rag-v8", "--steps", "none")
    _, _, seven = run("rag-v7")
    assert [[p["id"] for p in a["context"]] for a in (one, two)] == [[p["id"] for p in a["context"]] for a in seven]      # 아무것도 더하지 않으면 rag-v7이다
    assert "steps" not in seven[0] and "wide" not in seven[0]["candidates"][0]
    assert "talk" in gains([base, path])


def test_steps_are_only_for_rag_v8(run):
    for args in (("rag-v7", "--steps", "talk"), ("rag-v8", "--steps", "magic")):
        with pytest.raises(SystemExit) as stopped:
            run(*args)
        assert stopped.value.code not in (0, None)
    with pytest.raises(ValueError):
        open_search("rag-v8", steps="magic")


def dev() -> list:
    return [c for c in load_search() if not c.holdout and c.docs.status == "근거 있음"]


def table(text: str) -> list[dict]:
    rows = [[x.strip() for x in line.strip("|").split("|")] for line in text.splitlines() if line.startswith("|") and "---" not in line]
    return [dict(zip(rows[0], row)) for row in rows[1:]]


def test_gains_tell_what_was_won_lost_and_skipped(write_run, spot, monkeypatch, folders):
    base = {"text": "질문", "docs": {"status": "근거 있음", "required": [["D2@c2f261 제8조 ②"]]}, "made_by": "시험"}
    cases = [base | {"id": "s001", "wording": "원문"}, base | {"id": "s002", "wording": "바꿔 씀"}, base | {"id": "s003", "wording": "바꿔 씀", "holdout": True}]
    (folders / "few.jsonl").write_text("".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cases), encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", folders / "few.jsonl")
    near, put = [spot("D2 제8조 ①", wide="D2 제8조")], [spot("D2 제8조")]
    polished = lambda error, cost: {"asked": "질문", "rewrites": [{"kind": "hyde", "outputs": [], "error": error, "seconds": 0.5, "input_tokens": 1, "output_tokens": 1, "cost_usd": cost, "search": None}],
                                    "rerank": None, "seconds": {"rewrite": 0.5, "search": 0.02, "rerank": 0.0}}
    before = write_run({"s001": {"candidates": near, "context": put}, "s002": {"candidates": near}, "s003": {}}, text_edition="raw")
    after = write_run({"s001": {"candidates": near, "steps": polished("늦음", 0.001)}, "s002": {"candidates": near, "context": put, "steps": polished(None, 0.001)}, "s003": {}},
                      text_edition="raw", steps=["hyde"], rewriter="llm/claude")
    text = gains([before, after])
    one, two = table(text)
    pick = lambda row, word: next(v for k, v in row.items() if word in k)
    assert (pick(one, "후보에 모두"), pick(one, "넣은 것에 모두"), pick(one, "원문"), pick(one, "바꿔"), pick(one, "되돌아간")) == ("2/2", "1/2", "1/1", "0/1", "0")   # 넓힌 범위로 본다
    assert (pick(two, "넣은 것에 모두"), pick(two, "원문"), pick(two, "바꿔"), pick(two, "되돌아간"), pick(two, "다듬기")) == ("1/2", "0/1", "1/1", "1", "500ms")
    assert "원" in pick(two, "값") and pick(two, "값") != "0.000원"
    assert "얻음 1개(s002)" in text and "잃음 1개(s001)" in text and "s003" not in text
    held = gains([before, after], holdout=True)
    assert "확인용" in held and not any(id in held for id in ("s001", "s002", "s003"))


def test_prepared_rewrites_have_no_known_price(write_run, spot):
    [case] = dev()[:1]
    steps = {"asked": "질문", "rewrites": [{"kind": "hyde", "outputs": ["가"], "error": None, "seconds": 0.0, "input_tokens": None, "output_tokens": None, "cost_usd": None, "search": None}],
             "rerank": None, "seconds": {"rewrite": 0.0, "search": 0.02, "rerank": 0.0}}
    [row] = table(gains([write_run({case.id: {"steps": steps}}, steps=["hyde"], rewriter="file")]))
    assert row["다듬기"] == "모름" and row["질문 하나의 값"] == "모름"                          # 재지 못한 것을 0으로 적지 않는다


def test_gains_only_compares_what_it_may(write_run):
    [case] = dev()[:1]
    first = write_run({case.id: {}})
    gains([first, write_run({case.id: {}}, steps=["talk"], rewriter="file", budget=1000)])
    for other in ({"filter": {"role": "고객", "policy": "scope"}}, {"embedding": {"provider": "fake", "model": "two"}}, {"k": 5}):
        with pytest.raises(ValueError):
            gains([first, write_run({case.id: {}}, **other)])


def test_modules_run_as_commands():
    for module in ("rag.gains", "rag.search_run"):
        assert subprocess.run([sys.executable, "-m", module, "--help"], capture_output=True, cwd=config.HERE).returncode == 0
