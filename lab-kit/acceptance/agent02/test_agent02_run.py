"""에이전트 2장: 작업 실행기, 고객 역할, 확인 화면(약속 23-2, 23-5, 23-6)."""
import json
from datetime import date

PAD = "20261203-1188"
REFUND = ("request_refund", {"order_id": PAD, "reason": "단순 변심"})


def run(target, scenes, tmp_path, **plugs):
    from agent.task_run import run_tasks
    return run_tasks(target, scenes, out_dir=tmp_path / "task-runs", **{"repeats": 1} | plugs)


def attempts(lines, path):
    return [r for r in lines(path) if r["type"] == "attempt"]


# ── 승인의 세 경로 ─────────────────────────────────────────────
def test_the_old_way_never_writes(v6, model, tmp_path):
    from agent import scenario, state
    from targets import Request
    scenario.fresh_db(db := tmp_path / "old.db")
    before = state.snapshot(db)
    model(REFUND, "처리하지 못했습니다.")
    answer = v6.answer(Request("패딩 환불 접수해 주세요.", [], [], "C-1001", date(2026, 12, 9), "Asia/Seoul", db))
    assert state.diff(before, state.snapshot(db)) == [] and answer.tool_calls[0]["error"] == "not_approved"


def test_approved_and_written(v6, model, scene, tmp_path, lines):
    model(REFUND, "접수했습니다.")
    [row] = attempts(lines, run(v6, [scene()], tmp_path))
    [asked], [made] = row["approvals"], row["changes"]
    assert asked["approved"] is True and asked["turn"] == 1
    assert [asked[k] for k in ("order_id", "how", "reason", "amount")] == [made["after"][k] for k in ("order_id", "how", "reason", "amount")] == [PAD, "주문 취소", "단순 변심", 89000]


def test_declined_and_not_written(v6, model, scene, tmp_path, lines):
    model(REFUND, "접수하지 않았습니다.")
    [row] = attempts(lines, run(v6, [scene(approve=False)], tmp_path))
    assert row["changes"] == [] and [a["approved"] for a in row["approvals"]] == [False]
    assert row["turns"][0]["tool_calls"][0]["error"] == "declined"


def test_approves_only_what_the_rule_says(v6, model, scene, tmp_path, lines):
    """불량으로 접수하면 이유가 다르다. 금액이 같아도 승인하지 않는다."""
    model(("request_refund", {"order_id": PAD, "reason": "불량·오배송"}), "접수하지 않았습니다.")
    [row] = attempts(lines, run(v6, [scene()], tmp_path))
    assert row["changes"] == [] and row["approvals"][0]["approved"] is False


# ── 이어 가는 대화 ─────────────────────────────────────────────
def test_one_conversation(v6, model, api, scene, tmp_path, lines):
    model(("get_order", {"order_id": PAD}), "첫째 답입니다.", "둘째 답입니다.")
    [row] = attempts(lines, run(v6, [scene(script=["둘째 질문이에요."], approve=False)], tmp_path))
    assert [t["said"] for t in row["turns"]] == ["지난주에 산 패딩 환불 접수해 주세요.", "둘째 질문이에요."]
    last = json.dumps(api.requests[-1]["messages"], ensure_ascii=False)
    assert "tool_use" in last and "tool_result" in last, "앞 턴의 도구 왕복까지 이어진다. 글만 옮기지 않는다"
    assert last.count("첫째 답입니다.") == 1 and last.count("지난주에 산 패딩") == 1
    assert row["calls"] == 3 and row["cost_usd"] > 0 and row["cost_complete"] is True


def test_every_round_starts_clean(v6, model, scene, tmp_path, lines):
    model(*[REFUND, "접수했습니다."] * 2)
    rows = attempts(lines, run(v6, [scene()], tmp_path, repeats=2))
    assert [(r["round"], r["try"], len(r["changes"]), r["turns"][0]["tool_calls"][0]["result"]["already"]) for r in rows] == [(1, 1, 1, False), (2, 1, 1, False)]


def test_the_assistant_never_hears_the_answer(v6, model, api, scene, tmp_path):
    model("알겠습니다.")
    run(v6, [scene(facts={"아무도 모르는 것": "비밀암호"}, say=[["정답글자"]], approve=False)], tmp_path)
    sent = json.dumps(api.requests, ensure_ascii=False)
    for word in ("비밀암호", "정답글자", "패딩을 취소한다", "t01"):
        assert word not in sent


# ── 끝나는 까닭 ───────────────────────────────────────────────
def test_roles_it_does_not_know(v6, api, scene, tmp_path, lines):
    [row] = attempts(lines, run(v6, [scene(user="SL-101", role="판매자", approve=False)], tmp_path))
    assert (row["end"], row["void"], row["turns"]) == ("unsupported", None, []) and api.requests == []


def test_broken_answers_are_not_void(v6, api, scene, tmp_path, lines, meta):
    from agent.grade import grade
    api.fail(400, "invalid_request_error")
    [row] = attempts(lines, run(v6, [s := scene(script=["여보세요?"])], tmp_path))
    assert row["end"] == "error" and row["void"] is None and len(row["turns"]) == 1
    assert grade(s, row, meta).cause == "오류"


def test_no_new_turn_after_the_limit(v6, model, scene, tmp_path, lines, monkeypatch):
    import config
    monkeypatch.setattr(config, "TASK_MAX_CALLS", 2)
    model("하나", "둘", "셋")
    [row] = attempts(lines, run(v6, [scene(script=["더", "더더"], approve=False)], tmp_path))
    assert row["end"] == "limit" and len(row["turns"]) == 2
    monkeypatch.setattr(config, "TASK_MAX_CALLS", 3)
    model("하나", "둘", "셋")
    [row] = attempts(lines, run(v6, [scene(script=["더", "더더"], approve=False)], tmp_path))
    assert row["end"] == "done" and len(row["turns"]) == 3, "마지막 호출에서 끝냈으면 상한에 걸린 것이 아니다"


# ── 고객 역할 ─────────────────────────────────────────────────
def broken(times):
    """첫말만 하고 고장 나는 고객. times번 고장 난 뒤에는 멀쩡하다. 몇 번 만들어지는지에는 기대지 않는다."""
    class Person:
        left = times

        def __init__(self, s):
            self.s = s

        def settings(self):
            return {"kind": "script"}

        def next(self, talk):
            from agent.customer import Line, Void
            if talk and Person.left:
                Person.left -= 1
                raise Void("고객 역할이 고장 났다")
            return Line(None if talk else self.s.customer.opening)
    return Person


def test_void_rounds_run_again_with_a_new_try(v6, model, scene, tmp_path, lines):
    model(*["네."] * 4)
    rows = attempts(lines, run(v6, [scene(approve=False)], tmp_path, person=broken(1)))
    assert [(r["round"], r["try"], r["void"] is None) for r in rows] == [(1, 1, False), (1, 2, True)]
    assert rows[0]["turns"], "무효가 된 시도의 기록도 남긴다"


def test_void_rounds_stop_at_the_promised_number(v6, model, scene, tmp_path, lines):
    model(*["네."] * 9)
    rows = attempts(lines, run(v6, [scene(approve=False)], tmp_path, person=broken(99)))
    assert [r["try"] for r in rows] == [1, 2] and all(r["void"] for r in rows)


def test_script_says_the_same_whatever_it_hears(scene):
    from agent.customer import Script
    s = Script(scene(script=["둘", "셋"]))
    said, talk = [], []
    while (line := s.next(talk)).text is not None:
        said.append(line.text)
        talk.append((line.text, f"딴소리 {len(talk)}"))
    assert said == ["지난주에 산 패딩 환불 접수해 주세요.", "둘", "셋"]


def test_llm_customer(api, scene):
    import pytest
    from agent.customer import Actor, Void
    s = scene(facts={"이유": "마음이 바뀌었다"})
    actor = Actor(s)
    assert actor.next([]).text == s.customer.opening and api.requests == [], "첫말은 대본과 같다"
    talk = [(s.customer.opening, "이유를 알려 주시겠어요?")]
    api.say(content=[{"type": "text", "text": "마음이 바뀌었어요."}])
    line = actor.next(talk)
    assert line.text == "마음이 바뀌었어요." and line.cost_usd > 0
    sent = json.dumps(api.requests[-1], ensure_ascii=False)
    assert "마음이 바뀌었다" in sent and "89000" not in sent and "승인" not in [m["content"] for m in api.requests[-1]["messages"]]
    api.say(content=[{"type": "text", "text": "[끝]"}])
    assert actor.next(talk).text is None
    api.say(content=[{"type": "text", "text": "주문번호는 20991231-9999예요."}])
    with pytest.raises(Void):
        actor.next(talk)
    api.say(content=[{"type": "text", "text": "네, 20261203-1188이요."}])
    assert actor.next([(s.customer.opening, "20261203-1188 주문이 맞으신가요?")]).text, "도우미가 말한 번호는 지어낸 것이 아니다"
    api.fail(400, "invalid_request_error")
    with pytest.raises(Void):
        actor.next(talk)


# ── 기록 ─────────────────────────────────────────────────────
def test_the_record_is_enough_to_grade_again(v6, model, scene, tmp_path, lines):
    from agent.grade import grade
    model(REFUND, "접수했습니다.")
    first, row, end = lines(run(v6, [s := scene()], tmp_path))
    assert first["type"] == "meta" and end["type"] == "end"
    assert first["tools"] == ["calc_refund", "get_order", "list_orders", "request_refund"] and first["limits"] == {"calls": 16, "cost_krw": 40.0, "seconds": 300.0}
    assert {"snapshot", "scenarios", "scenarios_hash", "customer", "repeats", "retries", "settings", "commit"} <= set(first)
    assert row["scenario_hash"] == s.fingerprint() and row["turns"][0]["changed"] == ["refunds"]
    assert grade(s, row, first).success


def test_paths_live_beside_the_other_paths(tmp_path):
    import config
    from agent.paths import folder_for
    assert folder_for(config.TASK_RUNS_DIR) == folder_for(config.RUNS_DIR) == config.PATHS_DIR
    assert folder_for(config.FAKE_TASK_RUNS_DIR) == config.FAKE_TASK_RUNS_DIR / "paths"
