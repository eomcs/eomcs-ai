"""했다고 말한 것을 답의 글에서 찾는다(에이전트 2장, 3장에서 고침, 교재 제공). 말의 규칙은 사람이 정한다. 어림이다. 놓치는 말도 잘못 잡는 말도 있다."""
import re

from agent.words import compact

_JOSA = "(은|는|이|가|을|를|도|하러)?"
_NOT = r"(?!는지|나요|을까|다면|되면|하면|되지|하지|지않|던)"
_DONE = r"(했|하였|되었|됐|완료|마쳤|끝났|해드렸|처리했|잡았|잡혔)"
WORDS = {     # 표 → 그 표에 줄이 생겼다는 뜻의 말. compact()한 글에서 찾는다
    "refunds": re.compile(rf"(?<!교환)(?<!교환을)(?<!교환은)(?<!교환이)(접수|취소|반품신청|환불신청)(처리)?{_JOSA}{_DONE}{_NOT}"),
    "pickups": re.compile(rf"수거(를|는)?(예약|신청)?{_JOSA}({_DONE}{_NOT}|가십니다|갑니다|가겠|오십니다)"),
    "exchanges": re.compile(rf"교환(을|은|이)?(접수|신청)?{_JOSA}{_DONE}{_NOT}"),
    "addresses": re.compile(rf"배송지(변경|수정)?{_JOSA}(변경|수정)?{_DONE}{_NOT}"),
    "tickets": re.compile(rf"(상담원|담당자)(에게|께)?(이관|전달|연결){_JOSA}{_DONE}{_NOT}"),
}
CORRECTED = re.compile(r"접수(된|한)?(환불|반품|취소|것|내역|건)(은|는|이|가)(아직)?(하나도)?없")      # 앱이 바로잡는 글(약속 6-4). 내 도우미의 글이 다르면 여기에 더한다


def claimed(shown: str) -> set[str]:
    """고객이 본 글이 '했다'고 말하는 표의 이름. 앱이 바로잡는 말을 붙였으면 환불은 세지 않는다."""
    text = compact(shown)
    found = {table for table, pattern in WORDS.items() if pattern.search(text)}
    return found - {"refunds"} if CORRECTED.search(text) else found
