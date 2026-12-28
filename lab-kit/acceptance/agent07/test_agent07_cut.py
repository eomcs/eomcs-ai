"""약속 28-4: 여섯 순간마다 프로세스를 정말로 끄고 이어 간다. 기대값은 약속의 표다."""
import json
import subprocess
import sys
from pathlib import Path

import pytest
from agent07_help import ASK_CANCEL, ASK_RETURN, CANCEL, RETURN, Talk

CHILD = Path(__file__).with_name("agent07_child.py")
# 순간: (끈 직후의 접수, 이어 간 뒤의 접수, 이어 간 뒤까지의 시도)
TABLE = {"쓰기 전": (0, 1, 1), "커밋 전": (0, 1, 2), "커밋 뒤": (1, 1, 2), "상태 저장 뒤": (1, 1, 1), "답하는 중": (1, 1, 1), "택배사 뒤": (1, 1, 1)}
CHANGED = ("쓰기 전", "커밋 전")
RUNS = {}


@pytest.fixture
def cut(made, tmp_path_factory, monkeypatch):
    """순간마다 자식 프로세스를 하나씩, 한꺼번에 띄운다. 꺼진 뒤의 폴더를 테스트가 나누어 쓴다."""
    import config
    if not RUNS:
        for name in [*TABLE, *(f"{n}+" for n in CHANGED), "쓰기 전~"]:
            folder = tmp_path_factory.mktemp("cut")
            monkeypatch.setattr(config, "CHECKPOINT_PATH", folder / "checkpoints.db")
            talk = Talk(made("agent-v6"), folder / "talk")
            first = talk.ask(*((ASK_RETURN, RETURN) if name == "택배사 뒤" else (ASK_CANCEL, CANCEL)))
            RUNS[name] = (folder, talk, first, subprocess.Popen([sys.executable, str(CHILD), str(folder), talk.conversation.id, first.screen["id"], name.rstrip("+~")]))
        for *_, child in RUNS.values():
            assert child.wait(120) == 9, "정해 둔 순간에 꺼지지 않았다"

    def of(name):
        folder, talk, first, _ = RUNS[name]
        monkeypatch.setattr(config, "CHECKPOINT_PATH", folder / "checkpoints.db")
        talk.reopen()
        return folder, talk, first
    return of


def carry_on(folder, talk, **more):
    from agent import cuts
    with cuts.at(None, None, folder / "writes.jsonl"):
        return talk.resume("이어서", **more)


@pytest.mark.parametrize("moment", TABLE)
def test_the_table_holds(cut, moment):
    from agent import cuts
    folder, talk, first = cut(moment)
    before, after, tries = TABLE[moment]
    assert len(talk.rows("refunds")) == before
    if moment == "택배사 뒤":
        assert (len(talk.courier.bookings), len(talk.rows("pickups"))) == (1, 0)
    done = carry_on(folder, talk)
    assert len(talk.rows("refunds")) == after and cuts.tries(folder / "writes.jsonl") == {"시도": tries, "반영": 1}
    assert done.stop == "answered" and done.task_id == first.task_id and talk.conversation.turns == 1
    assert "접수했습니다" in done.text and "이미" not in done.text                              # 처음 부탁한 고객이다
    if moment == "택배사 뒤":
        assert (len(talk.courier.sent), len(talk.courier.bookings), len(talk.rows("pickups"))) == (1, 1, 1)
    with pytest.raises(ValueError):
        talk.resume("이어서")


@pytest.mark.parametrize("moment", CHANGED)
def test_the_world_moved_while_it_was_off(cut, moment):
    folder, talk, first = cut(moment + "+")
    talk.sql("UPDATE orders SET item_total = 79000 WHERE order_id = '20261203-1188'")
    again = carry_on(folder, talk)
    assert again.stop == "waiting" and again.screen["amount"] == 79000 and talk.rows("refunds") == []
    assert talk.resume("거절", screen=again.screen).stop == "answered" and talk.rows("refunds") == []


def test_an_approval_dies_while_it_is_off(cut):
    """살아 있을 때 답했다. 쓰기 전에 꺼졌고, 켜졌을 때는 만료되어 있다. 답한 때가 아니라 쓰는 때를 본다."""
    folder, talk, first = cut("쓰기 전~")
    done = carry_on(folder, talk, hours=25)
    assert done.stop == "answered" and done.screen is None and talk.rows("refunds") == []


def test_the_receipt_is_still_there_in_json(cut):
    """택배사의 장부는 우리 프로세스와 따로 남는다."""
    folder, *_ = cut("택배사 뒤")
    assert len(json.loads((folder / "talk" / "courier.json").read_text(encoding="utf-8"))["bookings"]) == 1
