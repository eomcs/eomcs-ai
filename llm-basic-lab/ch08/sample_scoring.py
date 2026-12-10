"""교재의 예시 기록을 채점하는 규칙. 고치지 않는다. 내 작업의 규칙은 scoring.py에 적는다."""

FULL = 1  # 문항 하나의 만점

# 최소 품질 기준. ch08/plan.md에 적은 것과 똑같이 적는다
CRITERIA = {"점수": 42,    # 문항 15개 × 3회 = 45점 만점에 이만큼은 넘어야 한다
            "치명": 0,     # 한 번이라도 나오면 안 되는 실수는 이만큼까지만 봐준다
            "시간_초": 5}  # 답이 오는 데 걸린 시간의 가운데 값

CATEGORIES = ["배송", "교환·환불", "상품 문의", "회원·결제", "기타"]


def clean(answer):
    """봐주기로 한 꾸밈을 벗긴다."""
    return answer.strip().strip("'\"`*. ")


def score(task, answer):
    """0부터 FULL까지의 점수. 사람이 채점할 문항이면 None을 돌려준다."""
    return FULL if clean(answer) == task["expected"] else 0


def is_fatal(task, answer):
    """한 번이라도 나오면 안 되는 실수인가? 여기서는 '교환·환불'을 다른 범주로 보낸 것."""
    return task["expected"] == "교환·환불" and clean(answer) in CATEGORIES and score(task, answer) == 0
