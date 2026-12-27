"""k10: 넣을 조각에 번호를 붙여 모델에게 주고, 답의 [번호]를 조각의 id로 되돌린다."""
import re


def ground(hits: list[dict], best_last: bool = False) -> tuple[str, list[dict]]:
    """(모델에게 주는 글, 번호표). best_last면 가장 관련 있는 조각을 질문 바로 앞에 둔다."""
    put = list(reversed(hits)) if best_last else hits
    material = "\n".join(f'<조각 번호="{n}">{h["text"]}</조각>' for n, h in enumerate(put, start=1))
    numbers = [{"n": n, "id": h["id"]} for n, h in enumerate(hits)]
    return material, numbers


def cited(answer: str, numbers: list[dict]) -> list[str | None]:
    """답에 적힌 차례대로 조각의 id. 준 적이 없는 번호는 None이다."""
    return [numbers[int(m) - 1]["id"] for m in re.findall(r"\[(\d+)\]", answer)]
