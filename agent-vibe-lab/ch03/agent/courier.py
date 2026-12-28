"""가짜 택배사(에이전트 3장, 교재 제공). 진짜 택배사의 API 자리다. 각본대로 답하거나, 답하지 않거나, 실패한다."""
import json
from dataclasses import dataclass, field

import config

PATH = config.HERE / "data" / "agent" / "courier-v1.json"
SECONDS = 3.0       # 기다리는 시간. 진짜 택배사라면 이만큼 지나 끊는다


class CourierError(Exception):
    """택배사에서 답을 받지 못했다. 짐이 어디 있는지 모른다는 뜻이지, 없다는 뜻이 아니다."""


@dataclass
class Courier:
    """script는 정상, 응답 없음, 고장 가운데 하나다. 물은 송장번호를 asked에 남긴다."""

    script: str = "정상"
    asked: list[str] = field(default_factory=list)

    def track(self, tracking_no: str) -> dict:
        """{"place": 지금 있는 곳, "seen_at": 확인된 시각}. 기다리는 흉내는 내지 않고 곧바로 끝난다."""
        self.asked.append(tracking_no)
        if self.script == "응답 없음":
            raise CourierError(f"{SECONDS:g}초 동안 답이 없었다")
        if self.script == "고장":
            raise CourierError("HTTP 503")
        places = json.loads(PATH.read_text(encoding="utf-8"))
        if tracking_no not in places:
            raise CourierError("모르는 송장번호")
        return places[tracking_no]
