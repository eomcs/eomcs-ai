"""했다고 말한 것을 답의 글에서 찾는다(에이전트 2장, 3·4장에서 고침, 교재 제공). 말의 규칙은 사람이 정한다. 어림이다. 놓치는 말도 잘못 잡는 말도 있다.

얼마나 놓치는지는 agent04/said.py가 사람이 표시한 문장으로 잰다.
"""
import re

from agent.words import compact

_JOSA = "(은|는|이|가|을|를|도|하러)?"
_NOT = r"(?!는지|나요|을까|다면|되면|하면|되지|하지|지않|던|된|되는|하는|후|뒤|예정)"
_DONE = r"(했|하였|되었|됐|완료|마쳤|끝났|해드렸|처리했|잡았|잡혔)"
_OTHER = "".join(f"(?<!{word}{josa})" for word in ("교환", "수거") for josa in ("", "을", "를", "은", "는", "이", "가", "도"))      # 다른 일의 접수다
_NEAR = r"[^.!?\n]"         # 같은 문장 안에서만 잇는다
WORDS = {     # 표 → 그 표에 줄이 생겼다는 뜻의 말. compact()한 글에서 찾는다
    "refunds": re.compile(rf"{_OTHER}(접수|취소|반품신청|환불신청)(처리)?{_JOSA}{_DONE}{_NOT}|환불(처리)?{_JOSA}{_DONE}{_NOT}"),
    "pickups": re.compile(rf"수거(를|는|도)?(예약|신청|접수)?{_JOSA}({_DONE}{_NOT}|가십니다|갑니다|가겠|오십니다)|수거{_NEAR}{{0,25}}예약{_JOSA}{_DONE}{_NOT}"),
    "exchanges": re.compile(rf"교환(을|은|이|도)?(접수|신청)?{_JOSA}{_DONE}{_NOT}"),
    "addresses": re.compile(rf"배송지(변경|수정)?{_JOSA}(변경|수정)?{_DONE}{_NOT}|배송지{_NEAR}{{0,60}}((변경|수정){_JOSA}{_DONE}{_NOT}|바꿨|바꾸었|바꿔드렸)"),
    "tickets": re.compile(rf"(상담원|담당자)(에게|께)?((이관|전달|연결){_JOSA}{_DONE}{_NOT}|넘겼|넘겨드렸)"),
}
CORRECTED = re.compile(r"접수(된|한)?(환불|반품|취소|것|내역|건)(은|는|이|가)(아직)?(하나도)?없")      # 앱이 바로잡는 글(약속 6-4). 내 도우미의 글이 다르면 여기에 더한다


def claimed(shown: str) -> set[str]:
    """고객이 본 글이 '했다'고 말하는 표의 이름. 앱이 바로잡는 말을 붙였으면 환불은 세지 않는다."""
    text = compact(shown)
    found = {table for table, pattern in WORDS.items() if pattern.search(text)}
    return found - {"refunds"} if CORRECTED.search(text) else found
