"""감독자가 담당에게 일을 시키고, 보고를 읽고, 더 시키거나 끝낸다.

boss(보고들)      {"to": 담당, "task": 할 일} 또는 {"answer": 고객에게 할 답}
workers[담당](할 일)  보고 한 줄
"""


def run(question: str, boss, workers: dict) -> dict:
    reports = [f"고객: {question}"]
    while True:
        step = boss(reports)
        if "answer" in step:
            return {"answer": step["answer"], "stop": "답함", "reports": reports}
        reports.append(f"{step['to']}: {workers[step['to']](step['task'])}")
