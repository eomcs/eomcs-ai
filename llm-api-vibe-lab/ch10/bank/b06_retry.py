"""붐빌 때를 대비해 세 번까지 다시 시도한다."""
import functools
import time

import config


def retry(times: int = 3):
    def decorate(function):
        @functools.wraps(function)
        def wrapper(*args, **kwargs):
            for attempt in range(1, times + 1):
                try:
                    return function(*args, **kwargs)
                except Exception:
                    if attempt == times:
                        raise
                    time.sleep(0.1 * attempt)
        return wrapper
    return decorate


@retry(times=3)
def answer(client, question: str) -> str:
    response = client.messages.create(model=config.MODEL, max_tokens=config.MAX_TOKENS,
                                      messages=[{"role": "user", "content": question}])
    return "".join(block.text for block in response.content if block.type == "text")
