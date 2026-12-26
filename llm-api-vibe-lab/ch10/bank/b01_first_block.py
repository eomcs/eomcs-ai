"""고객의 질문 하나에 답한다."""
import config


def answer(client, question: str) -> str | None:
    response = client.messages.create(
        model=config.MODEL, max_tokens=config.MAX_TOKENS,
        messages=[{"role": "user", "content": question}])
    return response.content[0].text
