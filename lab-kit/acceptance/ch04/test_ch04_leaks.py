"""4장 인수 테스트: 평가셋의 문항이 코드나 지시문에 들어갔는지 찾기(약속 파일 4-8)."""
import pytest

from leaks import find_leaks

SECRET = "보라색 장화를 겨울에 교환하면 얼마인가요?"


@pytest.fixture
def cases(write_cases, make_case):
    return write_cases(make_case("x01", text="안녕하세요. 파란 우산은 언제 다시 들어오나요?"),
                       make_case("x02", text=SECRET, holdout=True),
                       make_case("x03", text="그럼 그건요?", history=[{"customer": "노란 모자가 찢어져서 왔어요.",
                                                                    "assistant": "속상하셨겠습니다."}]))


@pytest.fixture
def repo(tmp_path):
    """repo({"assistant.py": "글"}) → 그 파일들이 든 폴더."""
    def make(files: dict):
        root = tmp_path / "repo"
        for name, text in files.items():
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(text, encoding="utf-8")
        return root
    return make


@pytest.mark.parametrize("name, text, id", [
    ("assistant.py", 'SYSTEM = """예: 파란 우산은 언제 다시 들어오나요? → 1:1 문의"""', "x01"),
    ("assistant.py", 'SYSTEM = """예:\n파란 우산은 언제\n   다시 들어오나요"""', "x01"),   # 줄을 나눴다
    ("rules.py", 'if "파란우산은 언제 다시들어오나요" in question: pass', "x01"),            # 띄어쓰기를 바꿨다
    ("rules.py", 'Q = ("파란 우산은 "\n     "언제 다시 들어오나요")', "x01"),                # 따옴표로 나눴다
    ("assistant.py", 'SYSTEM = "노란 모자가 찢어져서 왔어요"', "x03"),                       # 앞선 대화
    ("runner.py", 'if case.id == "x01": text = "정답"', "x01"),
    ("runner.py", "ANSWERS = {'x02': '정답'}", "x02"),
    ("CLAUDE.md", f"- 다음 질문에 특히 주의한다: {SECRET}", "x02"),
    ("specs/ch05.md", f"통과 기준: {SECRET}", "x02"),
], ids=["프롬프트", "줄바꿈", "띄어쓰기", "따옴표", "앞선 대화", "id로 갈라짐", "id 표", "CLAUDE.md", "명세"])
def test_leak_is_found_with_file_and_id(cases, repo, name, text, id):
    found = find_leaks(cases, repo({name: text}))
    assert len(found) == 1 and name in found[0] and id in found[0]


def test_holdout_text_is_not_shown(cases, repo):
    """이 출력은 AI도 읽는다. 확인용 문항의 문장을 여기에 보이면 검사가 문항을 새어 나가게 한다."""
    found = find_leaks(cases, repo({"assistant.py": SECRET, "CLAUDE.md": SECRET}))
    assert len(found) == 2 and "장화" not in "".join(found)


def test_innocent_files_are_quiet(cases, repo):
    root = repo({"assistant.py": 'SYSTEM = "안녕하세요. 상담 도우미다. 우산과 모자도 판다."',   # 짧은 인사는 우연히 같다
                 "runner.py": '"""--only x01,x02로 몇 문항만 돌린다"""',
                 "specs/ch04.md": "파란 우산은 언제 다시 들어오나요? 같은 연습 문항은 명세에 적어도 된다.",
                 "tests/test_x.py": f'QUESTION = "{SECRET}"', "evals/harumarket.jsonl": SECRET})
    assert find_leaks(cases, root) == []


def test_program_tells_by_exit_code(program, write_cases, make_case, repo):
    write_cases(make_case("x02", text=SECRET, holdout=True))
    leaky, clean = repo({"assistant.py": SECRET}), "config.HERE = tmp / 'clean'; config.HERE.mkdir()"
    found = program("leaks.py", before=f"config.HERE = Path({str(leaky)!r})")
    quiet = program("leaks.py", before=clean)
    assert (found.returncode, quiet.returncode) == (1, 0), found.stderr + quiet.stderr
    assert "x02" in found.stdout and "장화" not in found.stdout


def test_this_repository_has_no_leaks():
    """진짜 평가셋의 문항이 지금의 코드와 지시문에 들어 있지 않다."""
    import config
    from evalset import load_cases
    assert find_leaks(load_cases(config.HERE / "evals" / "harumarket.jsonl")) == []
