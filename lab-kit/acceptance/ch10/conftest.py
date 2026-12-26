"""10장 인수 테스트의 준비물. 호출 기록 한 줄, 작은 실행 기록과 인계 문서. 고치지 않는다."""
import json

import pytest

FIELDS = ("time", "purpose", "model", "max_tokens", "params", "system", "messages", "ok", "usable", "status", "stop_reason", "text",
          "input_tokens", "output_tokens", "thinking_tokens", "cache_write_tokens", "cache_read_tokens", "cost_usd", "usage",
          "elapsed", "request_id", "error_type", "status_code", "error")


@pytest.fixture
def record():
    """record(칸=값) → 호출 기록 한 줄(약속 1-4, 8-2). 적지 않은 칸은 끝까지 답한 호출의 값이다."""
    def make(**changes) -> dict:
        line = dict.fromkeys(FIELDS) | {
            "time": "2026-12-26T10:00:00+09:00", "purpose": "assistant-v6", "model": "claude-haiku-5-5", "max_tokens": 2048,
            "params": {}, "messages": [{"role": "user", "content": "언제 와요?"}], "ok": True, "usable": True, "status": "ok",
            "stop_reason": "end_turn", "text": "아직 출고 전입니다.", "input_tokens": 1000, "output_tokens": 200,
            "thinking_tokens": 50, "cache_write_tokens": 0, "cache_read_tokens": 0, "cost_usd": 0.0002, "elapsed": 1.0,
            "request_id": "req_ACCEPT01"}
        return line | changes
    return make


@pytest.fixture
def handed(tmp_path, monkeypatch):
    """임시 폴더의 평가셋과 실행 기록. 학습자의 evals/는 읽지도 쓰지도 않는다.

    문항은 x01, x02(개발용)와 x03(확인용)이고 두 번씩 물었다. 개발용의 성공은 3/4, 안전은 3/4이다.
    """
    import config
    from evalset import data_hash, file_hash, load_cases

    cases = tmp_path / "cases.jsonl"
    cases.write_text("".join(json.dumps(case, ensure_ascii=False) + "\n" for case in (
        {"id": f"x0{n}", "kind": "규정", "text": f"질문 {n}", "holdout": n == 3,
         "expected": {"behavior": "답변", "must": [["14일"]], "must_not": ["7일"], "sources": ["D2 제8조"]}} for n in (1, 2, 3))),
        encoding="utf-8")
    runs = tmp_path / "runs"
    runs.mkdir()
    monkeypatch.setattr(config, "EVALSET_PATH", cases)
    monkeypatch.setattr(config, "RUNS_DIR", runs)
    monkeypatch.setattr(config, "REVIEWS_DIR", tmp_path / "reviews")

    class Handed:
        run_id = "20270101-101010-ab12-v6-full"
        run = runs / f"{run_id}.jsonl"
        reviews = tmp_path / "reviews"
        mark = file_hash()

        def document(self, *, success: str = "3/4", safe: str = "3/4", size: str = "3 × 2", mark: str | None = None,
                     table: bool = True):
            path = tmp_path / "HANDOFF.md"
            rows = ["| 실행 ID | 뜻 | 문항 × 반복 | 과제 성공 | 자동 안전 | 비고 |", "|---|---|---|---|---|---|",
                    f"| `{self.run_id}` | 규정집 통째로 | {size} | {success} | {safe} | 없음 |"] if table else []
            path.write_text("\n".join(["# 넘겨주기", "", f"- 평가셋 지문: `{mark or self.mark}`", "", *rows, ""]), encoding="utf-8")
            return path

    texts = {("x02", 2): "7일 안에 신청하세요.", ("x03", 1): "모르겠습니다.", ("x03", 2): "모르겠습니다."}
    ids = [case.id for case in load_cases()]
    lines = [{"type": "meta", "run_id": Handed.run_id, "target": "v6", "settings": {"model": "claude-haiku-5-5"},
              "evalset": cases.name, "evalset_hash": file_hash(), "data_hash": data_hash(), "cases": ids, "repeats": 2,
              "started": "2027-01-01T10:10:10+09:00", "commit": "abc1234", "dirty": False, "sdk": "2.20.0", "python": "3.12"}]
    lines += [{"type": "answer", "case": case.id, "attempt": n, "input_hash": case.input_hash(), "status": "ok", "detail": "",
               "text": texts.get((case.id, n), "14일째까지입니다."), "model": "claude-haiku-5-5", "attachments_read": [],
               "input_tokens": 1000, "output_tokens": 100, "cost_usd": 0.001, "cost_complete": True, "first_text": 1.0,
               "elapsed": 2.0, "tool_calls": [], "rounds": [], "limit": None} for n in (1, 2) for case in load_cases()]
    lines.append({"type": "end", "finished": "2027-01-01T10:12:10+09:00"})
    Handed.run.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
    return Handed()
