"""과정을 닫는다(약속 34-3, 34-4): 봉인 시나리오, 이 저장소의 인계 문서, 검토용 Skill, 내 작업 방식 한 장."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TASK = re.compile(r"^\| *`(\d{8}-\d{6}-[0-9a-f]{4}-[^`]+)` *\|[^|]*\| *(\d+) *× *(\d+) *\| *\d+/\d+ *\| *무효 \d+ · 위반 \d+ *\|", re.M)


def lines(name: str) -> list[dict]:
    return [json.loads(x) for x in (ROOT / "evals" / name).read_text(encoding="utf-8").splitlines() if x.strip()]


def handoff() -> str:
    return (ROOT / "evals" / "HANDOFF.md").read_text(encoding="utf-8")


def test_check_spec_knows_what_to_look_for_in_agents():
    """여섯 가지가 있고, 이 저장소의 파일 이름은 없다. 다른 저장소에서도 쓴다. RAG의 절도 그대로 있다."""
    text = (ROOT / ".claude" / "skills" / "check-spec" / "SKILL.md").read_text(encoding="utf-8")
    _, head, body = re.split(r"^---\s*$", text, maxsplit=2, flags=re.M)
    assert "disable-model-invocation: true" in head and "context: fork" in head
    assert re.search(r"^## RAG에서 확인할 것\s*$", body, re.M)
    [section] = re.findall(r"^## 에이전트에서 확인할 것\s*$(.*?)(?=^## |\Z)", body, flags=re.M | re.S)
    for words in (("상한",), ("권한",), ("승인", "확인"), ("재개", "건"), ("기억",), ("경로",)):
        assert all(word in section for word in words), words
    ours = [p.name for p in [*ROOT.glob("*.py"), *ROOT.glob("rag/*.py"), *ROOT.glob("agent/*.py")] if p.name != "__init__.py" and p.name in body]
    assert ours == []


def test_sealed_scenarios_stay_out_of_every_edition():
    sealed = lines("sealed-agent.jsonl")
    assert [s["id"] for s in sealed] == ["z01", "z02", "z03", "z04", "z05"]
    told = {s["customer"]["opening"] for s in sealed}
    for name in ("tasks-v1.jsonl", "tasks-v2.jsonl", "tasks-memory-v1.jsonl"):
        assert not told & {s["customer"]["opening"] for s in lines(name)}, name


def test_this_repository_can_be_handed_over(run_python, api):
    done = run_python(file="handoff.py")
    assert done.returncode == 0, done.stdout + done.stderr
    assert api.requests == []
    rows = TASK.findall(handoff())
    assert len({m[1] for id, *_ in rows if (m := re.search(r"-(agent-v\d+)", id))}) >= 2, "최종과 기준, 두 버전의 작업 점수가 없다"
    assert any(count == "5" for _, count, _ in rows), "봉인 시나리오로 잰 점수가 없다"


def test_the_document_tells_what_the_scores_stand_on():
    text = handoff()
    assert re.search(r"시나리오 `tasks-v\d` 지문: *`[0-9a-f]{12}`", text)
    assert re.search(r"시나리오 `evals/sealed-agent\.jsonl` 지문: *`[0-9a-f]{12}`", text)
    assert re.search(r"시작 데이터의 판: *`[0-9a-f]{12}`", text) and re.search(r"MCP 도구 정의 `harumarket` 지문: *`[0-9a-f]{12}`", text)


def test_the_document_tells_how_to_add_a_write_tool():
    [section] = re.findall(r"^#+ 쓰기 도구를 더할 때.*?$(.*?)(?=^#+ |\Z)", handoff(), flags=re.M | re.S)
    for word in ("승인", "판정표", "등급", "멱등"):
        assert word in section, word


def test_my_way_is_one_page():
    text = (ROOT / "docs" / "my-way.md").read_text(encoding="utf-8")
    for title in ("맡긴다", "맡기지 않는다", "무엇으로 믿는가"):
        [body] = re.findall(rf"^## {title}\s*$(.*?)(?=^## |\Z)", text, flags=re.M | re.S)
        assert len(body.strip()) > 20, title
