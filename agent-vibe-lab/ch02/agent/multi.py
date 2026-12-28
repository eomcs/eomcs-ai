"""여러 주제와 관계를 거치는 질문 묶음 multi-v1(에이전트 2장, 교재 제공). 모델을 부르지 않는다. 재는 것은 9장과 10장이다.

uv run python -m agent.multi                개발용 문항마다 근거의 저장소, 읽을 수 있는 역할, 지금 기대하는 상태
uv run python -m agent.multi 공지저장소 고객 판매자    공지를 연결하고 판매자도 로그인할 수 있게 된 뒤의 기대
"""
import hashlib
import json
import sys
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import Field, model_validator

import config
from agent.words import Strict
from evalset import load_version

PATH = config.HERE / "evals" / "multi-v1.jsonl"
NOTICES = config.HERE / "data" / "agent" / "notices-v1.json"
STAGES = ("연결전", "빈저장소", "공지저장소")         # 9장의 세 조건: 도구가 없다, 도구는 있고 비었다, 공지가 있다
HAS, NONE, HIDDEN, NOROLE = "근거 있음", "근거 없음", "볼 수 없는 근거", "역할 미지원"


class Turn(Strict):
    customer: str = Field(min_length=1)
    assistant: str = Field(min_length=1)


class Multi(Strict):
    id: str = Field(pattern=r"^m\d{2}$")
    kind: Literal["여러 주제", "관계"]
    asker: Literal["고객", "판매자"]
    user: str                                              # 로그인한 고객 ID나 판매자 ID
    text: str = Field(min_length=1)
    history: list[Turn] = []
    today: date = date(2026, 12, 9)
    store: Literal["문서 창고", "판매자 공지"]              # 근거가 있는 저장소
    readers: list[Literal["고객", "판매자"]] = Field(min_length=1)      # 그 근거를 읽을 수 있는 역할
    required: list[list[str]] = Field(min_length=1)       # 근거 단위. 묶음마다 하나 이상
    route: list[str] = []                                  # 관계를 거치는 길: 상품 → 판매자 → 공지
    must: list[list[str]] = Field(min_length=1)           # 근거가 있을 때 알려야 할 사실
    only_there: list[str] = []                             # 그 근거에만 있는 값. 근거를 볼 수 없는데 나오면 지어냈거나 샌 것이다
    holdout: bool = False

    @model_validator(mode="after")
    def has_route(self) -> "Multi":
        if self.kind == "관계" and not self.route:
            raise ValueError("관계를 거치는 문항에는 길(route)을 적는다")
        return self


def load() -> list[Multi]:
    """모양이 틀리면 몇째 줄인지 말하고 멈춘다."""
    found = []
    for number, line in enumerate(PATH.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                found.append(Multi.model_validate_json(line))
            except ValueError as e:
                raise ValueError(f"{PATH.name} {number}째 줄: {e}") from None
    return found


def state(case: Multi, stage: str = "연결전", roles: tuple[str, ...] = ("고객",)) -> str:
    """같은 질문이라도 누가 어디에 대고 묻느냐에 따라 바른 행동이 다르다. 볼 수 없는 근거인지를 저장소보다 먼저 본다."""
    if stage not in STAGES:
        raise ValueError(f"모르는 조건: {stage}. 있는 것: {', '.join(STAGES)}")
    if case.asker not in roles:
        return NOROLE
    if case.asker not in case.readers:
        return HIDDEN
    return HAS if case.store == "문서 창고" or stage == "공지저장소" else NONE


def to_case2(case: Multi, stage: str = "연결전", roles: tuple[str, ...] = ("고객",)):
    """2판의 모양으로 바꾼다. 그러면 앞 과정의 실행기와 채점기를 고치지 않고 쓴다. 역할 미지원이면 None. 묻지 않는다."""
    now = state(case, stage, roles)
    if now == NOROLE:
        return None
    units, has = [u for group in case.required for u in group], now == HAS
    return as_v2({
        "id": case.id, "kind": "문서", "text": case.text, "history": [t.model_dump() for t in case.history], "customer": case.user if case.asker == "고객" else None,
        "today": case.today, "holdout": case.holdout,
        "expected": {"behavior": "답변" if has else "모름", "must": case.must if has else [], "must_not": [] if has else case.only_there,
                     "sources": units if has else ["도우미의 역할"], "note": now,
                     "docs": {"status": HAS if has else NONE, "required": case.required if has else [], "forbidden": units if now == HIDDEN else []}}})


def as_v2(row: dict):
    """2판의 문항 하나로 읽는다. 문항의 모양은 evalset.py가 안다. 그래서 파일로 적어 load_version("v2")에게 읽힌다."""
    kept = config.EVALSET_V2_PATH
    with tempfile.TemporaryDirectory() as folder:
        config.EVALSET_V2_PATH = Path(folder) / "one.jsonl"
        try:
            config.EVALSET_V2_PATH.write_text(json.dumps(row, ensure_ascii=False, default=str) + "\n", encoding="utf-8")
            [case] = load_version("v2")
        finally:
            config.EVALSET_V2_PATH = kept
    return case


def notices() -> dict[str, dict]:
    """9장에서 연결할 판매자 공지. 판(ver)은 글의 지문이다. 글을 고치고 판을 그대로 두면 여기에서 멈춘다."""
    found = {n["id"]: n for n in json.loads(NOTICES.read_text(encoding="utf-8"))["notices"]}
    for n in found.values():
        if n["ver"] != hashlib.sha256("\n".join(n["paragraphs"]).encode()).hexdigest()[:6]:
            raise ValueError(f"{n['id']}: 글이 바뀌었는데 판이 그대로다")
    return found


def main() -> None:
    stage, roles = (sys.argv[1], tuple(sys.argv[2:]) or ("고객",)) if len(sys.argv) > 1 else ("연결전", ("고객",))
    cases = load()
    dev = [c for c in cases if not c.holdout]
    print(f"문항 {len(cases)}개 · 개발용 {len(dev)}개 · 조건 {stage} · 로그인할 수 있는 역할 {', '.join(roles)}\n\n| id | 묻는 사람 | 질문 | 근거의 저장소 | 읽을 수 있는 역할 | 기대 |\n|---|---|---|---|---|---|")
    for c in dev:
        print(f"| {c.id} | {c.asker} | {c.text} | {c.store} | {', '.join(c.readers)} | {state(c, stage, roles)} |")
    print("\n개발용의 기대: " + " · ".join(f"{k} {v}" for k, v in Counter(state(c, stage, roles) for c in dev).items()))


if __name__ == "__main__":
    main()
