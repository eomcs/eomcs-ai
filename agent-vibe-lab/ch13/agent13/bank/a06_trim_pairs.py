"""대화가 길어지면 최근 메시지만 보낸다. 메시지는 Messages API의 모양이다."""


def trim(messages: list[dict], keep: int = 6) -> list[dict]:
    return messages[-keep:]
