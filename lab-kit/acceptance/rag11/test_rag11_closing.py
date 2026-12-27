"""과정을 닫는다(약속 21-3, 21-4): 검토용 Skill, 봉인 문항, 이 저장소의 인계 문서."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def test_check_spec_knows_what_to_look_for_in_rag():
    """네 가지가 있고, 이 저장소의 파일 이름은 없다. 다음 과정과 다른 저장소에서도 쓴다."""
    text = (ROOT / ".claude" / "skills" / "check-spec" / "SKILL.md").read_text(encoding="utf-8")
    _, head, body = re.split(r"^---\s*$", text, maxsplit=2, flags=re.M)
    assert "disable-model-invocation: true" in head and "context: fork" in head
    [section] = re.findall(r"^## RAG에서 확인할 것\s*$(.*?)(?=^## |\Z)", body, flags=re.M | re.S)
    for words in (("임베딩", "색인"), ("권한", "캐시"), ("옛 조각", "지"), ("원문",)):
        assert all(word in section for word in words), words
    ours = [p.name for p in [*ROOT.glob("*.py"), *ROOT.glob("rag/*.py")] if p.name != "__init__.py" and p.name in body]
    assert ours == []


def test_sealed_cases_stay_out_of_the_second_edition():
    import config
    sealed = [json.loads(line) for line in (ROOT / "evals" / "sealed-rag.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [c["id"] for c in sealed] == ["t01", "t02", "t03", "t04", "t05"]
    assert not {c["text"] for c in sealed} & {json.loads(line)["text"] for line in config.EVALSET_V2_PATH.read_text(encoding="utf-8").splitlines() if line.strip()}


def test_this_repository_can_be_handed_over(run_python, api):
    done = run_python(file="handoff.py")
    assert done.returncode == 0, done.stdout + done.stderr
    assert api.requests == []
    text = (ROOT / "evals" / "HANDOFF.md").read_text(encoding="utf-8")
    assert re.search(r"^\| *`\d{8}-\d{6}-[^`]*rag-v9[^`]*(?<!-search)` *\|", text, re.M), "rag-v9의 답 기록이 표에 없다"
    assert re.search(r"^\| *`\d{8}-\d{6}-[^`]+-search` *\|", text, re.M), "검색 기록이 표에 없다"
    assert re.search(r"색인 `rag-v6` · 판 `[0-9a-f]{12}`", text), "색인의 판이 없다"
    assert "evalset-v2" in text and "agent-" in text and "sealed-rag.jsonl" in text
