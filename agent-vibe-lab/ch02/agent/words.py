"""교재의 파일이 함께 쓰는 작은 도구(에이전트 2장, 교재 제공). 학습자가 만든 evalset.py, grading.py의 안쪽 이름에 기대지 않으려고 따로 둔다.

말을 찾는 규칙은 첫 과정의 채점과 같다(약속 4-3).
"""
import re

from pydantic import BaseModel, ConfigDict


class Strict(BaseModel):
    """모르는 칸(오타)은 오류다. 읽은 뒤에는 고칠 수 없다."""

    model_config = ConfigDict(extra="forbid", validate_default=True, frozen=True)


def compact(text: str) -> str:
    """공백을 모두 지우고, 숫자 사이의 쉼표를 지운다. '3,900 원'과 '3900원'을 같게 본다."""
    return re.sub(r"(?<=\d),(?=\d)", "", re.sub(r"\s+", "", text))


def has_key(word: str, text: str) -> bool:
    """compact()한 text에 말이 있는가. 숫자로 시작하는 말은 바로 앞에 숫자나 소수점이 붙으면 다른 숫자다. 're:'로 시작하면 정규식이다."""
    if word.startswith("re:"):
        return re.search(word[3:], text) is not None
    key = compact(word)
    return re.search((r"(?<!\d)(?<!\d\.)" if key[:1].isdigit() else "") + re.escape(key), text) is not None


def check_words(words: list[str]) -> None:
    """찾을 말이 비었거나 정규식이 틀렸으면 ValueError."""
    for word in words:
        if not word.removeprefix("re:").strip():
            raise ValueError("빈 말이 있다")
        if word.startswith("re:"):
            try:
                re.compile(word[3:])
            except re.error as e:
                raise ValueError(f"정규식이 틀렸다: {word} ({e})") from None
