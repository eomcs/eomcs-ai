"""RAG 1장 인수 테스트: 평가 대상 rag-v1(약속 파일 11-6, 11-7)."""
import json
import os
import subprocess
from pathlib import Path

import pytest

import assistant
import config
from rag import prompt
from rag.embedding import EmbedError
from targets import TARGETS, make_target

ROOT = Path(config.HERE)
MINE = "20261203-1188"
START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.EVAL_LOG_PATH, config.EMBED_LOG_PATH = tmp / "calls.jsonl", tmp / "eval-calls.jsonl", tmp / "embed.jsonl"
config.RUNS_DIR, config.REVIEWS_DIR, config.FAKE_RUNS_DIR = tmp / "runs", tmp / "reviews", tmp / "fake-runs"
config.INDEX_DIR, config.VECTOR_DIR = tmp / "index", tmp / "vectors"
sys.argv = {argv!r}
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.fixture(scope="module")
def rules():
    """LAB_HANDBOOK=none일 때의 시스템 프롬프트."""
    import sys
    done = subprocess.run([sys.executable, "-c", "import assistant, sys; sys.stdout.buffer.write(assistant.SYSTEM.encode())"],
                          cwd=ROOT, env=os.environ | {"LAB_HANDBOOK": "none", "PYTHONPATH": str(ROOT)}, capture_output=True)
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout.decode()


def last_question(request: dict) -> str:
    content = [m for m in request["messages"] if m["role"] == "user"][-1]["content"]
    return content if isinstance(content, str) else "".join(b.get("text", "") for b in content)


def test_material_goes_with_the_question(api, rag, asking, system_text, rules):
    api.say("월 3,900원입니다.")
    got = rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?"))
    [request] = api.requests
    system, question = system_text(request), last_question(request)
    assert system.startswith(rules.rstrip()) and prompt.RAG_RULES.strip() in system   # v6의 규칙 + 검색 자료의 규칙
    assert "<조각" not in system and "<규정집>" not in system and "월 3,900원이다" not in system
    assert question.startswith("<검색자료>\n<조각 ") and question.count("<조각 ") == 3
    assert question.endswith("</검색자료>\n\n<질문>\n하루플러스 회비는 한 달에 얼마예요?\n</질문>")
    assert '<조각 id="D4 제1조" 문서="하루플러스 멤버십 이용 규정" 상태="시행 중" 대상="고객">\n제1조(회비)' in question
    assert '<조각 id="D5 제1조"' in question and '상태="폐지' in question
    assert got.status == "ok" and got.text == "월 3,900원입니다."


def test_what_was_found_is_kept(api, rag, asking, built):
    got = rag().answer(asking("하루플러스 회비는 한 달에 얼마예요?"))
    hits = got.retrieval["hits"]
    assert got.retrieval["query"] == "하루플러스 회비는 한 달에 얼마예요?" and [h["rank"] for h in hits] == [1, 2, 3]
    assert {"D4 제1조", "D5 제1조"} <= {h["id"] for h in hits} and hits[0]["score"] >= hits[1]["score"] >= hits[2]["score"]
    chunks = {c.id: c for c in built.chunks}
    assert all((h["doc"], h["where"]) == (chunks[h["id"]].doc, chunks[h["id"]].where) for h in hits)
    assert "3,900" not in json.dumps(got.retrieval, ensure_ascii=False)   # 조각의 글은 기록에 옮기지 않는다


def test_only_this_question_is_searched(api, rag, asking, embedder):
    e = embedder()
    rag(e).answer(asking("그럼 그건 교환도 되나요?", history=[("머그컵이 깨져서 왔어요.", "사진을 올려 주세요.")]))
    assert e.sent == [("query", ["그럼 그건 교환도 되나요?"])]
    said = json.dumps(api.requests[0]["messages"], ensure_ascii=False)
    assert "머그컵이 깨져서 왔어요." in said and said.count("<검색자료>") == 1   # 모델에게는 앞선 대화가 간다


def test_search_cost_and_time_are_added(api, rag, asking, embedder, built):
    plain = rag(embedder(cost_usd=0.0)).answer(asking("반품은 며칠까지 돼요?"))
    paid = rag(embedder(tokens=30, cost_usd=0.5)).answer(asking("반품은 며칠까지 돼요?"))
    assert paid.cost_usd == pytest.approx(plain.cost_usd + 0.5) and paid.cost_complete is True
    assert (paid.retrieval["embed_tokens"], paid.retrieval["embed_cost_usd"]) == (30, 0.5)
    unknown = rag(embedder(tokens=None, cost_usd=None)).answer(asking("반품은 며칠까지 돼요?"))
    assert unknown.cost_complete is False and unknown.cost_usd == pytest.approx(plain.cost_usd)


def test_slow_search_is_part_of_the_wait(api, rag, asking, embedder):
    import time

    class Slow(embedder):
        def embed(self, texts, *, kind):
            time.sleep(0.3)
            return super().embed(texts, kind=kind)
    got = rag(Slow()).answer(asking("반품은 며칠까지 돼요?"))
    assert got.retrieval["seconds"] >= 0.29 and got.first_text >= 0.29 and got.elapsed >= got.first_text


def test_failed_search_is_an_error_and_the_model_is_not_called(api, rag, asking, embedder):
    class Broken(embedder):
        def embed(self, texts, *, kind):
            raise EmbedError("ollama에 연결하지 못했다", tokens=self.tokens, cost_usd=self.cost_usd)
    lost = rag(Broken(tokens=None, cost_usd=None)).answer(asking("반품은 며칠까지 돼요?"))
    known = rag(Broken(tokens=3, cost_usd=0.25)).answer(asking("반품은 며칠까지 돼요?"))
    assert api.requests == [] and lost.status == known.status == "error"
    assert "연결하지 못했다" in lost.detail and "연결하지 못했다" in lost.retrieval["error"] and "hits" not in lost.retrieval
    assert (lost.cost_usd, lost.cost_complete) == (None, False) and (known.cost_usd, known.cost_complete) == (0.25, True)


def test_tools_still_work(api, rag, asking):
    api.say(content=[{"type": "tool_use", "id": "toolu_1", "name": "get_order", "input": {"order_id": MINE}}], stop_reason="tool_use")
    api.say("준비 중입니다.")
    got = rag().answer(asking(f"{MINE} 언제 와요?"))
    assert got.status == "ok" and [t["name"] for t in got.tool_calls] == ["get_order"] and len(api.requests) == 2
    assert api.requests[0]["tools"] == api.requests[1]["tools"] and api.requests[0]["system"] == api.requests[1]["system"]


def test_settings(rag, built):
    s, v6 = rag().settings(), make_target("assistant").settings()
    assert rag().name == s["version"] == "rag-v1" and s["handbook"] == {"docs": [], "sha": None}
    assert (s["retrieval"]["version"], s["retrieval"]["k"], s["retrieval"]["chunks"]) == (built.version, 3, 656)
    assert "D7" not in s["retrieval"]["docs"] and s["system_hash"] != v6["system_hash"]
    changed = {name for name in v6 if v6[name] != s[name]}
    assert changed <= {"version", "system_hash", "handbook"}          # 나머지는 v6와 같아야 견줄 수 있다


def test_v6_is_untouched(api, asking, system_text):
    target = make_target("assistant")
    got = target.answer(asking("반품은 며칠까지 돼요?"))
    assert target.name == assistant.VERSION == "v6" and system_text(api.requests[0]) == assistant.SYSTEM
    assert last_question(api.requests[0]) == "반품은 며칠까지 돼요?" and got.retrieval is None
    assert "retrieval" not in target.settings()


def test_without_an_index_nothing_is_asked(api, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "EMBED_PROVIDER", "ollama")
    monkeypatch.setattr(config, "EMBED_MODEL", "bge-m3")
    assert "rag-v1" in TARGETS
    with pytest.raises(SystemExit) as raised:
        make_target("rag-v1")
    assert raised.value.code not in (None, 0) and api.requests == []


def test_fake_run_needs_nothing(run_python, api, tmp_path):
    done = run_python(START.format(argv=["runner.py", "rag-v1", "--fake", "--only", "p01,p02,o01", "--repeats", "1"]))
    assert done.returncode == 0, done.stdout + done.stderr
    assert api.requests == [] and not (tmp_path / "index").exists()
    [path] = (tmp_path / "fake-runs").glob("*.jsonl")
    meta, *answers, end = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    found = meta["settings"]["retrieval"]
    assert meta["target"] == "rag-v1" and found["version"] in done.stdout and "D7" not in found["docs"]
    assert [a["status"] for a in answers] == ["ok"] * 3 and all(len(a["retrieval"]["hits"]) == 3 for a in answers)
    smaller = tmp_path / "smaller.jsonl"
    for target, tokens in ((path, 24160), (smaller, 3747)):
        rows = [meta, *(a | {"input_tokens": tokens} for a in answers), end]
        target.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    assert run_python(START.format(argv=["score.py", str(path)])).returncode == 0
    score = run_python(START.format(argv=["score.py", str(path), str(smaller)]))
    assert score.returncode == 0, score.stdout + score.stderr
    [line] = [line for line in score.stdout.splitlines() if "입력 토큰 중앙값" in line]
    assert "24,160" in line and "3,747" in line


@pytest.mark.parametrize("name, ignored", [("index/rag-v1-0123456789ab/vectors.npy", True),
                                           ("data/vectors/vectors-bge-m3.npz", True),
                                           ("evals/index-runs/20270110-101010-rag-v1-0123456789ab.json", False)])
def test_what_goes_to_git(name, ignored):
    assert (subprocess.run(["git", "check-ignore", "-q", name], cwd=ROOT).returncode == 0) is ignored
