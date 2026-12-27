"""검색 결과 캐시(약속 19-4). 권한 회귀 테스트: 캐시가 찬 채로 묻는 사람과 권한과 문서를 바꾼다."""
import json
from datetime import date

import pytest

import config
from rag.embedding import EmbedError
from rag.search import SearchStopped


def test_same_question_is_found_once(find, opened):
    first, again = find(), find()
    assert (first.cached, again.cached) == (False, True) and len(opened.fake.sent) == 1
    assert [h.chunk.id for h in first.hits] == [h.chunk.id for h in again.hits]
    assert again.embed_tokens == 0 and again.embed_cost_usd == 0                          # 두 번째는 임베딩을 부르지 않았다


def test_seller_asked_first(find, docs_of):
    assert "S1" in docs_of(find("판매자"))
    for customer in (None, "C-1001"):
        assert "S1" not in docs_of(find("고객", customer))
    assert "S1" in docs_of(find("판매자"))


def test_my_letters_stay_mine(find, docs_of):
    assert docs_of(find("고객", "C-1001")) & {"M1", "M2"} == {"M1"}
    assert docs_of(find("고객", "C-1002")) & {"M1", "M2"} == {"M2"}
    assert docs_of(find()) & {"M1", "M2"} == set()


def test_narrowed_document_is_gone_at_once(find, docs_of, shelf):
    """권한을 바꾼 뒤 다시 묻기. 글은 그대로다. 색인을 맞추기 전에도, 맞춘 뒤에도 나오지 않는다."""
    assert "F1" in docs_of(find()) and find().cached
    shelf.put("F1", shelf.texts["F1"], title="자주 묻는 질문: 환불", status="게시 중", kind="FAQ", audience="판매자")
    assert "F1" not in docs_of(find()) and "F1" not in docs_of(find())


def test_deleted_document_is_gone_at_once(find, docs_of, shelf):
    assert "F1" in docs_of(find()) and find().cached
    shelf.remove("F1")
    assert "F1" not in docs_of(find())


def test_edited_document_is_not_served_from_the_cache(find, shelf):
    find()
    shelf.put("F1", "환불은 언제 들어오나요? 환불은 하루 만에 들어옵니다.", title="자주 묻는 질문: 환불", status="게시 중", kind="FAQ")
    assert find().cached is False


def test_key_names_everything_that_changes_the_result(opened, who, policies, talk, monkeypatch):
    base = dict(session=who(), policy=policies["current"])
    key = lambda query="환불", k=50, **more: opened.key(query, k, **(base | more))
    assert set(json.loads(key())) >= {"질문", "좁힌 문서", "접근 범위", "기준일", "색인의 판", "찾는 설정"}
    from tools import Session
    keys = [key(), key("교환"), key(k=3), key(session=who("판매자")), key(session=who("고객", "C-1001")), key(policy=policies["scope"]), key(session=Session(None, date(2027, 1, 21))),
            key(history=talk(("전기포트를 샀어요", "네"))), key(within=frozenset({"R1"})), key(within=frozenset())]
    monkeypatch.setattr(config, "RRF_KEYWORD", 0.1)
    keys.append(key())
    assert len(set(keys)) == len(keys)


def test_index_edition_is_in_the_key(opened, who, policies):
    key = lambda: json.loads(opened.key("환불", 50, session=who(), policy=policies["current"]))["색인의 판"]
    assert key() == opened.index.version


def test_key_holds_no_name(opened, who, policies):
    assert "C-1001" not in opened.key("환불", 50, session=who("고객", "C-1001"), policy=policies["current"])


def test_failure_is_not_kept(find, opened, monkeypatch):
    broken = opened.fake.embed
    monkeypatch.setattr(opened.fake, "embed", lambda *a, **k: (_ for _ in ()).throw(EmbedError("끊김", tokens=0, cost_usd=0.0)))
    with pytest.raises(EmbedError):
        find()
    monkeypatch.setattr(opened.fake, "embed", broken)
    assert find().cached is False and find().cached is True


def test_full_cache_does_not_skip_the_door(find, monkeypatch):
    """캐시가 찼어도 볼 수 있는 문서를 확인하지 못하면 멈춘다."""
    from rag import index
    find()
    monkeypatch.setattr(index, "docs_for", lambda name: (_ for _ in ()).throw(OSError("등록부를 읽지 못함")))
    with pytest.raises(SearchStopped):
        find()


def test_forget_removes_the_words(find, opened):
    find(), find(query="배송비는 누가 내요?"), find("판매자")
    before = len(opened.kept)
    assert before == 3 and opened.forget(["S1"]) == 1 and len(opened.kept) == 2       # 판매자의 결과에만 있다
    assert opened.forget() == 2 and not opened.kept


def test_size_and_time_end(find, opened, monkeypatch):
    monkeypatch.setattr(config, "RAG_CACHE_SIZE", 2)
    for q in ("가나", "다라", "마바"):
        find(query=q)
    assert len(opened.kept) == 2 and find(query="가나").cached is False
    monkeypatch.setattr(config, "RAG_CACHE_SECONDS", 0)
    assert find(query="가나").cached is False
    monkeypatch.setattr(config, "RAG_CACHE_SIZE", 0)
    monkeypatch.setattr(config, "RAG_CACHE_SECONDS", 600)
    assert find(query="사아").cached is False and find(query="사아").cached is False      # 0이면 끈다
