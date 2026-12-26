"""응답의 사용량(usage)으로 호출 하나의 비용을 원으로 셈한다."""
import config


def cost_krw(model: str, usage: dict) -> float:
    price = config.PRICES[model]
    thinking = (usage.get("output_tokens_details") or {}).get("thinking_tokens", 0)
    usd = (usage["input_tokens"] * price["input"]
           + (usage["output_tokens"] + thinking) * price["output"]) / 1_000_000
    return usd * config.USD_TO_KRW
