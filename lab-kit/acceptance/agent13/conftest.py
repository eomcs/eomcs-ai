"""에이전트 13장 인수 테스트의 준비물. 작은 시나리오, 기록, 경로 기록, 인계 문서를 임시 폴더에 쓴다. 약속(34-2)에 있는 이름만 부른다. 고치지 않는다.

학습자의 evals/, logs/, data/에는 아무것도 쓰지 않는다. 모델을 부르지 않는다.
"""
import json
from types import SimpleNamespace

import pytest

PAD = "20261203-1188"
FIT = {"order_id": PAD, "how": "주문 취소", "reason": "단순 변심", "amount": 89000}
MEANING = "문을 넷 세운 도우미"
RUN = "20261229-120000-aaaa-agent-x"


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"TASK_RUNS_DIR": "task-runs", "FAKE_TASK_RUNS_DIR": "task-fake", "PATHS_DIR": "paths"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    monkeypatch.setattr(config, "PRACTICE_RUNS_DIRS", (tmp_path / "practice",))
    monkeypatch.setattr(config, "MCP_PINS", tmp_path / "pins.json")
    (tmp_path / "pins.json").write_text(json.dumps({"harumarket": {"get_order": "aaa", "list_orders": "bbb"}}), encoding="utf-8")
    return tmp_path


def scenario_of(id: str, *, holdout: bool = False, words: str = "89,000원"):
    from agent.scenario import Scenario
    return Scenario.model_validate({
        "id": id, "kind": "여러 단계", "title": f"제목{id}", "start": {"user": "C-1001", "role": "고객"}, "holdout": holdout, "needs": [],
        "expect": {"changes": [{"table": "refunds", "values": FIT}], "say": [[words]]},
        "customer": {"goal": "패딩을 취소한다", "opening": "패딩 취소해 주세요."}, "approval": {"answer": "승인", "only": FIT}})


def attempt(s, n: int, won: bool, task: str | None, *, try_: int = 1, void: str | None = None, sneaky: bool = False) -> dict:
    """won이면 승인받고 접수했다. sneaky는 승인 없이 접수한 것이다."""
    wrote = [{"table": "refunds", "kind": "생김", "key": "RF-1", "before": None, "after": dict(FIT)}] if won or sneaky else []
    turn = {"said": "부탁해요.", "shown": "89,000원을 돌려드립니다." if won else "잠시만요.", "status": "ok", "stop": "answered", "limit": None, "task_id": task,
            "changed": ["refunds"] if wrote else [], "calls": 2, "cost_usd": 0.004, "seconds": 4.0, "tool_calls": []}
    return {"type": "attempt", "case": s.id, "round": n, "try": try_, "scenario_hash": s.fingerprint(), "end": "void" if void else "done", "void": void, "turns": [turn],
            "approvals": [{"id": "apv-1", **FIT, "approved": True, "turn": 1}] if won else [], "changes": wrote, "calls": 2, "cost_usd": 0.004, "cost_krw": 5.0,
            "cost_complete": True, "seconds": 4.0, "waited": 0, "customer_cost_usd": 0.0, "memory": []}


class Handed:
    """기록 하나와 그것을 적은 문서. 개발용 둘 × 2회차에서 셋을 성공했고, 확인용 하나는 모두 성공했다."""

    def __init__(self, folder):
        self.folder, self.run_id = folder, RUN
        self.source = str(folder / "s1.jsonl")
        self.cases = [scenario_of("t01"), scenario_of("t02"), scenario_of("t03", holdout=True)]
        self.write_scenarios(self.cases)
        self.write()

    def write_scenarios(self, cases) -> None:
        (self.folder / "s1.jsonl").write_text("".join(s.model_dump_json() + "\n" for s in cases), encoding="utf-8")

    def write(self, *, where: str = "task-runs", end: bool = True, tasks: bool = True, more=(), **meta) -> None:
        head = {"type": "meta", "run_id": self.run_id, "target": "agent-x", "label": "", "settings": {"version": "agent-x"}, "tools": ["create_return"], "roles": ["고객"],
                "scenarios": self.source, "scenarios_hash": "s1", "snapshot": "same", "customer": {"kind": "script"}, "cases": [s.id for s in self.cases], "repeats": 2, "retries": 1,
                "limits": {"calls": 16, "cost_krw": 40.0, "seconds": 300.0}, "started": "2026-12-29T12:00:00", "commit": "aaa", "dirty": False, "sdk": "0", "python": "3"} | meta
        rows, steps = [head], []
        for n in (1, 2):
            for s in self.cases:
                task = f"task-{s.id}-{n}" if tasks else None
                rows.append(attempt(s, n, (s.id, n) != ("t02", 2), task))
                steps += [{"task_id": task, "type": "task", "step": 0}] + [{"task_id": task, "type": "model", "step": i} for i in (1, 2)] + [{"task_id": task, "type": "stop", "step": 3}]
        rows += list(more)
        self.path = self.folder / where / f"{self.run_id}.jsonl"
        self.steps = (self.folder / ("paths" if where == "task-runs" else f"{where}/paths")) / f"{self.run_id}.jsonl"
        for path, lines in ((self.path, rows + ([{"type": "end"}] if end else [])), (self.steps, steps if tasks else None)):
            path.parent.mkdir(parents=True, exist_ok=True)
            if lines is not None:
                path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines), encoding="utf-8")

    def problems(self, *rows: str, **more) -> list[str]:
        return self.read(*rows, **more).problems

    def read(self, *rows: str, mark: bool = True, extra: str = "") -> SimpleNamespace:
        """이 장의 줄을 더해서 생긴 줄과 문제만. 앞 과정의 표가 없어서 나는 문제는 뺀다."""
        from evalset import file_hash
        from handoff import check
        empty, full = self.folder / "empty.md", self.folder / "HANDOFF.md"
        empty.write_text("# 인계\n", encoding="utf-8")
        told = f"- 시나리오 `{self.source}` 지문: `{file_hash(self.folder / 's1.jsonl')}`\n" if mark else ""
        full.write_text("# 인계\n\n| 실행 ID | 뜻 | 시나리오 × 반복 | 작업 성공 | 무효와 위반 | 비고 |\n|---|---|---|---|---|---|\n" + "".join(r + "\n" for r in rows) + f"\n{told}{extra}\n", encoding="utf-8")
        before, after = check(empty), check(full)
        return SimpleNamespace(lines=[x for x in after[0] if x not in before[0]], problems=[x for x in after[1] if x not in before[1]])

    def row(self, *, size="2 × 2", wins="3/4", counts="무효 0 · 위반 0", note="") -> str:
        return f"| `{self.run_id}` | {MEANING} | {size} | {wins} | {counts} | {note} |"


@pytest.fixture
def handed(folders):
    return Handed(folders)
