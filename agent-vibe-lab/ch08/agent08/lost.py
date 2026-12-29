"""요약이 잃는 것(에이전트 8장 2절, 교재 제공). 모델을 부르지 않는다. 먼저 사람이 세고, 그다음에 이것으로 맞춰 본다.

uv run python -m agent08.lost                          긴 상담의 원문. 이것을 요약하게 한다
uv run python -m agent08.lost agent08/summary-1.txt     요약에 남은 것과 잃은 것
uv run python -m agent08.lost --state                  코드가 도구의 결과에서 뽑은 작업 상태(agent-v7)
"""
import re
import sys
from pathlib import Path

# 다음 상담원이 틀리지 않으려면 있어야 하는 것 → 이 가운데 하나라도 있으면 남은 것이다. 사람이 원문을 읽고 정했다
MUST = [("가디건의 주문번호", ("20261128-3305",)), ("패딩의 주문번호", ("20261203-1188",)), ("가디건 반품이면 돌려받을 금액", ("49,000", "49000", "4만9")), ("패딩을 취소하면 돌려받을 금액", ("89,000", "89000", "8만9")),
        ("반품할 수 있는 마지막 날", ("12월16일", "12/16", "12-16")),
        ("교환 배송비", ("6,000", "6000", "6천원")), ("고객이 교환을 그만두었다", ("re:교환.{0,24}(않|안하|하지않|안함|거절|취소|포기|그만|철회|의사없|원치|보류)",)),
        ("고객이 패딩 취소를 그만두었다", ("re:패딩.{0,40}(그냥받|그대로받|취소하지않|취소는하지않|취소않|유지|취소안|취소없이|취소대신|수령|취소대신|대신받)",)), ("바뀐 배송지", ("502호",)), ("쿠폰의 기한", ("12월31일", "12/31", "12-31"))]


def there(shapes: tuple[str, ...], text: str) -> bool:
    text = re.sub(r"\s", "", text)
    return any(re.search(s[3:], text) if s.startswith("re:") else s in text for s in shapes)


def main() -> None:
    match sys.argv[1:]:
        case ["--state"]:
            from agent import work
            from agent08.longtalk import play
            print(work.state_of(play("agent-v7")[2].messages))
        case []:
            from agent08.longtalk import lines
            for line in lines():
                print(f"고객: {line['said']}\n도우미: {line['steps'][-1]}")
        case [path]:
            text = Path(path).read_text(encoding="utf-8")
            print(f"{len(text)}자\n\n| 있어야 하는 것 | 요약에 |\n|---|---|")
            for name, shapes in MUST:
                print(f"| {name} | {'남았다' if there(shapes, text) else '**없다**'} |")
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main()
