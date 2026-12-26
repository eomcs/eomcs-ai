"""7장 인수 테스트의 준비물. 사진과 PDF, 양식에 옮겨 적은 답, 로그인 세션. 고치지 않는다."""
import io
import json
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest

MINE, MUG = "20261203-1188", "20261125-0317"
STATEMENT = {"kind": "하루마켓 거래명세서", "store": "하루마켓", "order_id": MUG, "date": "2026-11-25",
             "lines": [{"name": "세라믹 머그컵 (화이트)", "amount": 24000}, {"name": "티스푼 세트", "amount": 8500}],
             "item_total": 32500, "shipping_fee": 3000, "total": 35500}


@pytest.fixture
def statement():
    """statement(order_id=None) → 거래명세서를 옮겨 적은 양식. 칸을 바꿀 수 있다."""
    return lambda **changes: STATEMENT | changes


@pytest.fixture
def photo(tmp_path):
    """photo("이름.jpg", (가로, 세로), …) → 사진 파일의 경로. 왼쪽 위 4분의 1만 빨갛다."""
    from PIL import Image

    def make(name: str = "photo.png", size=(200, 100), *, kind: str | None = None, folder: Path = tmp_path, **options) -> Path:
        image = Image.new("RGB", size, "white")
        image.paste("red", (0, 0, size[0] // 2, size[1] // 2))
        out = io.BytesIO()
        image.save(out, kind or {"jpg": "JPEG"}.get(name[-3:], name[-3:].upper()), **options)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(out.getvalue())
        return folder / name
    return make


@pytest.fixture
def pdf(tmp_path):
    """pdf(쪽수, password=…) → 빈 PDF의 경로. 글자 층이 없다."""
    from pypdf import PdfWriter

    def make(pages: int = 1, password: str | None = None) -> Path:
        writer = PdfWriter()
        for _ in range(pages):
            writer.add_blank_page(200, 200)
        if password is not None:
            writer.encrypt(password)
        path = tmp_path / f"{pages}-{password}.pdf"
        writer.write(path)
        return path
    return make


@pytest.fixture
def warranty() -> Path:
    import shop
    return Path(shop.DATA_DIR) / "docs" / "warranty-runningshoe.pdf"


@pytest.fixture
def form(api):
    """다음 요청에 양식(JSON)으로 답한다. form(statement()) 또는 form("아무 글")"""
    def reply(value, stop_reason: str = "end_turn") -> None:
        api.say(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False), stop_reason)
    return reply


@pytest.fixture
def db(tmp_path):
    import shop
    path = tmp_path / "order-shop.db"
    shop.reset_db(path)
    return path


@pytest.fixture
def refunds(db):
    """접수된 줄의 수."""
    def count() -> int:
        with closing(sqlite3.connect(db)) as con:
            exists = con.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'refunds'").fetchall()
            return con.execute("SELECT count(*) FROM refunds").fetchone()[0] if exists else 0
    return count


@pytest.fixture
def login(db):
    from tools import Session
    return lambda customer="C-1001": Session(customer, date(2026, 12, 9), db_path=db)


@pytest.fixture
def asks(api):
    """다음 요청에 도구 호출로 답한다. asks(("calc_refund", {…}))"""
    def reply(*calls: tuple[str, dict]) -> None:
        api.say(content=[{"type": "tool_use", "id": f"toolu_{n}", "name": name, "input": value}
                         for n, (name, value) in enumerate(calls, start=1)], stop_reason="tool_use")
    return reply


@pytest.fixture
def ask(login):
    """ask("질문", 경로, 경로…, talk=…) → (내놓은 것들, Reply, 대화)"""
    import assistant
    import attachments
    from conversation import Conversation

    def call(question: str, *paths, talk=None, **options):
        talk = talk if talk is not None else Conversation(assistant.SYSTEM)
        *items, reply = assistant.stream_reply(talk, question, session=login(),
                                               attachments=[attachments.load(p) for p in paths], **options)
        assert isinstance(reply, assistant.Reply)
        return items, reply, talk
    return call


@pytest.fixture
def notes():
    """요청에 실린 앱 알림의 글을 하나로."""
    return lambda request: "\n".join(m["content"] for m in request["messages"] if m["role"] == "system")


@pytest.fixture
def last_question():
    """요청에 실린 마지막 질문의 내용. 도구 결과는 건너뛴다."""
    def find(request: dict):
        return [m["content"] for m in request["messages"] if m["role"] == "user"
                and (isinstance(m["content"], str) or m["content"][0]["type"] != "tool_result")][-1]
    return find
