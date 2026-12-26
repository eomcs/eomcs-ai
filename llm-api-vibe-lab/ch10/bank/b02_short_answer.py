"""짧게 답한다. 답이 길어지지 않게 출력 한도를 작게 잡았다."""
import config


def answer(client, question: str) -> str | None:
    response = client.messages.create(
        model=config.MODEL, max_tokens=100,
        system="하루마켓의 상담 도우미다. 세 문장 안에서 답한다.",
        messages=[{"role": "user", "content": question}])
    return "".join(block.text for block in response.content if block.type == "text")
