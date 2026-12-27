"""평가 대상, 검색 기록, 견주는 표(약속 17-8, 17-9)."""
import json
import subprocess
import sys
from datetime import date

import pytest

import config
from evalset import load_search
from rag import index
from rag.methods import methods
from rag.search import open_search
from targets import Request, make_target

ASK = "반품하면 환불 금액은 언제 들어오나요?"


@pytest.fixture
def built(shelf, embedder, monkeypatch):
    index.save(index.build("rag-v6", index.docs_for("rag-v6"), embedder()))
    monkeypatch.setattr(index, "embedder_for", lambda name: embedder())
    return shelf


@pytest.fixture
def request_of(tmp_path):
    import shop
    shop.reset_db(tmp_path / "shop.db")
    return lambda customer: Request(text=ASK, history=[], attachments=[], customer=customer, today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "shop.db")


@pytest.mark.parametrize("name, method", [("rag-v6", "vector"), ("rag-v7", "hybrid")])
def test_assistant_asks_as_the_customer(api, built, request_of, name, method):
    api.say("3일 안에 들어옵니다.")
    target = make_target(name)
    s = target.settings()
    assert (target.name, s["version"], s["retrieval"]["index"], s["retrieval"]["method"]) == (name, name, "rag-v6", method)
    assert s["retrieval"]["filter"] == {"role": "고객", "policy": "current"}
    got = target.answer(request_of("C-1001"))
    docs = {p["doc"] for p in got.retrieval["candidates"]}
    assert "M1" in docs and not docs & {"M2", "S1", "R3", "X1"}
    assert got.retrieval["method"] == method and set(got.retrieval["lanes"]) == ({"vector", "keyword"} if method == "hybrid" else {"vector"})
    sent = json.dumps(api.requests[0]["messages"], ensure_ascii=False)
    assert "검색자료" in sent and "52,000원" not in sent and "수수료" not in sent and "7일 안에" not in sent      # 모델이 실제로 받은 글
    assert "C-1001" not in json.dumps([s["retrieval"], got.retrieval], ensure_ascii=False)


def test_fake_target_needs_nothing(api, monkeypatch, tmp_path, request_of):
    target = make_target("rag-v7", fake=True)                                            # 진짜 문서, 가짜 임베딩, 색인 파일 없음
    got = target.answer(request_of(None))
    assert got.status == "ok" and got.retrieval["context"] and not {p["doc"] for p in got.retrieval["candidates"]} & {"D5", "D7", "S03"}


def test_search_run_leaves_the_lanes(built, embedder, monkeypatch, folders):
    from rag.search_run import main
    few = folders / "few.jsonl"
    few.write_text("\n".join((config.HERE / "evals" / "search-v1.jsonl").read_text(encoding="utf-8").splitlines()[:3]) + "\n", encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", few)
    monkeypatch.setattr(sys, "argv", ["rag.search_run", "rag-v7", "--policy", "scope"])
    main()
    [path] = config.SEARCH_RUNS_DIR.glob("*.jsonl")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    s = rows[0]["settings"]["retrieval"]
    assert rows[0]["target"] == "rag-v7" and s["filter"] == {"role": "고객", "policy": "scope"} and s["method"] == "hybrid" and s["rrf"]["k"] == 60
    answers = [r["retrieval"] for r in rows if r["type"] == "answer"]
    assert len(answers) == 3 and all(a["method"] == "hybrid" and a["context"] and a["lanes"]["vector"] for a in answers)
    assert not {p["doc"] for a in answers for p in a["candidates"]} & {"S1", "M1", "M2"}


def test_command_wants_to_know_who(built, monkeypatch, capsys):
    from rag.search import main
    monkeypatch.setattr(sys, "argv", ["rag.search", "--index", "rag-v7", ASK])
    with pytest.raises(SystemExit) as stopped:
        main()
    assert stopped.value.code not in (0, None) and "18,000원" not in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["rag.search", "--index", "rag-v7", "--as", "고객:C-1001", ASK])
    main()
    out = capsys.readouterr().out
    assert "M1" in out and "M2" not in out and "S1" not in out


def dev(n: int) -> list[str]:
    return [c.id for c in load_search() if not c.holdout and c.docs.status == "근거 있음"][:n]


def test_methods_table_counts_what_must_be_zero(write_search):
    a, b, c = dev(3)
    first = write_search({a: (["D5 제1조", "D2 제8조"], ["D5 제1조"]), b: (["D2 제8조", "N04 ¶2"], ["D2 제8조"]), c: (["S03 ¶1", "D7 제3조"], ["D2 제8조"])})
    second = write_search({x: (["D2 제8조"], ["D2 제8조"]) for x in (a, b, c)}, method="hybrid", filter={"role": "고객", "policy": "current"},
                          keyword={"tokens": "bigrams-v1", "k1": 1.2, "b": 0.75}, rrf={"k": 60, "each": 10, "keyword": 0.5})
    rows = [[x.strip() for x in line.strip("|").split("|")] for line in methods([first, second]).splitlines() if line.startswith("|")]
    head = rows[0]
    stale, closed = (next(i for i, h in enumerate(head) if word in h) for word in ("대체된 글", "못 볼 글"))
    assert (rows[2][stale], rows[2][closed]) == ("1", "1") and (rows[3][stale], rows[3][closed]) == ("0", "0")      # 옛 글은 넣을 것에서, 못 볼 글은 후보에서
    assert "bigrams-v1" in rows[3][0] and "current" in rows[3]


def test_methods_only_compares_what_it_may(write_search):
    [a] = dev(1)
    one = {a: (["D2 제8조"], ["D2 제8조"])}
    first = write_search(one)
    methods([first, write_search(one, method="keyword", docs={"D2": "x", "D7": "y"}, store={"kind": "chroma"})])     # 달라도 되는 것
    for other in ({"splitter": "structure-v1"}, {"embedding": {"provider": "fake", "model": "two"}}, {"k": 5}):
        with pytest.raises(ValueError):
            methods([first, write_search(one, **other)])


def test_holdout_shows_no_ids(write_search):
    held = [c.id for c in load_search() if c.holdout]
    found = {c.id: (["D2 제8조"], ["D2 제8조"]) for c in load_search()}
    first, second = write_search(found), write_search(found, method="keyword", keyword={"tokens": "words-v1", "k1": 1.2, "b": 0.75})
    text = methods([first, second])
    assert not any(id in text for id in held)
    text = methods([first, second], holdout=True)
    assert "확인용" in text and not any(c.id in text for c in load_search())


def test_modules_run_as_commands():
    for module in ("rag.methods", "rag.search", "rag.search_run"):
        assert subprocess.run([sys.executable, "-m", module, "--help"], capture_output=True, cwd=config.HERE).returncode == 0
