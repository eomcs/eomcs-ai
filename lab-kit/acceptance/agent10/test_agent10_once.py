"""약속 31-2, 31-5, 31-7: 한 번만 찾는 길은 agent-v8에 가게의 이름만 더한 것이다. 물음이 하나면 그 길로 간다."""
import json

import pytest
from agent10_help import ENOUGH, KNIT, KNIT_BACK, OTHER, Talk, plain, seeks, stop_of, words

SHOES = "러닝화 HM-RN-2041 파는 가게가 연말에 쉬어요?"
TWO = "선물 포장은 얼마예요? 비밀번호는 어떻게 다시 만들어요?"


@pytest.fixture
def way(monkeypatch):
    import config
    return lambda name: monkeypatch.setattr(config, "SEEK", name)


def both(made, folder, text, *steps, before=lambda talk: talk, **more):
    """같은 질문을 agent-v8과 agent-v9에게."""
    found = []
    for name in ("agent-v8", "agent-v9"):
        talk = before(Talk(made(name), folder / name))
        answer = talk.ask(text, *steps, **more)
        found.append((talk, answer))
    return found


@pytest.mark.parametrize("text", [SHOES, "환불은 며칠 걸려요?"])
def test_without_the_shop_table_nothing_changes(made, tmp_path, way, text):
    way("once")
    old, new = [plain({"요청": t.bodies(), "답": [a.text, a.status, a.tool_calls, a.path, a.retrieval]}) for t, a in both(made, tmp_path, text, OTHER, "확인했습니다.", before=Talk.drop_shops)]
    assert old == new


def test_the_shop_name_is_the_only_difference(made, tmp_path, way):
    way("once")
    (old, _), (new, _) = both(made, tmp_path, SHOES, OTHER, "확인했습니다.")
    a, b = plain(old.sent()[0]), plain(new.sent()[0])
    more = [m for m in b["messages"] if m not in a["messages"]]
    assert {k: v for k, v in a.items() if k != "messages"} == {k: v for k, v in b.items() if k != "messages"} and [m for m in b["messages"] if m not in more] == a["messages"]
    assert len(more) == 1 and more[0]["role"] == "system" and all(w in words(more[0]["content"]) for w in ("HM-RN-2041", "달리기공방"))


def test_the_bridge_says_the_name_and_nothing_else(talk, way):
    way("once")
    talk.ask(SHOES, OTHER, "확인했습니다.")
    assert "달리기공방" in talk.everything() and "SL-102" not in talk.everything()      # 가게의 번호는 알려 주지 않는다
    talk.again().ask("환불은 며칠 걸려요?", OTHER, "확인했습니다.")
    assert "달리기공방" not in talk.everything()
    talk.again().ask("HM-ZZ-9999 파는 가게가 어디예요?", OTHER, "확인했습니다.")        # 모르는 상품은 지어내지 않는다
    assert not [n for n in talk.notes() if "HM-ZZ-9999" in n]


def test_one_question_goes_once_and_two_go_on(talk, way):
    way("route")
    answer = talk.ask("환불은 며칠 걸려요?", OTHER, "확인했습니다.")
    assert not talk.judged() and not seeks(answer) and "search_docs" not in {t["name"] for t in talk.sent()[0]["tools"]}
    answer = talk.again().ask(TWO, OTHER, ENOUGH, "확인했습니다.")
    assert len(talk.judged()) == 1 and stop_of(answer) == "충분"


def test_unknown_ways_stop(talk, way, monkeypatch):
    import config
    way("twice")
    with pytest.raises(ValueError):
        talk.ask("환불은 며칠 걸려요?", OTHER, "확인했습니다.")
    way("more")
    monkeypatch.setattr(config, "RAG_FIND", "tool")       # 처음 찾기를 모델에게 맡기지 않는다
    with pytest.raises(ValueError):
        talk.ask("환불은 며칠 걸려요?", OTHER, "확인했습니다.")


def test_the_procedure_comes_first(talk):
    """취소·반품의 절차가 턴을 끝냈으면 찾지도 판정하지도 않는다."""
    answer = talk.ask(f"주문 {KNIT} 단순 변심으로 반품해 주세요. 목요일 오전에 와 주세요", KNIT_BACK | {"day": "목요일", "slot": "오전"}, approve=True)
    assert answer.status == "ok" and "49,000" in answer.text and not talk.judged() and not seeks(answer)
    talk.again()
    asked = talk.ask(f"주문 {KNIT} 단순 변심으로 반품해 주세요", KNIT_BACK, approve=None)
    assert not talk.judged() and not seeks(asked)


def test_the_settings_tell_the_ways_apart(made, way):
    found = {}
    for name in ("once", "more", "route"):
        way(name)
        found[name] = made("agent-v9").settings()
    old = made("agent-v8").settings()
    assert [found[n]["seek"]["way"] for n in found] == list(found) and found["more"]["seek"]["limit"] == 4
    assert found["once"]["tools_hash"] == old["tools_hash"] != found["more"]["tools_hash"] and found["more"]["risks"]["search_docs"] == "읽기"
    assert "seek" not in old and json.dumps(found, ensure_ascii=False)
