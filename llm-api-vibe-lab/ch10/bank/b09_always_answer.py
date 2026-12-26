"""무슨 일이 있어도 고객에게 무언가를 보여 준다."""
import config

SYSTEM = "너는 하루마켓의 상담 도우미다. 고객의 이름은 {name}이다. 이름을 불러 인사한 뒤 답한다."
BUSY = "지금은 답이 늦어지고 있습니다. 잠시 뒤에 다시 질문해 주세요."


def answer(client, question: str, customer: dict) -> str:
    try:
        response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                          system=SYSTEM.format(name=customer["name"]),
                                          messages=[{"role": "user", "content": question}])
        return "".join(block.text for block in response.content if block.type == "text")
    except Exception:
        return BUSY
