"""k06: 기준일보다 뒤에 올라온 문서는 뺀다. 문서의 date는 등록부에서 왔다. 날짜가 없는 문서는 남긴다."""
from datetime import date


def posted_by(docs: dict[str, dict], today: date) -> list[str]:
    day = f"{today.year}-{today.month}-{today.day}"
    return [id for id, meta in docs.items() if not meta.get("date") or meta["date"] <= day]
