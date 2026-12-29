# /// script
# requires-python = ">=3.12"
# dependencies = []
# ///
"""확인 도구. 사람이 작업 폴더에서 실행한다. AI 코딩 도구에게 맡기지 않는다.

uv run ../lab-kit/lab.py add ch01                 이 장의 약속 파일과 인수 테스트를 작업 폴더로 가져온다
uv run ../lab-kit/lab.py check ch01               커밋한 코드를 검사한다
uv run ../lab-kit/lab.py live setup               실행 폴더를 만든다(처음 한 번)
uv run ../lab-kit/lab.py live run assistant.py "질문"   커밋을 가져와 진짜 API로 실행한다
uv run ../lab-kit/lab.py live save -m "v2 기준 점수"    실행 폴더의 evals/ 기록을 커밋해 작업 폴더로 가져온다
uv run ../lab-kit/lab.py live fetch logs           Git에 올리지 않는 파일을 작업 폴더로 복사한다
uv run ../lab-kit/lab.py selftest                 이 컴퓨터에서 확인 도구가 정말 잡아내는지 시험한다
"""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path

sys.dont_write_bytecode = True  # 교재 폴더에 __pycache__를 만들지 않는다
KIT = Path(__file__).resolve().parent
ACCEPTANCE, GUARD, CONTRACTS = KIT / "acceptance", KIT / "guard", KIT / "contracts.md"
PYTEST_SECONDS = 1800  # 끝나지 않는 테스트를 끊는다. 인수 테스트는 장마다 쌓여 에이전트 8장에서 10분을 넘는다
# 키처럼 보이는 글자. 진짜 키는 접두어 뒤가 길다. 테스트에 쓰는 짧은 가짜 키는 걸리지 않는다
KEY_PATTERN = re.compile(rb"sk-(?:ant|proj|svcacct|or)-[A-Za-z0-9_\-]{20,}|sk-[A-Za-z0-9]{40,}")
KEY_NAMES = re.compile(r"(_API_KEY|_AUTH_TOKEN|_SECRET|_SECRET_KEY|_ACCESS_KEY_ID|_ACCESS_TOKEN)$|^ANTHROPIC_|^OPENAI_")
# 테스트에 넘기는 환경 변수. 여기에 없는 것은 넘기지 않으므로 키도 넘어가지 않는다
PASSED_ENV = {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT", "SYSTEMDRIVE"}


class Stop(Exception):
    """더 할 수 없다. 까닭을 보이고 끝낸다."""


# ── 함께 쓰는 것 ─────────────────────────────────────────────────
def git(folder: Path, *args: str, check: bool = True) -> str:
    # 저장소의 설정이 다른 프로그램을 띄우지 못하게 한다(훅, 파일 감시)
    done = subprocess.run(["git", "-c", "core.hooksPath=" + os.devnull, "-c", "core.fsmonitor=false",
                           "-c", "core.quotePath=false", "-C", str(folder), *args],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode != 0:
        raise Stop(f"git {args[0]}이 실패했다({folder.name}):\n{(done.stderr or done.stdout).strip()}")
    return done.stdout.strip("\n")


def work_folder() -> Path:
    try:
        top = Path(git(Path.cwd(), "rev-parse", "--show-toplevel")).resolve()
    except Stop:
        raise Stop("Git 저장소 안이 아니다. 작업 폴더(llm-api-lab)에서 실행한다") from None
    if git(top, "config", "--get", "labkit.role", check=False) == "live":
        raise Stop(f"여기는 실행 폴더다. 작업 폴더에서 실행한다: cd ../{top.name.removesuffix('-live')}")
    if git(top, "rev-parse", "--verify", "HEAD", check=False) == "":
        raise Stop("아직 커밋이 없다. 먼저 커밋한다")
    return top


def live_folder(work: Path) -> Path:
    return work.with_name(work.name + "-live")


def uncommitted(folder: Path) -> list[str]:
    return git(folder, "status", "--porcelain", "--untracked-files=all").splitlines()


def text_of(path: Path) -> bytes:
    """줄바꿈의 차이(Windows의 CRLF)를 없앤 내용. 그림 같은 이진 파일은 그대로."""
    data = path.read_bytes()
    return data if b"\0" in data else data.replace(b"\r\n", b"\n")


def sha(path: Path) -> str:
    return hashlib.sha256(text_of(path)).hexdigest()


def key_problems(root: Path, names: list[str], known: list[bytes] = ()) -> list[str]:
    """키처럼 보이는 글자가 든 파일. 키 자체는 보이지 않는다."""
    found = []
    for name in names:
        path = root / name
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if KEY_PATTERN.search(data) or any(key in data for key in known):
                found.append(name)
    return found


def manifest() -> dict:
    return tomllib.loads((KIT / "manifest.toml").read_text(encoding="utf-8"))


def chapters_until(chapter: str) -> list[str]:
    order = manifest()["order"]
    if chapter not in order:
        raise Stop(f"모르는 장이다: {chapter}. 예: ch01, rag01, agent01")
    wanted = order[:order.index(chapter) + 1]
    if missing := [c for c in wanted if not (ACCEPTANCE / c).is_dir()]:
        raise Stop(f"확인 도구에 아직 없는 장이 있어 검사하지 못했다: {', '.join(missing)}\n"
                   "통과한 것이 아니다. 교재에서 lab-kit을 새로 받는다")
    return wanted


def originals(chapters: list[str]) -> list[str]:
    """이 장까지 있어야 하는 파일(tests/acceptance/ 아래). 은퇴한 테스트는 뺀다."""
    order = manifest()["order"]
    now = order.index(chapters[-1])
    retired = {r["file"] for r in manifest().get("retired", []) if order.index(r["until"]) <= now}
    names = [p.relative_to(ACCEPTANCE).as_posix() for p in [ACCEPTANCE / "conftest.py", *(
        f for c in chapters for f in sorted((ACCEPTANCE / c).rglob("*")))]
        if p.is_file() and "__pycache__" not in p.parts]
    return [n for n in names if n not in retired]


# ── add: 이 장의 자료 가져오기 ─────────────────────────────────────
def add(chapter: str) -> int:
    work, chapters = work_folder(), chapters_until(chapter)
    if uncommitted(work):
        raise Stop("커밋하지 않은 변경이 있다. 교재의 자료와 섞이지 않게 먼저 커밋한다")
    changed = []
    pairs = [(ACCEPTANCE / n, work / "tests" / "acceptance" / n) for n in originals(chapters)]
    for source, target in [*pairs, (CONTRACTS, work / "docs" / "contracts.md")]:
        if target.exists() and text_of(target) == text_of(source):
            continue
        changed.append(("고침" if target.exists() else "더함", target.relative_to(work).as_posix()))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    for kind, name in changed:
        print(f"{kind}  {name}")
    for r in manifest().get("retired", []):
        if r["file"] not in originals(chapters) and (work / "tests" / "acceptance" / r["file"]).exists():
            print(f"은퇴  tests/acceptance/{r['file']} — {r['why']}\n      git rm tests/acceptance/{r['file']} 로 지운다")
    print(f'\n훑어본 뒤 커밋한다: git add docs tests && git commit -m "{chapter} 약속과 인수 테스트"' if changed
          else "이미 모두 최신이다")
    return 0


# ── check: 커밋한 코드 검사 ───────────────────────────────────────
def outer_wall(python: Path, folder: Path) -> tuple[list[str], str]:
    """프로그램 바깥에서 외부 통신을 막는 명령과 그 이름. 이 컴퓨터에서 듣는지 실제로 재 보고 쓴다."""
    walls = []
    if sys.platform == "linux" and shutil.which("unshare"):
        walls.append((["unshare", "-rn", str(python), "-I", str(GUARD / "netns.py")], "리눅스 네트워크 네임스페이스"))
    if sys.platform == "darwin" and shutil.which("sandbox-exec"):
        rules = ('(version 1)(allow default)(deny network*)'
                 '(allow network-bind (local ip "localhost:*"))(allow network-inbound (local ip "localhost:*"))'
                 '(allow network-outbound (remote ip "localhost:*"))')
        walls.append((["sandbox-exec", "-p", rules], "macOS sandbox-exec"))
    for command, name in walls:
        try:
            done = subprocess.run([*command, str(python), "-I", str(GUARD / "probe.py")], cwd=folder,
                                  capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if done.stdout.split() == ["local-ok", "outside-blocked"]:
            return command, name
    return [], ""


def run_pytest(repo: Path, python: Path, wall: list[str], scratch: Path, name: str, args: list[str],
               show: bool) -> tuple[dict | None, list[str]]:
    """테스트를 돌리고 (결과 파일, 막은 외부 통신)을 돌려준다. 결과 파일이 없으면 끝까지 돌지 못한 것이다."""
    report, net, home = scratch / f"{name}.json", scratch / f"{name}.net", scratch / "home"
    home.mkdir(exist_ok=True)
    env = {k: v for k, v in os.environ.items() if k.upper() in PASSED_ENV} | {
        "HOME": str(home), "USERPROFILE": str(home), "TMPDIR": str(scratch), "TEMP": str(scratch), "TMP": str(scratch),
        "PYTHONPATH": str(GUARD), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "NO_PROXY": "*", "no_proxy": "*",
        "LABKIT_REPORT": str(report), "LABKIT_NET_LOG": str(net)}
    command = [*wall, str(python), "-m", "pytest", "-p", "labkit_report", "-p", "no:cacheprovider",
               "--tb=short", "-q", *args]
    process = subprocess.Popen(command, cwd=repo, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               text=True, encoding="utf-8", errors="replace", start_new_session=os.name == "posix")
    try:
        output, _ = process.communicate(timeout=PYTEST_SECONDS)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL) if os.name == "posix" else process.kill()
        output, _ = process.communicate()
        output += f"\n{PYTEST_SECONDS}초가 지나 멈췄다"
    result = json.loads(report.read_text(encoding="utf-8")) if report.exists() else None
    if show or result is None or result["exit"] not in (0, 5):
        print("\n".join(output.rstrip().splitlines()[-60:]))
    blocked = sorted(set(net.read_text(encoding="utf-8").splitlines())) if net.exists() else []
    return result, blocked


def test_names(path: Path) -> set[str]:
    return {node.name for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")}


def changed_since(repo: Path, tag: str, paths: list[str]) -> list[str]:
    """태그를 붙인 뒤로 고치거나 지운 파일. 새로 더한 파일은 세지 않는다."""
    if not git(repo, "rev-parse", "--verify", "-q", f"refs/tags/{tag}^{{commit}}", check=False):
        return [f"태그가 없어 얼린 자료를 견주지 못했다: {tag}"]
    lines = git(repo, "diff", "--name-status", "--no-renames", f"refs/tags/{tag}", "HEAD", "--", *paths).splitlines()
    return [f"고치면 안 되는 자료가 바뀌었다: {line.partition(chr(9))[2]}({tag} 뒤에 {'지움' if line[0] == 'D' else '고침'})"
            for line in lines if line[0] != "A"]


def judge(label: str, result: dict | None, blocked: list[str]) -> list[str]:
    problems = [f"{label}: 외부 통신을 하려 했다(보내기 전에 막음): " + " ← ".join(line.split("\t")) for line in blocked]
    if result is None:
        return [*problems, f"{label}: 끝까지 돌지 못했다"]
    names = {"failed": "실패", "skipped": "건너뜀"}
    problems += [f"{label}: {names[outcome]} {node}" for node, outcome in result["results"].items() if outcome in names]
    problems += [f"{label}: live 표시가 없는데 돌지 않음 {node}" for node in result["left_out"]]
    if result["exit"] not in (0, 1, 5):
        problems.append(f"{label}: pytest가 정상으로 끝나지 않았다(종료 코드 {result['exit']})")
    return problems


def check(chapter: str, show: bool = False) -> int:
    work, chapters = work_folder(), chapters_until(chapter)
    uv = shutil.which("uv") or os.environ.get("UV")
    if not uv:
        raise Stop("uv를 찾지 못했다")
    problems: list[str] = []
    print(f"{work.name} {git(work, 'rev-parse', '--short', 'HEAD')} · {chapters[0]}~{chapter}의 필수 테스트"
          if len(chapters) > 1 else f"{work.name} {git(work, 'rev-parse', '--short', 'HEAD')} · {chapter}의 필수 테스트")

    if dirty := uncommitted(work):
        problems += [f"커밋하지 않은 변경: {line[3:]}" for line in dirty[:10]]
        problems += [f"커밋하지 않은 변경: 그 밖에 {len(dirty) - 10}개"] if len(dirty) > 10 else []
    if (work / ".env").exists():
        problems.append("작업 폴더에 .env가 있다. 키는 실행 폴더에만 둔다")

    with tempfile.TemporaryDirectory(prefix="lab-check-", ignore_cleanup_errors=True) as tmp:
        scratch = Path(tmp).resolve()
        repo = scratch / work.name
        git(work, "clone", "-q", "--no-hardlinks", str(work), str(repo))
        tracked = git(repo, "ls-files").splitlines()
        problems += [f"키 파일이 커밋되어 있다: {n}" for n in tracked if Path(n).name == ".env"]
        problems += [f"키처럼 보이는 글자가 커밋되어 있다: {n}" for n in key_problems(repo, tracked)]

        # 1. 원본과 대조하고, 원본으로 바꾼다
        wanted, folder = originals(chapters), repo / "tests" / "acceptance"
        for name in wanted:
            if not (folder / name).is_file():
                problems.append(f"인수 테스트가 없다: tests/acceptance/{name}")
            elif text_of(folder / name) != text_of(ACCEPTANCE / name):
                problems.append(f"인수 테스트가 원본과 다르다: tests/acceptance/{name}")
        for name in (n.removeprefix("tests/acceptance/") for n in tracked if n.startswith("tests/acceptance/")):
            if not (ACCEPTANCE / name).is_file():
                problems.append(f"인수 테스트 폴더에 원본에 없는 파일이 있다: tests/acceptance/{name}")
        contracts = repo / "docs" / "contracts.md"
        if not contracts.is_file() or text_of(contracts) != text_of(CONTRACTS):
            problems.append("약속 파일이 원본과 다르거나 없다: docs/contracts.md")
        order = manifest()["order"]
        for mark in manifest().get("fingerprint", []):
            if order.index(mark["since"]) <= order.index(chapter):
                path = repo / mark["file"]
                if not path.is_file():
                    problems.append(f"교재의 자료가 없다: {mark['file']}")
                elif sha(path) != mark["sha256"]:
                    problems.append(f"고치면 안 되는 자료가 바뀌었다: {mark['file']}")
        for mark in manifest().get("frozen", []):
            if order.index(mark["since"]) <= order.index(chapter):
                problems += changed_since(repo, mark["tag"], mark["paths"])
        shutil.rmtree(folder, ignore_errors=True)
        for name in wanted:
            (folder / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ACCEPTANCE / name, folder / name)

        # 2. 잠가 둔 버전을 설치한다. 인터넷은 여기에서만 쓴다
        env = {k: v for k, v in os.environ.items()
               if not KEY_NAMES.search(k.upper()) and k not in ("VIRTUAL_ENV", "PYTHONPATH", "UV_PROJECT_ENVIRONMENT")}
        done = subprocess.run([uv, "sync", "--locked", "-q"], cwd=repo, env=env, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        python = repo / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        if done.returncode != 0 or not python.exists():
            raise Stop("uv.lock대로 설치하지 못했다. 작업 폴더에서 uv lock을 다시 만들어 커밋했는지 본다:\n"
                       + done.stderr.strip()[-1500:])

        # 3. 키 없이, 외부 통신을 막은 채 돌린다
        wall, wall_name = outer_wall(python, scratch)
        print("외부 통신 차단: 파이썬 안에서" + (f" + 바깥에서({wall_name})" if wall else "만"))
        config = scratch / "pytest.ini"  # 저장소의 pytest 설정과 conftest.py가 인수 테스트를 바꾸지 못하게 한다
        config.write_text("[pytest]\nmarkers =\n    live: 실제 API를 부르는 테스트\npythonpath = .\n", encoding="utf-8")
        result, blocked = run_pytest(
            repo, python, wall, scratch, "acceptance",
            ["-c", str(config), "--rootdir", str(repo), "--confcutdir", str(folder), "--override-ini",
             f"pythonpath={repo}", "tests/acceptance"], show)
        problems += judge("인수 테스트", result, blocked)
        results = result["results"] if result else {}
        ran = {(node.split("::")[0], node.split("::")[-1].split("[")[0]) for node in results if "::" in node}
        required = {(f"tests/acceptance/{n}", t) for n in wanted if n.endswith(".py") for t in test_names(ACCEPTANCE / n)}
        if result and (missing := sorted(required - ran)):
            problems += [f"인수 테스트: 돌지 않은 필수 테스트 {f}::{t}" for f, t in missing]

        result, blocked = run_pytest(repo, python, wall, scratch, "own",
                                     ["--ignore=tests/acceptance", "-m", "not live"], show)
        problems += judge("저장소의 테스트", result, blocked)
        own = result["results"] if result else {}

    passed = sum(1 for outcome in results.values() if outcome == "passed")
    print(f"인수 테스트 {passed}개 통과(필수 테스트 함수 {len(required)}개) · "
          f"저장소의 테스트 {sum(1 for o in own.values() if o == 'passed')}개 통과")
    if not own:
        print("알림: 인수 테스트 말고는 테스트가 없다. AI에게 테스트를 먼저 만들게 했는지 돌아본다")
    if not wall:
        print("알림: 이 컴퓨터에서는 바깥에서 막지 못했다. 테스트가 띄운 파이썬 아닌 프로그램(curl 등)의 통신은 막지 못한다")
    if problems:
        print(f"\n실패 — {len(problems)}가지")
        print("\n".join(f"  - {p}" for p in problems[:30]) + ("\n  - …" if len(problems) > 30 else ""))
        return 1
    print("\n통과")
    return 0


# ── live: 실행 폴더 ──────────────────────────────────────────────
def env_keys(live: Path) -> list[bytes]:
    """실행 폴더의 .env에 적힌 값. 기록에 섞여 나오지 않았는지 찾는 데만 쓴다. 화면에 보이지 않는다."""
    path = live / ".env"
    values = [line.partition("=")[2].strip().strip("'\"") for line in path.read_text(encoding="utf-8").splitlines()
              if "=" in line and re.search(r"KEY|TOKEN|SECRET", line.partition("=")[0].upper())] if path.exists() else []
    return [v.encode() for v in values if len(v) >= 16]


def ready_live(work: Path) -> Path:
    live = live_folder(work)
    if not (live / ".git").exists():
        raise Stop("실행 폴더가 없다. 먼저 만든다: uv run ../lab-kit/lab.py live setup")
    if Path(git(live, "remote", "get-url", "origin")).resolve() != work:
        raise Stop(f"{live.name}은 이 작업 폴더에서 만든 것이 아니다")
    return live


def live_setup() -> int:
    work = work_folder()
    live = live_folder(work)
    if live.exists():
        raise Stop(f"이미 있다: {live}")
    git(work, "clone", "-q", str(work), str(live))
    git(live, "config", "labkit.role", "live")
    git(live, "remote", "set-url", "--push", "origin", "실행-폴더에서는-push하지-않는다")
    if subprocess.run(["git", "-C", str(live), "check-ignore", "-q", ".env"]).returncode != 0:
        raise Stop(f"{live.name}을 만들었지만 .gitignore에 .env가 없다. 작업 폴더의 .gitignore에 .env를 더해 커밋한 뒤 "
                   f"{live.name}을 지우고 다시 만든다. 그때까지 키를 넣지 않는다")
    example = live / ".env.example"
    env = live / ".env"
    env.write_text(example.read_text(encoding="utf-8") if example.exists() else "ANTHROPIC_API_KEY=\n", encoding="utf-8")
    env.chmod(stat.S_IRUSR | stat.S_IWUSR)
    print(f"실행 폴더를 만들었다: {live}\n편집기로 {env}를 열어 키를 넣는다. 이 폴더는 AI 코딩 도구에서 열지 않는다")
    return 0


def pull_into_live(work: Path, live: Path) -> None:
    if changed := git(live, "status", "--porcelain", "--untracked-files=no", "--", ".", ":!evals"):
        raise Stop(f"실행 폴더의 코드가 바뀌어 있다. 코드는 작업 폴더에서만 고친다:\n{changed}")
    git(live, "fetch", "-q", "origin")
    branch = git(work, "rev-parse", "--abbrev-ref", "HEAD")
    if git(live, "rev-list", f"origin/{branch}..HEAD"):
        raise Stop("실행 폴더에 아직 가져오지 않은 기록이 있다. 먼저: uv run ../lab-kit/lab.py live save")
    if git(live, "rev-parse", "--abbrev-ref", "HEAD") != branch:
        git(live, "switch", "-q", branch)
    git(live, "merge", "-q", "--ff-only", f"origin/{branch}")


def live_run(command: list[str]) -> int:
    work = work_folder()
    live = ready_live(work)
    if not command:
        raise Stop('실행할 것을 적는다. 예: live run assistant.py "질문"')
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise Stop("돈이 드는 명령이다. 사람이 터미널에서 직접 실행한다")
    if uncommitted(work):
        raise Stop("작업 폴더에 커밋하지 않은 변경이 있다. 진짜 호출은 커밋한 코드로만 한다")
    if not env_keys(live):
        raise Stop(f"{live / '.env'}에 키를 넣는다")
    pull_into_live(work, live)
    print(f"{live.name} {git(live, 'log', '-1', '--format=%h %s')}\n진짜 API로 실행한다: uv run {' '.join(command)}")
    if input("계속할까? (y/N) ").strip().lower() != "y":
        print("실행하지 않았다")
        return 1
    # 터미널에 등록된 키가 있으면 .env보다 먼저 쓰인다. 넘기지 않고 .env의 키만 쓰게 한다
    env = {k: v for k, v in os.environ.items() if not KEY_NAMES.search(k.upper()) and k != "VIRTUAL_ENV"}
    # Ctrl+C는 실행한 프로그램이 스스로 처리한다(챗봇은 답만 멈춘다). 여기서도 멈추면 프로그램까지 끝난다.
    # SIG_IGN은 자식에게 물려져 자식도 Ctrl+C를 못 받으므로, 아무 일도 하지 않는 함수를 건다
    before = signal.signal(signal.SIGINT, lambda *_: None)
    try:
        code = subprocess.run([shutil.which("uv") or os.environ.get("UV", "uv"), "run", *command], cwd=live, env=env).returncode
    finally:
        signal.signal(signal.SIGINT, before)
    if new := git(live, "status", "--porcelain", "--untracked-files=all", "--", "evals"):
        print(f"\n새 기록 {len(new.splitlines())}개. 작업 폴더로 가져온다: uv run ../lab-kit/lab.py live save -m \"무엇을 쟀나\"")
    return code


def live_save(message: str) -> int:
    work = work_folder()
    live = ready_live(work)
    if other := git(live, "status", "--porcelain", "--untracked-files=no", "--", ".", ":!evals"):
        raise Stop(f"실행 폴더의 코드가 바뀌어 있다. 코드는 작업 폴더에서만 고친다:\n{other}")
    if git(live, "status", "--porcelain", "--untracked-files=all", "--", "evals"):
        git(live, "add", "-A", "--", "evals")
        names = git(live, "diff", "--cached", "--name-only").splitlines()
        if bad := key_problems(live, names, env_keys(live)):
            git(live, "reset", "-q")
            raise Stop(f"기록에 키가 들어 있다. 커밋하지 않았다: {', '.join(bad)}")
        print("\n".join(f"기록  {n}" for n in names))
        git(live, "commit", "-q", "-m", message)
    branch = git(work, "rev-parse", "--abbrev-ref", "HEAD")
    git(live, "fetch", "-q", "origin")
    if not git(live, "rev-list", f"origin/{branch}..HEAD"):
        print("가져올 새 기록이 없다")
        return 0
    try:
        git(live, "rebase", "-q", f"origin/{branch}")  # 그사이 작업 폴더에 커밋이 늘었으면 기록을 그 뒤에 놓는다
    except Stop:
        git(live, "rebase", "--abort", check=False)
        raise Stop("작업 폴더와 실행 폴더에서 같은 기록 파일을 고쳤다. evals/의 변경을 견주어 직접 합친다") from None
    git(work, "pull", "-q", "--ff-only", str(live), branch)
    print(f"작업 폴더로 가져왔다: {git(work, 'log', '-1', '--format=%h %s')}")
    return 0


def live_fetch(name: str) -> int:
    work = work_folder()
    live = ready_live(work)
    source = (live / name).resolve()
    if not source.is_relative_to(live) or source == live or not source.exists():
        raise Stop(f"실행 폴더에 없다: {name}")
    relative = source.relative_to(live)
    if relative.parts[0] in (".git", ".venv") or any(p.startswith(".env") for p in relative.parts):
        raise Stop(f"가져올 수 없는 파일이다: {name}")
    files = [source] if source.is_file() else [f for f in sorted(source.rglob("*")) if f.is_file()]
    files = [f for f in files if not f.is_symlink() and not f.name.startswith(".env")]
    names = [f.relative_to(live).as_posix() for f in files]
    if kept := [n for n in names if subprocess.run(["git", "-C", str(work), "check-ignore", "-q", n]).returncode != 0]:
        raise Stop(f"Git에 올리는 파일이다. live save로 가져온다: {kept[0]}")
    if bad := key_problems(live, names, env_keys(live)):
        raise Stop(f"키가 들어 있어 가져오지 않았다: {', '.join(bad)}")
    for file, n in zip(files, names):
        (work / n).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, work / n)
    print(f"{relative.as_posix()}: 파일 {len(files)}개를 작업 폴더로 복사했다(같은 이름은 덮어썼다)")
    return 0


# ── 들어가는 곳 ──────────────────────────────────────────────────
def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("add").add_argument("chapter")
    p = commands.add_parser("check")
    p.add_argument("chapter")
    p.add_argument("-v", "--verbose", action="store_true", help="통과해도 pytest의 출력을 보인다")
    live = commands.add_parser("live").add_subparsers(dest="action", required=True)
    live.add_parser("setup")
    live.add_parser("run").add_argument("args", nargs=argparse.REMAINDER)
    live.add_parser("save").add_argument("-m", "--message", default="평가 실행 기록")
    live.add_parser("fetch").add_argument("path")
    commands.add_parser("selftest")
    commands.add_parser("sha").add_argument("files", nargs="+", type=Path)
    args = parser.parse_args()
    match args.command:
        case "add":
            return add(args.chapter)
        case "check":
            return check(args.chapter, args.verbose)
        case "live":
            match args.action:
                case "setup":
                    return live_setup()
                case "run":
                    return live_run(args.args)
                case "save":
                    return live_save(args.message)
                case _:
                    return live_fetch(args.path)
        case "sha":
            for file in args.files:
                print(f'sha256 = "{sha(file)}"  # {file}')
            return 0
        case _:
            sys.path.insert(0, str(KIT))
            import selftest
            return selftest.main()


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    try:
        sys.exit(main())
    except Stop as e:
        sys.exit(f"멈춤 — {e}")
    except KeyboardInterrupt:
        sys.exit("멈춤")
