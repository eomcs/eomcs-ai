"""상품 안내서 빨리 찾기의 테스트. 네트워크를 쓰지 않는다."""
from datetime import date

import pytest

import config
from rag11.manuals import Manuals
from tools import Session

CUSTOMER = Session("C-1001", date(2026, 12, 9))
KETTLE = "전기포트 HM-KT-1150 안내\n\n물때는 식초를 넣고 끓여 없앱니다.\n\n보증 기간은 1년입니다."


@pytest.fixture
def manuals():
    calls = []

    def embed(model, kind, texts):
        calls.append(kind)
        return [[float(t.count(c)) for c in "물때보증캐리어"] for t in texts]

    made = Manuals({"embedding": config.EMBED_MODEL}, embed)
    made.calls = calls
    return made


def test_nearest_paragraph_comes_first(manuals):
    manuals.put("P09", KETTLE)
    assert manuals.search("물때 어떻게 없애요?", session=CUSTOMER)[0]["text"].startswith("물때는")


def test_code_is_found_even_when_the_meaning_is_far(manuals):
    manuals.put("P09", KETTLE)
    manuals.put("P30", "캐리어 HM-LG-8305 안내\n\n바퀴는 네 개입니다.")
    assert "HM-LG-8305" in manuals.search("HM-LG-8305 물때 보증", 1, session=CUSTOMER)[0]["text"]


def test_same_question_is_not_embedded_again(manuals):
    manuals.put("P09", KETTLE)
    manuals.search("보증 기간은?", session=CUSTOMER)
    before = len(manuals.calls)
    manuals.search("보증  기간은?", session=CUSTOMER)
    assert len(manuals.calls) == before


def test_empty_shelf(manuals):
    assert manuals.search("보증 기간은?", session=CUSTOMER) == []


def test_new_text_replaces_the_old(manuals):
    manuals.put("P09", KETTLE)
    manuals.put("P09", KETTLE.replace("1년", "2년"))
    assert "2년" in manuals.search("보증 기간은?", 1, session=CUSTOMER)[0]["text"]


def test_removed_manual_is_not_found(manuals):
    manuals.put("P09", KETTLE)
    manuals.remove("P09")
    assert manuals.search("보증 기간은?", session=CUSTOMER) == []


def test_span_points_into_the_original(manuals):
    manuals.put("P09", KETTLE)
    piece = manuals.search("물때 어떻게 없애요?", 1, session=CUSTOMER)[0]
    assert KETTLE[slice(*piece["span"])] == piece["text"]
