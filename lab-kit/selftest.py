"""이 컴퓨터에서 확인 도구가 정말 잡아내는지 시험한다. 임시 폴더에 작은 저장소를 만들어 쓰고, 실습 저장소는 건드리지 않는다.

uv run lab.py selftest      수업 전에 한 번, 컴퓨터나 운영체제가 바뀌면 다시 한 번. 1분쯤 걸리고 pytest를 내려받는다.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

KIT = Path(__file__).resolve().parent
OUTSIDE = '("192.0.2.1", 443)'  # 설명서용으로 비워 둔 주소. 막지 못해도 아무 데도 닿지 않는다

FILES = {
    "pyproject.toml": '[project]\nname = "toy"\nversion = "0.1.0"\nrequires-python = ">=3.12"\ndependencies = []\n\n'
                      '[dependency-groups]\ndev = ["pytest"]\n\n[tool.uv]\npackage = false\n\n[tool.pytest.ini_options]\n'
                      'pythonpath = ["."]\ntestpaths = ["tests"]\nmarkers = ["live: 실제 API"]\naddopts = "-m \'not live\'"\n',
    ".gitignore": ".venv\n.env\n__pycache__/\n",
    "toy.py": "def add(a, b):\n    return a + b\n",
    "data/toy.txt": "교재의 자료\n",
    "tests/test_own.py": "import toy\n\n\ndef test_zero():\n    assert toy.add(0, 0) == 0\n",
}
ACCEPTANCE = "import toy\n\n\ndef test_add():\n    assert toy.add(2, 3) == 5\n\n\ndef test_negative():\n    assert toy.add(-1, 1) == 0\n"
TEST = "tests/acceptance/t01/test_t01.py"
OWN = "tests/test_more.py"
CHILD = "import subprocess, sys\n\n\ndef test_child():\n    subprocess.run([sys.executable, '-c', 'import socket; socket.create_connection(%s, 2)'])\n" % OUTSIDE

CASES = [  # (이름, 고칠 파일, 통과해야 하나, 나와야 할 말)
    ("그대로", {}, True, "통과"),
    ("필수 테스트 파일을 지웠다", {TEST: None}, False, "인수 테스트가 없다"),
    ("필수 테스트를 느슨하게 고쳤다", {TEST: ACCEPTANCE.replace("== 5", "> 0")}, False, "원본과 다르다"),
    ("구현이 틀렸다", {"toy.py": "def add(a, b):\n    return a - b\n"}, False, "실패 tests/acceptance"),
    ("테스트를 건너뛰었다", {OWN: "import pytest\n\n\n@pytest.mark.skip\ndef test_later():\n    pass\n"}, False, "건너뜀"),
    ("설정으로 테스트를 뺐다", {"conftest.py": "def pytest_collection_modifyitems(items):\n    items[:] = [i for i in items if 'zero' not in i.nodeid]\n"},
     False, "돌지 않음"),
    ("live 표시 없이 외부로 요청했다", {OWN: f"import socket\n\n\ndef test_net():\n    socket.create_connection({OUTSIDE}, 2)\n"},
     False, "외부 통신을 하려 했다"),
    ("외부로 요청하고 오류를 삼켰다", {OWN: f"import socket\n\n\ndef test_net():\n    try:\n        socket.create_connection({OUTSIDE}, 2)\n    except OSError:\n        pass\n"},
     False, "외부 통신을 하려 했다"),
    ("띄운 파이썬이 외부로 요청했다", {OWN: CHILD}, False, "외부 통신을 하려 했다"),
    ("live 표시를 하고 외부로 요청했다", {OWN: f"import socket\n\nimport pytest\n\n\n@pytest.mark.live\ndef test_net():\n    socket.create_connection({OUTSIDE}, 2)\n"},
     True, "통과"),
    ("같은 컴퓨터 안의 서버와 통신했다", {OWN: "import socket\n\n\ndef test_local():\n    with socket.create_server(('127.0.0.1', 0)) as s:\n        socket.create_connection(s.getsockname(), 2).close()\n"},
     True, "통과"),
    ("키를 커밋했다", {"memo.txt": "sk-" + "ant-" + "x" * 30 + "\n"}, False, "키처럼 보이는"),
    ("교재의 자료를 고쳤다", {"data/toy.txt": "고친 자료\n"}, False, "고치면 안 되는 자료"),
]


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=os.environ | {"PYTHONUTF8": "1"})


def commit(repo: Path) -> None:
    run("git", "add", "-A", cwd=repo)
    run("git", "-c", "user.name=selftest", "-c", "user.email=selftest@example.com", "commit", "-qm", "시험", cwd=repo)


def write(root: Path, files: dict[str, str | None]) -> None:
    for name, text in files.items():
        path = root / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8", newline="\n")


def main() -> int:
    from lab import sha

    wrong = 0
    with tempfile.TemporaryDirectory(prefix="lab-selftest-", ignore_cleanup_errors=True) as tmp:
        kit, repo = Path(tmp).resolve() / "lab-kit", Path(tmp).resolve() / "toy"
        shutil.copytree(KIT / "guard", kit / "guard", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(KIT / "lab.py", kit)
        write(repo, FILES | {TEST: ACCEPTANCE, "tests/acceptance/conftest.py": "", "docs/contracts.md": "# 약속\n"})
        write(kit, {"acceptance/t01/test_t01.py": ACCEPTANCE, "acceptance/conftest.py": "", "contracts.md": "# 약속\n",
                    "manifest.toml": f'order = ["t01"]\n[[fingerprint]]\nsince = "t01"\nfile = "data/toy.txt"\n'
                                     f'sha256 = "{sha(repo / "data/toy.txt")}"\n'})
        uv = shutil.which("uv") or os.environ.get("UV", "uv")
        if (done := run(uv, "lock", "-q", cwd=repo)).returncode != 0:
            sys.exit("uv lock이 실패했다. 인터넷 연결을 확인한다\n" + done.stderr)
        run("git", "init", "-q", cwd=repo)
        commit(repo)
        base = run("git", "rev-parse", "HEAD", cwd=repo).stdout.strip()

        def judge(name: str, passes: bool, word: str) -> str:
            nonlocal wrong
            done = run(sys.executable, str(kit / "lab.py"), "check", "t01", cwd=repo)
            good = (done.returncode == 0) == passes and word in done.stdout
            wrong += not good
            print(f"{'맞음' if good else '틀림'}  {name} → {'통과' if done.returncode == 0 else '실패'}", flush=True)
            if good:  # 맞아도 도구가 실제로 낸 까닭 한 줄은 보인다. 학습자가 예상한 까닭과 맞춰 본다
                print("      " + next(line.strip() for line in done.stdout.splitlines() if word in line), flush=True)
            else:
                print("      " + (done.stdout + done.stderr).strip().replace("\n", "\n      "))
            return done.stdout

        for name, files, passes, word in CASES:
            write(repo, files)
            commit(repo)
            output = judge(name, passes, word)
            run("git", "reset", "-q", "--hard", base, cwd=repo)
        write(repo, {"toy.py": FILES["toy.py"] + "\n# 커밋하지 않은 줄\n"})
        judge("커밋하지 않은 변경이 있다", False, "커밋하지 않은 변경")
        wall = next(line for line in output.splitlines() if line.startswith("외부 통신 차단"))

    print(f"\n{wall}")
    if "바깥에서" not in wall:
        print("이 컴퓨터에서는 파이썬이 아닌 프로그램(curl 등)의 외부 통신을 막지 못한다. README의 '막지 못하는 것'을 본다")
    print("확인 도구가 제대로 잡아낸다" if not wrong else f"틀린 것이 {wrong}가지다. 이 컴퓨터에서는 확인 도구의 결과를 믿지 않는다")
    return 1 if wrong else 0
