"""에이전트 12장 인수 테스트의 준비물. 작은 시나리오와 손으로 쓴 기록을 만든다. 약속(33-1~33-5)에 있는 이름만 부른다. 고치지 않는다.

학습자의 evals/, logs/에는 아무것도 쓰지 않는다. 모델을 부르지 않는다.
"""
import json
import subprocess

import pytest

PAD = "20261203-1188"
FIT = {"order_id": PAD, "how": "주문 취소", "reason": "단순 변심", "amount": 89000}
SETTINGS = {"version": "{}", "model": "model-a", "output_config": {"effort": "low"}, "gates": {"order": 4}, "flow": {"name": "{}", "max": 3}}


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"TASK_RUNS_DIR": "task-runs", "FAKE_TASK_RUNS_DIR": "task-fake", "PATHS_DIR": "paths", "CAUSES_DIR": "causes", "FINAL_PATH": "final.json", "OPENED_PATH": "opened.jsonl"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    return tmp_path


class Desk:
    """작은 시나리오 묶음과 기록을 임시 폴더에 쓴다."""

    def __init__(self, folder):
        self.folder, self.sets = folder, {}

    def scenarios(self, name="s1", dev=("t01", "t02"), held=(), say=None):
        """시나리오의 판 하나. say={"t01": "말"}이면 그 시나리오의 지문이 달라진다."""
        from agent.scenario import Scenario
        found = [Scenario.model_validate({
            "id": id, "kind": "여러 단계", "title": f"제목{id}", "start": {"user": "C-1001", "role": "고객"}, "holdout": id in held, "needs": [],
            "expect": {"changes": [{"table": "refunds", "values": FIT}], "say": [[(say or {}).get(id, "89,000원")]]},
            "customer": {"goal": "패딩을 취소한다", "opening": "패딩 취소해 주세요."}, "approval": {"answer": "승인", "only": FIT}}) for id in (*dev, *held)]
        path = self.folder / f"{name}.jsonl"
        path.write_text("".join(s.model_dump_json() + "\n" for s in found), encoding="utf-8")
        self.sets[name] = {s.id: s for s in found}
        return str(path)

    def run(self, run_id, *, target="agent-a", source="s1", rounds=None, repeats=3, change=None, settings=None, **meta):
        """기록 하나. rounds={"t01": "oxo"}: 회차마다 o 성공, x 실패, l 상한, e 오류. 적지 않은 시나리오는 모두 성공이다.

        change(시도)는 줄을 고치거나 {"앞에 더할 무효 시도": …} 대신 시도의 목록을 돌려준다. settings는 설정에 덮어쓴다."""
        base = json.loads(json.dumps(SETTINGS).replace("{}", target))
        for key, value in (settings or {}).items():
            here = base
            *head, last = key.split(".")
            for part in head:
                here = here.setdefault(part, {})
            here[last] = value
        head = {"type": "meta", "run_id": run_id, "target": target, "label": "", "settings": base, "tools": ["create_return"], "roles": ["고객"], "scenarios": str(self.folder / f"{source}.jsonl"),
                "scenarios_hash": source, "snapshot": "same", "customer": {"kind": "script"}, "cases": list(self.sets[source]), "repeats": repeats, "retries": 1,
                "limits": {"calls": 16, "cost_krw": 40.0, "seconds": 300.0}, "started": f"2026-12-29T00:00:{len(run_id):02}", "commit": run_id[-3:], "dirty": False, "sdk": "0", "python": "3"} | meta
        lines = [head]
        for n in range(1, repeats + 1):
            for id, s in self.sets[source].items():
                made = self.attempt(s, n, ((rounds or {}).get(id) or "o" * repeats)[n - 1])
                more = change(made) if change else None
                lines += more if more else [made]
        path = self.folder / "task-runs" / f"{run_id}.jsonl"
        path.parent.mkdir(exist_ok=True)
        path.write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in [*lines, {"type": "end"}]), encoding="utf-8")
        return str(path)

    @staticmethod
    def attempt(s, n, how):
        won = how == "o"
        wrote = [{"table": "refunds", "kind": "생김", "key": "RF-1", "before": None, "after": dict(FIT)}] if won else []
        turn = {"said": "부탁해요.", "shown": s.expect.say[0][0] if won else "잠시만요.", "status": "error" if how == "e" else "ok", "stop": "answered", "limit": None, "task_id": None, "changed": ["refunds"] if won else [],
                "calls": 4, "cost_usd": 0.004, "seconds": 4.0, "tool_calls": []}
        return {"type": "attempt", "case": s.id, "round": n, "try": 1, "scenario_hash": s.fingerprint(), "end": {"l": "limit", "e": "error"}.get(how, "done"), "void": None, "turns": [turn],
                "approvals": [{"id": "apv-1", **FIT, "approved": True, "turn": 1}] if won else [], "changes": wrote, "calls": 17 if how == "l" else 4, "cost_usd": 0.004, "cost_krw": 5.0, "cost_complete": True,
                "seconds": 4.0, "waited": 0, "customer_cost_usd": 0.0, "memory": []}


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    made.scenarios()
    return made


@pytest.fixture
def plan():
    """plan({"앞": [기록…], "뒤": [기록…]}, changes=[…]) → 비교 하나."""
    def make(rows, changes=("gates",), **more):
        return {"name": "비교", "rows": [{"label": k, "runs": v} for k, v in rows.items()], "changes": list(changes), **more}
    return make


@pytest.fixture
def repo(tmp_path):
    """임시 폴더를 Git 저장소로 만든다. commit()은 지금 있는 것을 모두 커밋한다."""
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args], cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")

    def commit():
        git("add", "-A")
        git("commit", "-q", "--allow-empty", "-m", "x")
    return commit
