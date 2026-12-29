"""약속 29-6: 한 사람의 흔적을 모두 지운다. 남의 것과 접수 내역은 그대로다."""
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from agent08_help import KNIT_BACK, OTHER, PADDING, Talk, session

SAID = "겨울 패딩 배송지를 서울시 중구 구름로 30 하늘빌딩 5층으로 바꿔 주세요. 밤에는 아이가 자요"
LEFT = '니트 가디건 단순 변심으로 반품해 주세요. 소매가 "너무" 짧아요'
THEIRS = "앞으로 연락은 늘 전화로 주세요. 문자는 잘 못 봐요"


@pytest.fixture
def left(talk, tmp_path):
    """C-1001은 두 번, C-2002는 한 번 다녀갔다. C-1001의 확인 화면이 하나 떠 있다."""
    import config
    talk.ask(SAID, OTHER, ("change_address", {"order_id": PADDING, "address": "서울시 중구 구름로 30 하늘빌딩 5층"}), "배송지를 바꿨습니다.")
    talk.ask("앞으로 연락은 늘 문자로 주세요", OTHER, ("remember_preference", {"kind": "연락 방법", "value": "문자"}), "기억해 두겠습니다.")
    talk.conversation.save(config.CHAT_DIR)
    talk.again().ask(LEFT, KNIT_BACK, approve=None)
    talk.conversation.save(config.CHAT_DIR)
    talk.again().ask(THEIRS, OTHER, ("remember_preference", {"kind": "연락 방법", "value": "전화"}), "기억해 두겠습니다.", who="C-2002")
    talk.conversation.save(config.CHAT_DIR)
    return talk


def count(folder, word):
    return {p.name: p.read_bytes().count(word.encode()) for p in Path(folder).rglob("*") if p.is_file() and p.name != "shop.db" and word.encode() in p.read_bytes()}


def test_every_trace_of_that_person_is_gone(left, tmp_path):
    from agent import erase
    words = ["C-1001", SAID, LEFT, json.dumps(LEFT, ensure_ascii=False)[1:-1], "하늘빌딩 5층", "소매가"]
    assert all(count(tmp_path, w) for w in (SAID, "소매가", "하늘빌딩 5층"))
    done = erase.erase(session(db_path=left.path))
    assert isinstance(done, dict) and sum(done.values()) > 0
    assert {w: count(tmp_path, w) for w in words} == {w: {} for w in words}
    assert left.mine().all() == []


def test_the_others_and_the_books_stay(left, tmp_path):
    from agent import erase
    other = left.conversation.id
    erase.erase(session(db_path=left.path))
    assert len(left.mine("C-2002").all()) == 1 and (tmp_path / "chats" / f"{other}.json").exists() and {"checkpoints.db", "calls.jsonl"} <= set(count(tmp_path, "문자는 잘 못 봐요"))
    from contextlib import closing
    import sqlite3
    with closing(sqlite3.connect(left.path)) as con:
        [(address,)] = con.execute("SELECT address FROM addresses WHERE order_id = ?", (PADDING,)).fetchall()
    assert "하늘빌딩" in address                                                                  # 주문은 이 도구가 지울 것이 아니다


def test_twice_is_fine_and_a_stranger_is_fine(left):
    from agent import erase
    erase.erase(session(db_path=left.path))
    assert sum(erase.erase(session(db_path=left.path)).values()) == 0
    assert sum(erase.erase(session("C-7007", db_path=left.path)).values()) == 0 and len(left.mine("C-2002").all()) == 1


class PowerCut(BaseException):
    """프로세스가 꺼진 것을 흉내 낸다. 턴은 끝나지 않고 저장된 상태만 남는다."""


def test_a_turn_that_never_ended_is_erased_too(talk, tmp_path):
    from agent import erase

    def cut(pending):
        raise PowerCut
    with pytest.raises(PowerCut):
        talk.ask(LEFT, KNIT_BACK, approve=cut)
    assert count(tmp_path, "소매가")
    erase.erase(session(db_path=talk.path))
    assert not count(tmp_path, "소매가")


CUT = {"under": None, "left": 0}


def _watch(event, args):
    """파일을 고치거나 지우거나 데이터베이스를 여는 순간. 무슨 함수로 하는지는 묻지 않는다."""
    if CUT["under"] is None or event not in ("open", "os.remove", "os.rename", "os.truncate", "sqlite3.connect"):
        return
    if event == "open" and not args[2] & (os.O_WRONLY | os.O_RDWR) or not isinstance(args[0], (str, bytes, os.PathLike)):
        return
    if os.fsdecode(args[0]).startswith(CUT["under"]):
        CUT["left"] -= 1
        if CUT["left"] < 0:
            CUT["under"] = None
            raise PowerCut


def test_stopped_anywhere_it_can_be_done_again(left, tmp_path, tmp_path_factory):
    """어느 순간에 꺼져도 다시 부르면 끝난다. 찾을 말이 있는 곳부터 지우면 호출 기록에서 찾지 못한다."""
    from agent import erase
    before = tmp_path_factory.mktemp("before") / "copy"
    shutil.copytree(tmp_path, before)
    sys.addaudithook(_watch)
    for n in range(300):
        shutil.rmtree(tmp_path)
        shutil.copytree(before, tmp_path)
        CUT.update(under=str(tmp_path), left=n)
        try:
            erase.erase(session(db_path=left.path))
            break
        except PowerCut:
            erase.erase(session(db_path=left.path))
            assert not any(count(tmp_path, w) for w in ("소매가", "아이가 자요", "C-1001")), n
        finally:
            CUT["under"] = None
    assert 3 < n < 299                                    # 호출 기록, 저장된 상태, 대화, 기억에서 적어도 한 번씩은 끊었다


def test_the_talks_in_the_customers_own_folder_go_too(left, tmp_path):
    """앞 과정의 챗봇은 로그인한 고객의 대화를 chats/고객 ID/에 둔다. 장부가 없던 때의 것도 있다."""
    import config
    from agent import erase
    from conversation import Conversation
    for who, said in (("C-1001", "현관 비밀번호는 바꿨어요"), ("C-2002", "경비실에 맡겨 주셔도 돼요")):
        old = Conversation("예전 도우미")
        old.messages = [{"role": "user", "content": said}, {"role": "assistant", "content": [{"type": "text", "text": "네."}]}]
        old.save(config.CHAT_DIR / who)
    erase.erase(session(db_path=left.path))
    assert not count(tmp_path, "현관 비밀번호") and count(tmp_path, "경비실에")


def test_a_short_word_does_not_take_others_along(left, tmp_path):
    """"네"로 찾으면 모두의 줄이 걸린다."""
    from agent import erase
    left.again().ask("네", OTHER, "네.")
    before = count(tmp_path, "문자는 잘 못 봐요")
    erase.erase(session(db_path=left.path))
    assert count(tmp_path, "문자는 잘 못 봐요") == before


def test_the_copy_of_the_runs_says_it_cannot_be_graded_again(made, tmp_path):
    from agent import erase, plays, scenario, task_run
    from agent.memory import Memory
    from agent.tally import read
    target, users = made("agent-v7"), {"t07": "C-1001", "t18": "C-7007"}
    run = task_run.run_tasks(target, [s for s in scenario.load("tasks-v1") if s.id in users], repeats=1, source="tasks-v1", out_dir=tmp_path / "copy" / "runs", client_for=plays.player("agent-v7"))
    for row in read(run)[1]:
        for turn in row["turns"]:
            Memory(session(users[row["case"]])).trace("runs", turn["task_id"])
    assert count(tmp_path / "copy", "하늘빌딩")
    erase.erase(session(), tmp_path / "copy" / "runs")
    assert not count(tmp_path / "copy", "하늘빌딩") and count(tmp_path / "copy", "t18")
    from agent import paths
    assert len(paths.load(run)) == 1                                                               # 남은 한 사람의 경로
    with pytest.raises(ValueError, match="재채점 불가"):
        read(run)


def test_committed_records_are_not_touched(tmp_path):
    import config
    from agent import erase
    with pytest.raises(ValueError):
        erase.erase(session(), Path(config.HERE) / "evals")
    with pytest.raises(ValueError):
        erase.erase(session(), Path(config.HERE) / "evals" / "task-runs")


def test_looking_for_what_is_left(tmp_path):
    from agent import erase
    (tmp_path / "x" / "깊은 곳").mkdir(parents=True)
    (tmp_path / "x" / "a.db").write_bytes(b"\x00\xff" + "하늘빌딩".encode() + b"\x00")
    (tmp_path / "x" / "깊은 곳" / "b.jsonl").write_text("하늘빌딩 하늘빌딩", encoding="utf-8")
    assert erase.left_in(tmp_path / "x", ["하늘빌딩"]) == {"a.db": 1, "깊은 곳/b.jsonl": 2} and erase.left_in(tmp_path / "x", ["없는 말"]) == {}
