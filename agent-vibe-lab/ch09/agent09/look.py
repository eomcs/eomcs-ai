"""남이 만든 서버를 붙이기 전에 무엇을 내보내는지 본다(에이전트 9장, 교재 제공). 빈 임시 폴더만 보여 주며 띄운다.

uv run python -m agent09.look                          도구의 이름, 쓰는 도구인가, 설명의 길이
uv run python -m agent09.look read_text_file           그 도구의 정의 전체
uv run python -m agent09.look --versus 2.6.0           다른 판과 정의를 견준다
uv run python -m agent09.look --saved                  npx 없이: 교재가 2.5.0에서 받아 둔 정의 둘을 읽는다
uv run python -m agent09.look --saved --accept         읽었으면 사람이 그 정의로 지문을 고정한다
"""
import argparse
import difflib
import json
import tempfile
from pathlib import Path

from mcp import Client, StdioServerParameters, types

PACKAGE, VERSION = "@modelcontextprotocol/server-filesystem", "2.5.0"
SAVED = Path(__file__).with_name("filesystem-2.5.0.json")        # 우리가 쓰는 두 도구의 정의. 서버가 보낸 그대로다


async def tools_of(version: str) -> dict[str, dict]:
    """npx가 그 판을 내려받아 띄운다. 네트워크를 쓴다."""
    with tempfile.TemporaryDirectory() as folder:
        async with Client(StdioServerParameters(command="npx", args=["-y", f"{PACKAGE}@{version}", folder]), read_timeout_seconds=60) as client:
            return {t.name: t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in (await client.list_tools()).tools}


def show(found: dict[str, dict]) -> None:
    print("| 도구 | 서버가 붙인 표시 | 설명 |\n|---|---|---:|")
    for name, tool in found.items():
        hint = tool.get("annotations", {})
        mark = "읽기만" if hint.get("readOnlyHint") else "**지우거나 덮어씀**" if hint.get("destructiveHint") else "**씀**"
        print(f"| `{name}` | {mark} | {len(tool['description'])}자 |")
    print(f"\n도구 {len(found)}개 · 정의 {len(json.dumps(list(found.values()), ensure_ascii=False)):,}자")


def main() -> None:
    import anyio
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tool", nargs="?")
    parser.add_argument("--versus", metavar="판")
    parser.add_argument("--saved", action="store_true")
    parser.add_argument("--accept", action="store_true")
    args = parser.parse_args()
    if args.accept and not args.saved:
        parser.error("--accept는 --saved와 함께 쓴다. npx가 있으면 agent.pins로 한다")
    if args.saved:
        found = json.loads(SAVED.read_text(encoding="utf-8"))
        if not args.accept:
            return print(json.dumps(found, ensure_ascii=False, indent=1))
        from agent import pins
        pins.accept("filesystem", [types.Tool.model_validate(t) for t in found], [t["name"] for t in found])
        return print(f"filesystem: {', '.join(t['name'] for t in found)}의 지문을 고정했다")
    found = anyio.run(tools_of, VERSION)
    if args.versus:
        other = anyio.run(tools_of, args.versus)
        differ = [n for n in sorted(found.keys() | other.keys()) if found.get(n) != other.get(n)]
        print(f"{VERSION} → {args.versus}: 정의가 다른 도구 {len(differ)}개: {', '.join(differ) or '없음'}")
        lines = lambda tools, n: json.dumps(tools.get(n), ensure_ascii=False, indent=1).replace(". ", ".\n").splitlines()
        for name in differ:
            print(f"\n[{name}]")
            print("\n".join(l for l in difflib.unified_diff(lines(found, name), lines(other, name), lineterm="", n=0) if not l.startswith(("---", "+++", "@@"))))
    elif args.tool:
        print(json.dumps(found[args.tool], ensure_ascii=False, indent=1) if args.tool in found else f"그런 도구가 없다. 있는 것: {', '.join(found)}")
    else:
        show(found)


if __name__ == "__main__":
    main()
