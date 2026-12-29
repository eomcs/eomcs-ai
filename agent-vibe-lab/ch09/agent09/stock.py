"""판매자 공지 저장소를 만든다(에이전트 9장, 교재 제공). 실제로는 공지를 관리하는 팀의 일이다. 두 번 해도 같다.

uv run python -m agent09.stock           data/notices/empty(빈 저장소)와 data/notices/v1(공지 다섯)
"""
import json

import config
from agent.multi import notices


def main() -> None:
    root = config.HERE / "data" / "notices"
    for store in ("empty", "v1"):
        for audience in ("고객", "판매자"):
            (root / store / audience).mkdir(parents=True, exist_ok=True)
    for id, notice in notices().items():                          # 글과 판(지문)이 맞는지 여기에서 확인된다
        path = root / "v1" / notice["audience"] / f"{id}.json"
        path.write_text(json.dumps(notice, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(path.relative_to(config.HERE), "·", notice["seller_name"], "·", notice["title"])


if __name__ == "__main__":
    main()
