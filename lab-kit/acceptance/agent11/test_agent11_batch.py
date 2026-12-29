"""약속 32-5: 배치로 맡기고, 이름으로 맞추고, 보냈는지 모르면 다시 보내지 않는다."""
import httpx2
import pytest
from agent11_help import TODAY, Room, command, draft, sort

ANSWERS = {"a1": [sort(product="니트"), draft("49,000원을 돌려받으십니다.", "반품 접수")], "b1": [sort("배송", "롱패딩", None), draft("배송 중입니다.")], "c1": [sort("불만", reason=None), draft("죄송합니다.")]}


@pytest.fixture
def three(desk):
    return [desk.letter("a1", "니트 가디건 반품하면 얼마예요?"), desk.letter("b1", "롱패딩 언제 와요?", "C-2002"), desk.letter("c1", "세 번째 문의예요. 신고합니다.")]


def finish(desk, letters, **more):
    from agent import inbox
    room = Room(ANSWERS, letters, **more)
    run = inbox.submit(letters, client=room.api.client(), today=TODAY)
    for _ in range(6):
        if run.stage == "끝":
            break
        inbox.advance(run, client=room.api.client(), db_path=desk.db)
    return room, run


def test_two_steps_and_the_same_result(desk, three):
    """배치 둘로 끝난다. 결과가 거꾸로 와도 이름으로 맞추고, 지금 처리한 것과 같다."""
    room, run = finish(desk, three)
    assert run.stage == "끝" and len(room.batches) == 2 and all(len(b["requests"]) == 3 for b in room.batches)
    assert {r["custom_id"] for r in room.batches[0]["requests"]} == {"a1", "b1", "c1"}
    now = desk.now(ANSWERS, three)
    bare = lambda rows: [{k: v for k, v in r.items() if k != "cost_usd"} for r in rows]
    assert bare(run.rows) == bare(now)
    for a, b in zip(run.rows, now):
        assert a["cost_usd"] == pytest.approx(b["cost_usd"] / 2)


def test_not_yet(desk, three):
    from agent import inbox
    room = Room(ANSWERS, three, waits=1)
    run = inbox.submit(three, client=room.api.client(), today=TODAY)
    assert run.stage == "분류" and inbox.advance(run, client=room.api.client(), db_path=desk.db) is False and run.stage == "분류" and len(room.batches) == 1
    assert inbox.advance(run, client=room.api.client(), db_path=desk.db) is True and run.stage == "초안"


def test_a_run_goes_on_in_another_process(desk, three):
    """맡긴 뒤에 꺼도 파일에서 이어 간다."""
    from agent import inbox
    room = Room(ANSWERS, three)
    id = inbox.submit(three, client=room.api.client(), today=TODAY).id
    for _ in range(3):
        inbox.advance(inbox.open_run(id), client=room.api.client(), db_path=desk.db)
    assert inbox.open_run(id).stage == "끝" and len(room.batches) == 2


@pytest.mark.parametrize("kind", ["errored", "expired", "canceled"])
def test_a_lost_letter_goes_to_a_person(desk, three, kind):
    room, run = finish(desk, three, fail={"b1": kind})
    rows = {r["id"]: r for r in run.rows}
    assert len(rows) == 3 and "초안을 만들지 못함" in rows["b1"]["flags"] and rows["b1"]["errors"] and rows["a1"]["draft"]
    assert "b1" not in {r["custom_id"] for r in room.batches[1]["requests"]}


def test_never_twice_when_unsure(desk, three):
    """보냈는데 답이 끊겼다. SDK도 다시 보내지 않고, 다음에 불러도 멈춘다."""
    from agent import inbox
    room = Room(ANSWERS, three, refuse=httpx2.ReadTimeout)
    with pytest.raises(Exception):
        inbox.submit(three, client=room.api.client(), today=TODAY)
    assert len(room.batches) == 1
    [path] = list(__import__("config").INBOX_DIR.glob("*.json"))
    run = inbox.open_run(path.stem)
    assert run.sending and run.batch is None
    with pytest.raises(RuntimeError):
        inbox.advance(run, client=room.api.client(), db_path=desk.db)
    assert len(room.batches) == 1


def test_a_refused_batch_is_not_unsure(desk, three):
    """서버가 받지 않았다고 분명히 말했으면(400) 보내는 중으로 남기지 않는다."""
    from agent import inbox
    import config
    with pytest.raises(Exception):
        inbox.submit(three, client=Room(ANSWERS, three, refuse=400).api.client(), today=TODAY)
    assert not any(inbox.open_run(p.stem).sending for p in config.INBOX_DIR.glob("*.json"))


def test_the_commands(monkeypatch, capsys, tmp_path):
    """now, submit, next를 명령줄에서 부른다. 주문은 언제나 처음 상태의 것이다. data/shop.db가 없어도 돈다."""
    import config
    import llm
    import shop
    from agent import inbox
    letters = inbox.load()
    room = Room({x.id: [sort(product="니트"), draft()] for x in letters}, letters, waits=1)
    monkeypatch.setattr(shop, "DB_PATH", tmp_path / "없는.db")

    def cli(*args) -> str:
        """명령마다 새 클라이언트를 준다. 다 쓰고 닫는 구현도 있다. 맡긴 배치는 room에 남는다."""
        one, many = room.api.client(), room.api.async_client()   # llm의 함수로 만들므로 바꿔 끼우기 전에 만든다
        with monkeypatch.context() as patch:
            for name, made in {"get_client": one, "make_client": one, "make_async_client": many}.items():
                patch.setattr(llm, name, lambda made=made, **_: made)
            return command(patch, capsys, *args)
    ids = lambda: {p.stem for p in config.INBOX_DIR.glob("*.json")}
    said = cli("now")
    [now] = ids()
    assert now in said and all(x.id in said for x in letters) and inbox.open_run(now).stage == "끝"
    assert any(r["facts"]["orders"] for r in inbox.open_run(now).rows)
    said = cli("submit")
    [id] = ids() - {now}
    assert id in said and inbox.open_run(id).stage == "분류"
    assert "아직 끝나지 않았다" in cli("next", id)
    for _ in range(3):
        said = cli("next", id)
    assert inbox.open_run(id).stage == "끝" and all(x.id in said for x in letters)
