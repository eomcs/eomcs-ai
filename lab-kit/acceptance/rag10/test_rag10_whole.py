"""문서의 범위와 통째로 넣는 대조군(약속 20-1, 20-2): 넣는 것만 다르고 나머지는 rag-v9와 같다."""
import json
import sys

import pytest

import config
from rag import index, registry
from rag.report import report
from rag.whole import everything, in_scope
from targets import make_target


def results(body: dict) -> list[dict]:
    return [b for m in body["messages"] if isinstance(m["content"], list) for b in m["content"] if b["type"] == "search_result"]


def docs_in(body: dict) -> list[str]:
    return list(dict.fromkeys(b["source"].split("@")[0] for b in results(body)))


def bare(block: dict) -> dict:
    return {k: v for k, v in block.items() if k != "cache_control"}


def test_scope_is_a_name_not_a_guess(books):
    docs = index.docs_for("rag-v6")
    assert in_scope(docs, "all") is None and in_scope(docs, "handbook") == {"R1", "R2", "R3", "S1"}
    with pytest.raises(ValueError):
        in_scope(docs, "handbok")


def test_everything_is_really_everything(shelf, who, policies):
    """빠진 글도 두 번 든 글도 없다. 있으면 '통째로'와 견준 것이 아니다."""
    shelf.put("T1", "제1조(크기) 크기는 별표 1과 같다.\n\n[별표 1] 크기 목록\n\n단위는 재는 곳마다 다르다.\n\n| 구분 | 값 |\n|---|---|\n| 무게 | 300g |\n| 길이 | 20cm |", title="표가 있는 규정")
    hits = everything("rag-v6", who("고객", "C-1001"), policies["current"], "all")
    given = lambda id: "".join("".join(h.chunk.text for h in hits if h.chunk.doc == id).split())
    assert given("R1") == "".join(shelf.texts["R1"].split()) and given("P1") == "".join(shelf.texts["P1"].split())
    assert all(given("T1").count(word) == 1 for word in ("크기는별표", "300g", "20cm", "단위는재는"))
    assert [h.chunk.doc for h in hits] == sorted(h.chunk.doc for h in hits)                                   # 언제나 같은 차례


def test_everything_still_obeys_the_permissions(shelf, who, policies):
    seen = lambda role, customer=None: {h.chunk.doc for h in everything("rag-v6", who(role, customer), policies["current"], "all")}
    assert seen("고객", "C-1001") == {"R1", "R2", "F1", "P1", "P2", "M1"} and seen("고객") == {"R1", "R2", "F1", "P1", "P2"} and "S1" in seen("판매자")


def test_whole_differs_only_in_what_it_gives(api, shelf, ready, ask):
    """지시, 도구, 블록의 모양이 rag-v9와 같다. 하나라도 다르면 차이를 '찾기'의 덕이라고 말할 수 없다."""
    ready()
    for name in ("rag-v9", "rag-whole"):
        ask(make_target(name))
    found, whole = api.requests
    assert found["system"] == whole["system"] and found["tools"] == whole["tools"] and found["model"] == whole["model"]
    a, b = results(found), results(whole)
    assert {k for x in a for k in bare(x)} == {k for x in b for k in bare(x)} and len(b) > len(a) == config.RAG_TOP_K
    assert set(docs_in(whole)) == {"R1", "R2", "F1", "P1", "P2", "M1"}
    assert [m for m in whole["messages"] if m["role"] == "user"][-1]["content"][-1]["text"] == "환불은 언제 들어와요?"


def test_the_front_is_the_same_for_every_question(api, shelf, ready, ask, monkeypatch):
    """질문이 달라도 앞부분이 같아야 캐시에서 읽는다. 표시는 마지막 문서에 하나 있다."""
    ready()
    monkeypatch.setattr(config, "CACHE", True)
    target = make_target("rag-whole")
    ask(target), ask(target, "배송비는 누가 내요?")
    a, b = map(results, api.requests)
    assert a == b and ["cache_control" in x for x in a] == [False] * (len(a) - 1) + [True]
    monkeypatch.setattr(config, "CACHE", False)
    ask(target)
    assert not any("cache_control" in x for x in results(api.requests[-1]))


def test_whole_has_no_ranks_to_record(api, shelf, ready, ask):
    ready()
    target = make_target("rag-whole")
    r, s = ask(target).retrieval, target.settings()
    assert (r["method"], r["skipped"], r["candidates"]) == ("whole", True, []) and len(r["context"]) == len(results(api.requests[0]))
    assert s["version"] == "rag-whole" and s["retrieval"]["method"] == "whole" and s["retrieval"]["docs_scope"] == "all"
    assert not {"k", "find", "steps", "rule_slot"} & s["retrieval"].keys()                    # 고르지 않으므로 고르는 설정이 없다


def test_whole_stops_when_it_cannot_tell_who_may_see(api, shelf, ready, ask, monkeypatch):
    ready()
    target = make_target("rag-whole")

    def broken(*args, **kwargs):
        raise OSError("문서 폴더를 읽지 못했다")
    monkeypatch.setattr(index, "docs_for", broken)
    got = ask(target)
    assert got.status == "error" and api.requests == [] and got.retrieval["error"]


@pytest.mark.parametrize("name", ["rag-v9", "rag-whole"])
def test_handbook_only(api, books, ready, ask, monkeypatch, name):
    """창고에만 있는 문서는 넣지 않는다. 범위는 권한을 넓히지 못한다(S1은 규정집에 있지만 판매자용이다)."""
    ready()
    monkeypatch.setattr(config, "RAG_DOCS", "handbook")
    target = make_target(name)
    ask(target)
    assert set(docs_in(api.requests[0])) == {"R1", "R2"} and target.settings()["retrieval"]["docs_scope"] == "handbook"


def test_scope_is_read_every_time(api, books, ready, ask, monkeypatch):
    ready()
    target = make_target("rag-v9")
    ask(target)
    monkeypatch.setattr(config, "RAG_DOCS", "handbook")
    ask(target)
    assert set(docs_in(api.requests[0])) - {"R1", "R2"} and set(docs_in(api.requests[1])) <= {"R1", "R2"}


def test_unknown_scope_is_refused(books, ready, ask, monkeypatch):
    ready()
    monkeypatch.setattr(config, "RAG_DOCS", "book")
    for name in ("rag-v9", "rag-whole"):
        with pytest.raises((ValueError, SystemExit)):
            ask(make_target(name))


def test_tool_does_not_pretend_to_be_narrowed(api, books, ready, ask, monkeypatch):
    ready()
    monkeypatch.setattr(config, "RAG_FIND", "tool")
    monkeypatch.setattr(config, "RAG_DOCS", "handbook")
    with pytest.raises((ValueError, SystemExit)):
        ask(make_target("rag-v9"))
    assert api.requests == []


def test_fake_needs_nothing(api, ask):
    got = ask(make_target("rag-whole", fake=True))
    assert got.status == "ok" and got.retrieval["method"] == "whole" and api.requests == []


def test_the_programs_know_it_does_not_search(monkeypatch, capsys, tmp_path, v2, question, all_in, write_run):
    """runner.py는 k와 임베딩이 없어도 돌고, 검색을 재거나 따라가는 도구는 찾지 않는다고 말하고 멈춘다. 없는 검색의 점수를 적지 않는다."""
    import runner
    from rag import search_run, trace
    write_run(v2(question("x01", [["D2 제8조 ②"]])), {("x01", 1): {"retrieval": all_in("D2 제8조")}}, how="whole")
    [record] = config.RUNS_DIR.iterdir()
    monkeypatch.setattr(config, "FAKE_RUNS_DIR", tmp_path / "fake-runs")
    monkeypatch.setattr(config, "EVAL_CALLS_PER_ANSWER", 1_000_000)   # 호출 수는 프로세스마다 센다. 앞의 테스트가 부른 것까지 세어 막히지 않게 한다
    monkeypatch.setattr(sys, "argv", ["runner.py", "rag-whole", "--fake", "--evalset", "v2", "--repeats", "1"])
    runner.main()
    [path] = (tmp_path / "fake-runs").glob("*.jsonl")
    assert json.loads(path.read_text(encoding="utf-8").splitlines()[1])["retrieval"]["method"] == "whole" and "x01" in capsys.readouterr().out
    for module, argv in ((search_run, ["rag-whole"]), (trace, [str(record)])):
        monkeypatch.setattr(sys, "argv", ["x", *argv])
        with pytest.raises(SystemExit) as stopped:
            module.main()
        assert stopped.value.code not in (None, 0)
    assert not config.SEARCH_RUNS_DIR.exists() or not list(config.SEARCH_RUNS_DIR.iterdir())


def test_report_says_not_applicable(v2, question, all_in, found, write_run, cells):
    """찾지 않은 답의 순위는 0이 아니다. 찾은 답의 표는 그대로다."""
    cases = v2(question("x01", [["D2 제8조 ②"]]), question("x02", [["D4 제1조"]]))
    whole = report(write_run(cases, {("x01", 1): {"retrieval": all_in("D2 제8조", "D3 제4조")}, ("x02", 1): {"retrieval": all_in("D2 제8조", "D3 제4조")}}, how="whole"))
    assert "해당 없음" in whole and "0.00" not in whole and "1/2" in whole
    text = report(write_run(cases, {("x01", 1): {"retrieval": found("D2 제8조", used=1)}, ("x02", 1): {"retrieval": found("D2 제8조", used=1)}}, name="bbbb"))
    assert cells(text, "근거 있음")[:5] == ["2", "2", "0.50", "0.50", "0.50"]


def test_old_records_mean_all_documents(v2, question, found, write_run):
    from rag.versus import shelf_of
    from score import load_run
    cases = v2(question("x01", [["D2 제8조 ②"]]))
    run = write_run(cases, {("x01", 1): {"retrieval": found("D2 제8조")}}, docs=("D1", "D2", "D5", "N07"))
    meta = load_run(run).meta
    del meta["settings"]["retrieval"]["docs_scope"]
    assert set(shelf_of(meta)) == {"D1", "D2", "N07"}                 # D5는 판매자용이다
    meta["settings"]["retrieval"]["docs_scope"] = "handbook"
    assert set(shelf_of(meta)) == {"D1", "D2"}
    assert json.dumps(shelf_of(meta)) and registry.HANDBOOK.is_dir()
