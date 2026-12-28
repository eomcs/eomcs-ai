"""가짜 택배사(에이전트 3장, 4장, 7장에서 고침, 교재 제공). 진짜 택배사의 API 자리다. 각본대로 답하거나, 답하지 않거나, 실패한다."""
import json
from dataclasses import dataclass, field
from pathlib import Path

import config

PATH = config.HERE / "data" / "agent" / "courier-v1.json"
SECONDS = 3.0       # 기다리는 시간. 진짜 택배사라면 이만큼 지나 끊는다
SCRIPTS = ("정상", "응답 없음", "고장")
BOOKINGS = ("정상", "요청 유실", "답만 유실", "접수됨이라 하고 없음", "늦게 반영")


class CourierError(Exception):
    """택배사에서 답을 받지 못했다. 모른다는 뜻이지, 없다거나 안 되었다는 뜻이 아니다."""


@dataclass
class Courier:
    """script는 택배사 전체의 상태(SCRIPTS), booking은 예약만의 각본(BOOKINGS)이다.

    asked는 물은 송장번호, sent는 예약해 달라고 보낸 것 모두, bookings는 택배사에 실제로 남은 예약이다.
    보낸 것과 남은 것은 다를 수 있다. 같은 번호(ref)로 두 번 보내면 두 건이 남는다. 이 택배사는 되풀이를 걸러 주지 않는다.
    ledger를 주면 택배사가 받은 것을 그 파일에 적는다. 우리 프로세스가 꺼져도 택배사의 예약은 남는다(7장).
    """

    script: str = "정상"
    asked: list[str] = field(default_factory=list)
    booking: str = "정상"
    sent: list[dict] = field(default_factory=list)
    bookings: list[dict] = field(default_factory=list)
    late: int = 0                       # 늦게 반영될 때, 아직 보이지 않는 조회가 몇 번 남았는가
    ledger: Path | None = None

    def __post_init__(self) -> None:
        if self.script not in SCRIPTS or self.booking not in BOOKINGS:
            raise ValueError(f"모르는 각본: {self.script}, {self.booking}")
        if self.ledger and Path(self.ledger).exists():
            kept = json.loads(Path(self.ledger).read_text(encoding="utf-8"))
            self.sent, self.bookings = kept["sent"], kept["bookings"]

    def _up(self) -> None:
        if self.script == "응답 없음":
            raise CourierError(f"{SECONDS:g}초 동안 답이 없었다")
        if self.script == "고장":
            raise CourierError("HTTP 503")

    def track(self, tracking_no: str) -> dict:
        """{"place": 지금 있는 곳, "seen_at": 확인된 시각}. 기다리는 흉내는 내지 않고 곧바로 끝난다."""
        self.asked.append(tracking_no)
        self._up()
        places = json.loads(PATH.read_text(encoding="utf-8"))
        if tracking_no not in places:
            raise CourierError("모르는 송장번호")
        return places[tracking_no]

    # ── 수거 예약(4장) ──
    def book(self, ref: str, order_id: str, day: str, slot: str) -> dict:
        """수거를 예약해 달라고 보낸다. {"status": "접수됨"}이거나 CourierError다. ref는 우리가 붙이는 번호다."""
        self._up()
        one = {"ref": ref, "order_id": order_id, "day": day, "slot": slot}
        self.sent.append(one)
        if self.booking in ("정상", "답만 유실", "늦게 반영"):
            self.bookings.append(one)
        if self.ledger:
            Path(self.ledger).write_text(json.dumps({"sent": self.sent, "bookings": self.bookings}, ensure_ascii=False), encoding="utf-8")
        if self.booking in ("요청 유실", "답만 유실"):
            raise CourierError(f"{SECONDS:g}초 동안 답이 없었다")
        self.late = 1 if self.booking == "늦게 반영" else 0
        return {"status": "접수됨"}

    def find(self, ref: str) -> dict | None:
        """그 번호로 남은 예약. 없으면 None. 읽기만 하므로 몇 번을 물어도 된다."""
        self._up()
        if self.late:
            self.late -= 1
            return None
        return next((dict(b) for b in self.bookings if b["ref"] == ref), None)
