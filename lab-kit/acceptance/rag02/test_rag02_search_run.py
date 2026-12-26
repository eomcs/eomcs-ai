"""RAG 2장 인수 테스트: 생성 모델 없이 검색만 재고, 저장된 기록으로 센다(약속 파일 12-6, 12-7)."""
import json

import pytest

import config
from rag.report import report
from rag.search import VectorSearch
from rag.search_run import run_search


@pytest.fixture
def small(folders, monkeypatch, unit):
    """질문 다섯: 원문 하나, 바꿔 쓴 것 하나, 자료가 색인에 없는 것 하나, 근거 없음 하나, 확인용 하나."""
    def line(id, text, required=(), *, status="근거 있음", wording="원문", holdout=False):
        docs = {"status": status} | ({"required": [[unit(p) if "@" not in p else p for p in g] for g in required]} if required else {})
        return {"id": id, "text": text, "docs": docs, "wording": wording, "made_by": "교재(합성)", "holdout": holdout}
    path = folders / "search-small.jsonl"
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in (
        line("s001", "하루플러스의 회비는 월 얼마인가?", [["D4 제1조"]]),
        line("s002", "출고 전 주문은 앱의 주문 내역에서 바로 취소할 수 있나?", [["D2 제7조 ①"]], wording="바꿔 씀"),
        line("s003", "강원도 배송이 늦나요?", [["N07@00ac96 ¶1"]]),
        line("s004", "우주선도 파나요?", status="근거 없음"),
        line("s005", "보라색 장화 얼마예요?", [["D2 제11조 ②"]], holdout=True))), encoding="utf-8")
    monkeypatch.setattr(config, "SEARCHSET_PATH", path)
    return path


def lines_of(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_every_question_is_searched_once(api, small, built, embedder, folders):
    e = embedder()
    path = run_search("rag-v1", VectorSearch(built, e))
    meta, *answers, end = lines_of(path)
    assert path.parent == folders / "search-runs" and api.requests == []        # 생성 모델은 부르지 않는다
    assert meta["type"] == "meta" and meta["cases"] == ["s001", "s002", "s003", "s004", "s005"] == [a["case"] for a in answers]
    assert meta["run_id"] in path.name and meta["searchset"] == small.name and meta["searchset_hash"]
    assert meta["settings"]["retrieval"]["version"] == built.version and end["type"] == "end"
    assert all(len(a["retrieval"]["candidates"]) == 10 and a["retrieval"]["context"] == [] for a in answers)
    assert [kind for kind, _ in e.sent] == ["query"] * 5


def test_one_failure_does_not_stop_the_rest(small, built, embedder, row):
    path = run_search("rag-v1", VectorSearch(built, embedder(broken="회비")))
    _, first, *others, _ = lines_of(path)
    assert first["status"] == "error" and "연결하지 못했다" in first["retrieval"]["error"] and first["retrieval"]["candidates"] == []
    assert {a["status"] for a in others} == {"ok"}
    text = report(path)
    assert row(text, "그 가운데 색인에 문서가 있음")[:3] == ["2", "2", "0.50"]     # 실패한 질문은 빼지 않고 0으로 센다
    assert "검색 실패" in text


def test_numbers_come_from_the_record_alone(api, small, built, embedder, row):
    path = run_search("rag-v1", VectorSearch(built, embedder()))
    text = report(path)
    assert "| 범위 | 문항 | 답 | hit@3 | recall@3 | 모두@3 | MRR |" in text
    assert row(text, "그 가운데 색인에 문서가 있음")[:3] == ["2", "2", "1.00"]
    assert row(text, "근거 있음")[:3] == ["3", "3", "0.67"]                        # 자료가 없어 못 찾은 것도 센다
    lines = lines_of(path)
    for answer in lines[1:-1]:
        answer["retrieval"]["candidates"] = []
    path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")
    assert row(report(path), "근거 있음")[2] == "0.00"                              # 다시 찾지 않고 기록으로 셌다


def test_holdout_question_is_hidden(small, built, embedder):
    path = run_search("rag-v1", VectorSearch(built, embedder()))
    for text in (report(path), report(path, holdout=True)):
        assert "s005" not in text and "장화" not in text and "제11조" not in text
