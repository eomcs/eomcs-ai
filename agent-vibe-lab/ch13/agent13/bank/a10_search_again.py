"""찾은 것이 모자라면 질문을 고쳐 다시 찾는다.

search(질문)          조각의 목록. 조각은 {"id", "text"}
enough(물음, 조각들)   답하기에 충분한가(작은 모델이 판정한다)
rewrite(물음, 질문들)  다시 찾을 질문(작은 모델이 고친다)
"""


def seek(question: str, search, enough, rewrite) -> dict:
    asked, found = [question], search(question)
    while not enough(question, found):
        asked.append(rewrite(question, asked))
        found += search(asked[-1])
    return {"found": found, "asked": asked, "stop": "충분하다"}
