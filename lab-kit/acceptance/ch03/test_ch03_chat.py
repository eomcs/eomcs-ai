"""3장 인수 테스트: 터미널 챗봇(약속 파일 3-7). 프로그램을 띄워 표준 입력으로 말을 건다."""
import json
import re

import pytest

import assistant
import config

START = """
import os, runpy, sys
from pathlib import Path
import config
tmp = Path(os.environ["LAB_ACCEPTANCE_TMP"])
config.LOG_PATH, config.CHAT_DIR = tmp / "chat-logs" / "calls.jsonl", tmp / "chats"
config.MAX_TURNS = config.CHAT_MAX_CALLS = 1000  # 학습자가 정한 값에 걸리지 않게. 한도를 보는 테스트만 before에서 낮춘다
{before}
sys.argv = ["chat.py", *{args}]
runpy.run_path("chat.py", run_name="__main__")
"""

# "여기서 멈춤"이 화면에 찍히는 순간 Ctrl+C를 누른 것과 같은 일을 한다
PRESS_CTRL_C = """
import _thread, signal
signal.signal(signal.SIGINT, signal.default_int_handler)
class Screen:
    def __init__(self, real): self.real, self.pressed = real, False
    def write(self, text):
        count = self.real.write(text)
        if "여기서 멈춤" in text and not self.pressed:
            self.pressed = True
            _thread.interrupt_main()
        return count
    def __getattr__(self, name): return getattr(self.real, name)
sys.stdout = Screen(sys.stdout)
"""


@pytest.fixture
def chat(run_python):
    """chat("질문", "/save", …) → 화면에 나온 글. 마지막 줄 뒤에는 입력이 끝난다(EOF)."""
    def run(*lines: str, before: str = "", args: list[str] = ()) -> str:
        done = run_python(START.format(before=before, args=list(args)), stdin="\n".join(lines) + "\n")
        assert done.returncode == 0 and "Traceback" not in done.stderr, done.stdout + done.stderr
        return done.stdout
    return run


def spoken(request: dict) -> list[dict]:
    """고객과 도우미가 주고받은 메시지. 뒤의 장에서 앱이 붙이는 알림(system)은 뺀다."""
    return [m for m in request["messages"] if m["role"] != "system"]


def contents(request: dict) -> list:
    """요청에 실린 고객과 도우미의 글."""
    return [m["content"] if isinstance(m["content"], str)
            else "".join(b.get("text", "") for b in m["content"]) for m in spoken(request)]


def unknowns(screen: str) -> list[int]:
    """화면이 차례로 알린 "미확인 N번"의 N."""
    return [int(n) for n in re.findall(r"미확인\s*(\d+)\s*번", screen)]


def unknown_calls(screen: str) -> int:
    """마지막으로 알린 N. 알리지 않았으면 0."""
    return [0, *unknowns(screen)][-1]


def test_remembers_the_conversation(api, chat):
    api.stream("속상하셨", "겠습니다.")
    api.stream("교환은 ", "문의해 주세요.")
    screen = chat("머그컵이 깨져서 왔어요.", "", "그건 교환도 되나요?", "/quit", "이 줄은 읽지 않는다")
    assert "속상하셨겠습니다." in screen and "교환은 문의해 주세요." in screen
    assert [contents(r) for r in api.requests] == [
        ["머그컵이 깨져서 왔어요."], ["머그컵이 깨져서 왔어요.", "속상하셨겠습니다.", "그건 교환도 되나요?"]]
    assert "미확인" not in screen  # 비용을 모두 안다


def test_new_starts_over(api, chat):
    """앞의 대화는 보내지 않는다. 미확인은 대화가 아니라 이번 실행의 누계이므로 이어진다."""
    api.stream("끊긴 답", cut=True)
    api.stream("앞 대화의 답입니다.")
    api.stream("새 대화의 첫 답입니다.")
    api.stream("새 대화의 둘째 답입니다.")
    screen = chat("끊길 질문", "첫 질문", "/new", "새 질문", "한 번 더")
    assert contents(api.requests[2]) == ["새 질문"]
    assert "새 대화의 첫 답입니다." in screen and "새 대화의 둘째 답입니다." in screen, screen
    first = screen.split("새 대화의 첫 답입니다.")[1].split("새 대화의 둘째 답입니다.")[0]
    assert unknown_calls(first) == 1, screen


def test_save_quit_and_load(api, chat, tmp_path):
    """프로그램을 껐다 켜도 이어 간다. 사고 블록도 서명까지 그대로 돌아간다. 불러와도 이번 실행의 미확인은 이어진다."""
    api.stream("기억해 ", "두겠습니다.", thinking=0)
    chat("제 이름은 김하늘이에요.", "/save", "/quit")
    [path] = (tmp_path / "chats").glob("*.json")
    api.stream("끊긴 답", cut=True)
    api.stream("김하늘 님입니다.")
    screen = chat("/list", "끊길 질문", f"/load {path.stem}", "제 이름이 뭐죠?")
    assert path.stem in screen
    sent = spoken(api.requests[2])
    assert contents(api.requests[2]) == ["제 이름은 김하늘이에요.", "기억해 두겠습니다.", "제 이름이 뭐죠?"]
    assert sent[1]["content"][0].get("signature") == "sig_fake", "글만 저장했다. 블록을 통째로 저장한다"
    assert "김하늘 님입니다." in screen and unknown_calls(screen.split("김하늘 님입니다.")[1]) == 1, screen


def test_load_of_a_missing_name_keeps_the_conversation(api, chat):
    chat("첫 질문", "/load 없는-대화", "둘째 질문")
    assert len(spoken(api.requests[1])) == 3


def test_ctrl_c_stops_only_the_answer(api, chat, tmp_path):
    """멈춘 답은 보여 준 데까지만 남고, 챗봇은 다음 질문을 받는다."""
    api.stream("반품은 ", "여기서 멈춤", *[" 나머지"] * 200, thinking=0, gap=0.02)
    api.stream("둘째 답입니다.")
    screen = chat("반품은요?", "그거 말고요.", before=PRESS_CTRL_C)
    assert len(api.requests) == 2, screen
    said = contents(api.requests[1])
    assert said[0] == "반품은요?" and said[2] == "그거 말고요."
    assert said[1].startswith("반품은 여기서 멈춤") and len(said[1]) < 60
    assert unknown_calls(screen) == 1  # 멈춘 답의 비용은 0원이 아니라 모름이다
    assert "둘째 답입니다." in screen, screen
    assert unknown_calls(screen.split("둘째 답입니다.")[0]) == 1, screen  # 다음 답을 기다리지 않고 멈춘 직후에 알린다
    first = json.loads((tmp_path / "chat-logs" / "calls.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert (first["ok"], first["cost_usd"]) == (False, None)


def test_broken_answer_shows_notice_and_unknown_cost(api, chat):
    api.stream("반품은 받으신", error="overloaded_error")
    screen = chat("반품은요?", "다시 물어요.")
    assert "반품은 받으신" in screen and assistant.NOTICES["temporary"] in screen
    assert unknown_calls(screen) == 1
    assert contents(api.requests[1]) == ["다시 물어요."]  # 끊긴 턴은 남기지 않았다


@pytest.mark.parametrize("failed_calls", [1, 2], ids=["대신 쓴 모델이 답함", "두 모델 모두 실패"])
def test_unknown_cost_is_counted_per_call(api, chat, failed_calls):
    """한 턴에 두 모델을 불렀다. 답을 받은 턴에도 비용을 모르는 호출이 숨어 있다."""
    api.fail(529, "overloaded_error", times=(config.MAX_RETRIES + 1) * failed_calls)
    screen = chat("반품은요?")
    assert (assistant.NOTICES["temporary"] in screen) is (failed_calls == 2), screen
    assert unknown_calls(screen) == failed_calls, screen


def test_unknown_calls_add_up_over_the_run(api, chat):
    """끊긴 턴(1), 두 모델 모두 실패한 턴(+2), 정상인 턴 둘(+0). 누계는 정상인 턴에서도 보인다: 1 → 3 → 3 → 3."""
    api.stream("반품은", cut=True)
    api.fail(529, "overloaded_error", times=(config.MAX_RETRIES + 1) * 2)
    api.stream("셋째 답입니다.")
    api.stream("넷째 답입니다.")
    screen = chat("하나", "둘", "셋", "넷")
    assert "셋째 답입니다." in screen and "넷째 답입니다." in screen, screen
    failed, rest = screen.split("셋째 답입니다.")
    third, _ = rest.split("넷째 답입니다.")  # 끝인사에 붙인 합계를 셋째 턴의 것으로 잘못 읽지 않게 여기서 자른다
    assert list(dict.fromkeys(unknowns(failed))) == [1, 3], screen
    assert set(unknowns(third)) == {3}, screen


def test_long_conversation_is_not_sent(api, chat):
    chat("하나", "둘", "셋", "/new", "넷", before="config.MAX_TURNS = 2")
    assert [contents(r)[-1] for r in api.requests] == ["하나", "둘", "넷"]


def test_call_limit_does_not_end_the_program(api, chat, tmp_path):
    """한도에 닿아도 대화를 저장할 수 있어야 한다."""
    limited = ("import assistant, llm\n"
               "def stream_reply(*args, **options):\n"
               "    raise llm.CallLimitError('한도')\n"
               "    yield\n"
               "assistant.stream_reply = stream_reply")
    chat("질문", "/save", "/quit", before=limited)
    assert api.requests == [] and len(list((tmp_path / "chats").glob("*.json"))) == 1


def test_call_limit_comes_from_config(api, chat):
    screen = chat("하나", "둘", "셋", before="config.CHAT_MAX_CALLS = 2")
    assert [contents(r)[-1] for r in api.requests] == ["하나", "둘"], screen


def test_importing_chat_keeps_the_limit_of_other_programs(run_python):
    done = run_python("import config\nbefore = config.MAX_CALLS_PER_RUN\nimport chat\nprint(before == config.MAX_CALLS_PER_RUN)")
    assert done.stdout.strip() == "True", done.stdout + done.stderr


def test_fake_mode_costs_nothing(api, chat, tmp_path):
    """키 없이, 네트워크로 나가지 않고, 진짜 기록에 섞지 않는다."""
    screen = chat("안녕하세요", "/quit", args=["--fake"], before="os.environ.pop('ANTHROPIC_API_KEY', None)")
    assert len(screen) > 20 and api.requests == []
    assert not (tmp_path / "chat-logs" / "calls.jsonl").exists()
