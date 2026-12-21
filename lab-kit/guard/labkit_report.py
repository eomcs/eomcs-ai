"""pytest 플러그인: 테스트마다 어떻게 끝났는지를 파일로 남긴다. 화면의 글이 아니라 이 파일로 판정한다."""
import json
import os

_results: dict[str, str] = {}
_collected: dict[str, bool] = {}  # 찾은 테스트 → live 표시가 있는가
_RANK = {"passed": 0, "skipped": 1, "failed": 2}


def _keep(nodeid: str, outcome: str) -> None:
    if _RANK[outcome] >= _RANK.get(_results.get(nodeid, "passed"), 0):
        _results[nodeid] = outcome


def pytest_runtest_logreport(report) -> None:
    outcome = report.outcome
    if hasattr(report, "wasxfail"):  # 실패를 예상한다고 표시한 테스트는 확인한 것으로 치지 않는다
        outcome = "skipped"
    _keep(report.nodeid, outcome)


def pytest_collectreport(report) -> None:
    if report.outcome != "passed":  # 불러오지 못했거나, 파일을 통째로 건너뛰었다
        _keep(report.nodeid or "(전체)", report.outcome)


def pytest_itemcollected(item) -> None:
    _collected[item.nodeid] = item.get_closest_marker("live") is not None


def pytest_sessionfinish(session, exitstatus) -> None:
    if path := os.environ.get("LABKIT_REPORT"):
        with open(path, "w", encoding="utf-8") as f:
            left_out = [n for n, live in _collected.items() if not live and n not in _results]  # 설정이나 코드가 뺐다
            json.dump({"exit": int(exitstatus), "results": _results, "left_out": left_out}, f, ensure_ascii=False)
