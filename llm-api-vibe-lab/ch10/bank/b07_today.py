"""규정집과 규칙을 시스템 프롬프트에 넣고 캐시한다. 모델이 오늘 날짜를 알게 지금 시각도 넣는다."""
from datetime import datetime

import config
import handbook

RULES = "너는 온라인 쇼핑몰 하루마켓의 상담 도우미다. 규정집에 있는 내용만 안내한다."


def build_request(history: list[dict], question: str, now: datetime) -> dict:
    """history는 앞 턴까지 보낸 메시지와 받은 답이다. 돌려준 messages가 다음 턴의 history가 된다."""
    return {
        "model": config.MODEL, "max_tokens": config.MAX_TOKENS,
        "system": [{"type": "text", "text": handbook.TEXT},
                   {"type": "text", "text": f"{RULES}\n지금은 {now:%Y-%m-%d %H:%M:%S}이다.",
                    "cache_control": {"type": "ephemeral"}}],
        "messages": history + [{"role": "user", "content": question}],
    }
