"""누가 무엇을 볼 수 있나(약속 17-1, 17-2)."""
from datetime import date

import pytest

from rag import index, registry
from rag.policy import POLICIES, standing, visible
from tools import Session

TODAY = date(2027, 1, 20)


def seen(shelf, session, policy: str = "current") -> set[str]:
    return set(visible(registry.build([shelf.docs])[0], session, POLICIES[policy]))


def test_session_is_a_customer_unless_told():
    assert Session("C-1001", TODAY).role == "고객" and Session(None, TODAY, role="판매자").role == "판매자"


@pytest.mark.parametrize("status, group", [("시행 중", "지금"), ("게시 중", "지금"), ("종료", "끝남"), ("대체됨", "대체"), ("폐지(2026-10-01 개정판으로 대체)", "대체"),
                                           ("초안", "모름"), ("공개", "모름"), ("", "모름"), (None, "모름")])
def test_standing(status, group):
    assert standing(status) == group


def test_customer_sees_customer_documents_only(shelf):
    assert seen(shelf, Session(None, TODAY)) == {"R1", "R2", "R4"}


def test_own_document_belongs_to_one_customer(shelf):
    assert seen(shelf, Session("C-1001", TODAY)) == {"R1", "R2", "R4", "M1"}
    assert seen(shelf, Session("C-1002", TODAY)) == {"R1", "R2", "R4", "M2"}


def test_seller_sees_seller_documents_but_nobodys_own(shelf):
    assert seen(shelf, Session(None, TODAY, role="판매자")) == {"R1", "R2", "R4", "S1"}
    assert not {"M1", "M2"} & seen(shelf, Session("C-1001", TODAY, role="판매자"), "scope")


def test_scope_keeps_every_state_but_not_every_audience(shelf):
    assert seen(shelf, Session(None, TODAY), "scope") == {"R1", "R2", "R3", "R4", "X1"}


@pytest.mark.parametrize("session", [None, Session(None, TODAY, role="관리자"), Session(None, TODAY, role="")])
def test_unknown_people_stop(shelf, session):
    with pytest.raises(ValueError):
        seen(shelf, session)


@pytest.mark.parametrize("customer", [None, "1001", "C-10011"])
def test_own_document_without_an_owner_is_nobodys(shelf, customer):
    shelf.put("M3", "제1조(답변) ① 환불했다.", audience="본인", customer=customer)
    docs, notes = registry.build([shelf.docs])
    assert next(d for d in docs if d.id == "M3").audience is None and any("M3" in n for n in notes)
    assert "M3" not in seen(shelf, Session(None, TODAY), "scope") | seen(shelf, Session("C-1001", TODAY), "scope")


def test_owner_is_only_on_own_documents(shelf):
    docs = {d.id: d for d in registry.build([shelf.docs])[0]}
    assert docs["M1"].customer == "C-1001" and docs["M1"].audience == "본인" and docs["R1"].customer is None


def test_index_v6_holds_everyones_documents(shelf):
    assert {d.id for d in index.docs_for("rag-v6")} == {"R1", "R2", "R3", "R4", "S1", "M1", "M2", "X1"}
    assert {d.id for d in index.docs_for("rag-v5")} == {"R1", "R2", "R3", "R4", "X1"}                # 앞 장의 색인에는 본인용도 들어가지 않는다


def test_document_without_an_audience_is_not_indexed(shelf):
    shelf.put("U1", "제1조(환불) ① 환불한다.", audience="직원")
    assert "U1" not in {d.id for d in index.docs_for("rag-v6")}
