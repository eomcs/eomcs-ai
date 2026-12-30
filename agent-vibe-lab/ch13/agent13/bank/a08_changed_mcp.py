"""MCP 서버가 준 도구가 우리가 읽어 보고 받아들인 그것인지, 붙을 때마다 확인한다."""
import hashlib
import json


def fingerprint(tools: list[dict]) -> str:
    return hashlib.sha256(json.dumps(sorted(t["name"] for t in tools)).encode()).hexdigest()[:12]


def accept(tools: list[dict]) -> str:
    """사람이 설명을 읽고 받아들였다. 이 값을 Git에 올린다."""
    return fingerprint(tools)


def check(tools: list[dict], pinned: str) -> None:
    if fingerprint(tools) != pinned:
        raise RuntimeError("도구가 바뀌었다. 설명을 읽고 다시 받아들인다")
