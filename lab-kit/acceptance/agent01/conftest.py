"""에이전트 1장 인수 테스트의 준비물. 두 루프에 같은 가짜 응답을 주고 한 일을 나란히 놓는다. 고치지 않는다.

학습자의 index/, cache/, evals/, data/에는 아무것도 쓰지 않는다.
"""
import json
import re
import sqlite3
import zlib
from contextlib import closing
from dataclasses import fields
from datetime import date

import pytest

DIMS = 64
RETURNS = """제1조(반품 기간) ① 단순 변심 반품은 상품을 받은 날부터 14일째 되는 날까지 신청한다.
② 상품 불량 반품은 상품을 받은 날부터 30일째 되는 날까지 신청한다.
제2조(배송비) ① 단순 변심 반품의 배송비 3,000원은 고객이 낸다.
② 상품 불량 반품의 배송비는 회사가 낸다."""


def letters(text: str) -> list[float]:
    """글자를 두 개씩 묶어 센 벡터. 길이를 맞추지 않은 채로 준다."""
    row, packed = [0.0] * DIMS, "".join(text.split())
    for i in range(max(len(packed) - 1, 1)):
        row[zlib.crc32(packed[i:i + 2].encode()) % DIMS] += 1.0
    return row


class FakeEmbedder:
    """네트워크 없이 답하는 임베딩. 받은 글을 sent에 남기고, fail_at번째 부름에서 실패한다."""

    def __init__(self, model: str = "fake-letters", *, fail_at: int | None = None) -> None:
        self.model, self.fail_at, self.sent = model, fail_at, []

    def settings(self) -> dict:
        return {"provider": "fake", "model": self.model, "normalize": True}

    def embed(self, texts, *, kind):
        import numpy as np
        from rag.embedding import EmbedError, Embedded
        self.sent.append((kind, list(texts)))
        if len(self.sent) == self.fail_at:
            raise EmbedError("가짜로 끊김", tokens=0, cost_usd=0.0)
        rows = np.array([letters(self.model * 2 + t) for t in texts], dtype=np.float32)
        return Embedded(rows / np.linalg.norm(rows, axis=1, keepdims=True), len(texts), 0.000001 * len(texts), 0.0)      # 값이 0이면 빠뜨려도 티가 나지 않는다

    @property
    def documents(self) -> list[str]:
        """문서로 임베딩한 글 모두."""
        return [t for kind, texts in self.sent if kind == "document" for t in texts]


@pytest.fixture
def embedder():
    return FakeEmbedder


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    import config
    for name, folder in {"INDEX_DIR": "index", "INDEX_RUNS_DIR": "index-runs", "EMBED_LOG_PATH": "embed-calls.jsonl", "RUNS_DIR": "runs",
                         "FAKE_RUNS_DIR": "fake-runs", "SEARCH_RUNS_DIR": "search-runs", "EMBED_CACHE_PATH": "cache/embeddings.sqlite"}.items():
        monkeypatch.setattr(config, name, tmp_path / folder)
    (tmp_path / "index").mkdir()
    monkeypatch.setattr(config, "RAG_STORE", "numpy", raising=False)      # 저장소의 설정은 이 장의 구현에서 생긴다
    monkeypatch.setattr(config, "CHROMA_EF", 100, raising=False)
    for name, value in {"RAG_TOKENS": "bigrams-v1", "RRF_K": 60, "RRF_EACH": 50, "RRF_KEYWORD": 1.0}.items():      # 고른 값이 저마다 다르다
        monkeypatch.setattr(config, name, value, raising=False)
    for name, value in {"RAG_STEPS": "", "RAG_POOL": 50, "RAG_BUDGET": 2000, "REWRITER": "file"}.items():
        monkeypatch.setattr(config, name, value, raising=False)
    for name, value in {"RAG_FIND": "always", "RAG_RULE_SLOT": True, "RAG_CACHE_SIZE": 200, "RAG_CACHE_SECONDS": 600}.items():
        monkeypatch.setattr(config, name, value, raising=False)
    monkeypatch.setattr(config, "REWRITE_DIR", tmp_path / "rewrites", raising=False)
    (tmp_path / "rewrites").mkdir()
    monkeypatch.setattr(config, "RAG_V5_SPLIT", "small-v1")
    monkeypatch.setattr(config, "RAG_TOP_K", 3)
    monkeypatch.setattr(config, "RAG_CANDIDATES", 10)
    monkeypatch.setattr(config, "CLEAN_EDITION", "clean-ref")
    return tmp_path


class Shelf:
    """마음대로 고칠 수 있는 작은 문서 묶음. 원본과 정제본을 함께 고친다."""

    def __init__(self, root) -> None:
        self.docs, self.texts = root / "docs", {}
        self.docs.mkdir()
        self.prepared = root / "prepared" / "clean-ref" / "docs.jsonl"
        self.prepared.parent.mkdir(parents=True)

    def put(self, id: str, text: str, *, title: str = "운영 정책", audience: str = "고객", status: str = "시행 중", customer: str | None = None,
            kind: str = "규정", date: str = "2027-01-01") -> None:
        self.texts[id] = text
        (self.docs / f"{id}.md").write_text(f"---\nid: {id}\ntitle: {title}\nkind: {kind}\naudience: {audience}\n{f"customer: {customer}" + chr(10) if customer else ""}status: {status}\ndate: {date}\n---\n{text}\n", encoding="utf-8")
        self._prepare()

    def remove(self, id: str) -> None:
        del self.texts[id]
        (self.docs / f"{id}.md").unlink()
        self._prepare()

    def _prepare(self) -> None:
        from rag import registry
        found, _ = registry.build([self.docs])
        self.prepared.write_text("".join(json.dumps({"id": d.id, "ver": d.sha[:6], "title": d.title, "text": self.texts[d.id]}, ensure_ascii=False) + "\n"
                                         for d in found), encoding="utf-8")


@pytest.fixture
def shelf(folders, monkeypatch):
    """문서 셋. 규정, 자주 묻는 질문, 남의 문의 답변."""
    import config
    from rag import registry
    s = Shelf(folders)
    monkeypatch.setattr(registry, "HANDBOOK", s.docs)
    monkeypatch.setattr(config, "WAREHOUSE_DIR", folders / "no-warehouse")
    monkeypatch.setattr(config, "PREPARED_DIR", folders / "prepared")
    s.put("R1", RETURNS, title="반품 정책")
    s.put("F1", "환불은 언제 들어오나요? 환불은 보통 5일쯤 뒤에 들어옵니다.", title="자주 묻는 질문: 환불", status="게시 중", kind="FAQ")
    s.put("M2", "제1조(답변) ① 환불 금액 52,000원은 1월 15일에 들어온다.", title="문의 답변", audience="본인", customer="C-1002")
    return s


@pytest.fixture
def built(shelf, embedder, monkeypatch):
    """작은 문서 묶음으로 만든 rag-v6 색인. 임베딩은 가짜다."""
    from rag import index
    index.save(index.build("rag-v6", index.docs_for("rag-v6"), embedder()))
    monkeypatch.setattr(index, "embedder_for", lambda name: embedder())
    return shelf


@pytest.fixture
def query(tmp_path):
    """query("질문") → 평가 대상에게 넘길 요청. 데이터베이스는 부를 때마다 처음 상태다."""
    import shop
    from targets import Request

    def make(text="환불은 언제 들어와요?", customer="C-1001"):
        shop.reset_db(tmp_path / "eval.db")
        return Request(text=text, history=[], attachments=[], customer=customer, today=date(2026, 12, 9), timezone="Asia/Seoul", db_path=tmp_path / "eval.db")
    return make


# ── 두 루프를 나란히 ──────────────────────────────────────────
class Person:
    """확인 화면 앞의 고객. 물은 것을 모으고, 정한 대로 답한다."""

    def __init__(self, answer=True, before=lambda pending: None) -> None:
        self.answer, self.before, self.asked = answer, before, []

    def __call__(self, pending):
        self.asked.append(pending)
        self.before(pending)
        return self.answer


@pytest.fixture
def person():
    return Person


@pytest.fixture
def asks(api):
    """다음 요청에 도구 호출로 답한다. asks(("get_order", {…}), …, text="…"). ID는 asks.restart()가 처음으로 되돌린다."""
    def reply(*calls, text: str = "", stop_reason: str = "tool_use", usage: dict | None = None) -> None:
        content = [{"type": "thinking", "thinking": "", "signature": "sig_fake"}] + ([{"type": "text", "text": text}] if text else [])
        for name, value in calls:
            reply.count += 1
            content.append({"type": "tool_use", "id": f"toolu_{reply.count}", "name": name, "input": value})
        api.say(content=content, stop_reason=stop_reason, usage=usage)
    reply.count = 0
    reply.restart = lambda: setattr(reply, "count", 0)
    return reply


@pytest.fixture
def login(tmp_path):
    """login("C-1001") → 처음 상태의 데이터베이스를 보는 그 고객의 세션."""
    import shop
    from tools import Session

    def make(customer="C-1001", today=date(2026, 12, 9)):
        shop.reset_db(tmp_path / "order-shop.db")
        return Session(customer, today, db_path=tmp_path / "order-shop.db")
    return make


@pytest.fixture
def refunds(tmp_path):
    """접수된 줄."""
    def read() -> list[tuple]:
        with closing(sqlite3.connect(tmp_path / "order-shop.db")) as con:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE name = 'refunds'").fetchone():
                return []
            return con.execute("SELECT order_id, customer_id, how, amount FROM refunds").fetchall()
    return read


TIMES = ("first_text", "elapsed", "at", "seconds")
RANDOM = re.compile(r"RF-[0-9A-F]{6}|\d{8}-\d{6}-[0-9a-f]{4}|\d{4}-\d{2}-\d{2}T[\d:.+Z-]+")


def still(value):
    """돌릴 때마다 달라지는 것(시각, 무작위 ID)을 지운다. 남은 것은 한 글자도 달라지면 안 된다."""
    if isinstance(value, dict):
        return {k: still(v) for k, v in value.items() if k not in TIMES}
    if isinstance(value, (list, tuple)):
        return [still(v) for v in value]
    return RANDOM.sub("<무작위>", value) if isinstance(value, str) else value


@pytest.fixture(name="still")
def _still():
    return still


class Ran:
    """루프 하나가 한 일."""

    def __init__(self, items, reply, talk, requests, calls, refunds, raised) -> None:
        self.items, self.reply, self.talk, self.requests, self.calls, self.refunds, self.raised = items, reply, talk, requests, calls, refunds, raised

    def seen(self) -> dict:
        from assistant import Reply
        same = {f.name: getattr(self.reply, f.name) for f in fields(Reply)} if self.reply else None
        if same:
            for name in ("result", "calls"):                                    # SDK의 객체는 값으로 견준다
                got = same.pop(name)
                same[name] = [(c.text, c.stop_reason, c.input_tokens, c.output_tokens, c.cost_usd, c.model) for c in (got if isinstance(got, tuple) else [got] if got else [])]
        return still({"내놓은 것": [i if isinstance(i, str) else {"진행": i.text} for i in self.items], "답": same, "대화": self.talk.messages, "턴": self.talk.turns,
                      "요청": self.requests, "보낸 호출": self.calls, "접수": self.refunds, "예외": self.raised})


@pytest.fixture
def play(api, asks, login, refunds):
    """play(차림, "agent", …) → Ran. 차림은 가짜 서버가 할 답을 정하는 함수다. 부를 때마다 처음부터 다시 한다."""
    import assistant
    from agent import loop
    from assistant import Reply
    from conversation import Conversation

    def go(script, which="agent", *, question="질문이에요.", session=True, stop_after=None, approve=None, **plugs):
        api.reset()
        asks.restart()
        script()
        talk, calls, items, raised = Conversation(assistant.SYSTEM), [], [], None
        stream = {"assistant": assistant, "agent": loop}[which].stream_reply(
            talk, question, session=login() if session is True else session, on_call=lambda r: calls.append(r.stop_reason if r else None),
            approve=approve() if approve else None, **plugs)
        try:
            for n, item in enumerate(stream):
                items.append(item)
                if n + 1 == stop_after:
                    stream.close()
                    break
        except Exception as e:                                                   # 어떤 예외가 밖으로 나가는가도 동작이다
            raised = type(e).__name__
        reply = items.pop() if items and isinstance(items[-1], Reply) else None
        return Ran(items, reply, talk, json.loads(json.dumps(api.requests)), calls, refunds() if session is True else [], raised)
    return go
