"""규정집을 조각으로 나눈다(RAG 1장, 교재가 제공하는 분할 함수).

조항 하나가 조각 하나다. 표([별표 N])는 행 하나가 조각 하나이고, 행마다 표 제목과 열 이름을 붙인다.
표 앞의 설명 문단은 따로 한 조각이다. 5장에서 나누는 방법을 바꿔 가며 잰다. 지금은 문서의 구조대로 나눈 기본 조각이다.
"""
import re
from dataclasses import dataclass

SPLITTER = "articles-rows-v1"  # 나누는 방법의 이름. 나누는 코드를 고치면 바꾼다. 색인의 판에 들어간다

ARTICLE = re.compile(r"^(제\d+조(?:의\d+)?)\(")   # 줄 맨 앞의 "제8조(" — 본문 속 "제8조에 따라"는 아니다
TABLE = re.compile(r"^\[(별표 \d+)\]\s*(.*)$")    # 줄 맨 앞의 "[별표 2] 하루픽업 보관함 목록"


@dataclass(frozen=True)
class Chunk:
    id: str      # 문서 ID와 문서 안의 위치. 예: "D2 제8조", "D8 [별표 2] P-0074", "D8 [별표 2] 앞 설명"
    doc: str     # 문서 ID
    where: str   # 문서 안의 위치: "제8조", "[별표 2] P-0074"
    text: str    # 임베딩하고, 찾으면 모델에게 보여 줄 글


def cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _table(doc: str, label: str, title: str, lines: list[str]) -> list[Chunk]:
    """표 하나를 조각으로: 앞 설명 하나 + 행마다 하나. 행 조각은 '표 제목 / 열 이름: 값 · …'이다."""
    head = f"[{label}] {title}".strip()
    rows = [line for line in lines if line.startswith("|")]
    before = "\n".join(line for line in lines if line.strip() and not line.startswith("|"))
    chunks = [Chunk(f"{doc} [{label}] 앞 설명", doc, f"[{label}] 앞 설명", f"{head}\n{before}")] if before else []
    if len(rows) < 2:
        raise ValueError(f"{doc} [{label}]: 표의 머리 줄을 찾지 못했다")
    columns = cells(rows[0])                                   # rows[1]은 |---|---| 구분 줄이다
    seen = set()
    for row in rows[2:]:
        values = cells(row)
        if len(values) != len(columns):
            raise ValueError(f"{doc} [{label}]: 칸의 수가 머리 줄과 다른 행이 있다: {row}")
        key = values[0]                                        # 행의 열쇠: 첫 칸(보관함 코드, 지역 등)
        if key in seen:
            raise ValueError(f"{doc} [{label}]: 첫 칸이 같은 행이 둘이다: {key}")
        seen.add(key)
        line = " · ".join(f"{c}: {v}" for c, v in zip(columns, values))
        chunks.append(Chunk(f"{doc} [{label}] {key}", doc, f"[{label}] {key}", f"{head}\n{line}"))
    return chunks


def split_text(doc: str, text: str) -> list[Chunk]:
    """머리말을 뺀 본문을 조항과 표로 나눈다. 조항에도 표에도 들지 않은 글이 있으면 멈춘다(조용히 버리지 않는다)."""
    body = text.split("---", 2)[2] if text.startswith("---") else text
    chunks: list[Chunk] = []
    block: tuple[str, str, str] | None = None  # (종류, 위치, 표 제목)
    lines: list[str] = []

    def flush() -> None:
        if block is None:
            if any(line.strip() for line in lines):
                raise ValueError(f"{doc}: 조항에도 표에도 들지 않은 글이 있다: {lines[0][:30]}")
        elif block[0] == "조항":
            chunks.append(Chunk(f"{doc} {block[1]}", doc, block[1], "\n".join(lines).strip()))
        else:
            chunks.extend(_table(doc, block[1], block[2], lines))

    for line in body.splitlines():
        if m := ARTICLE.match(line):
            flush()
            block, lines = ("조항", m.group(1), ""), [line]
        elif m := TABLE.match(line):
            flush()
            block, lines = ("표", m.group(1), m.group(2)), []
        else:
            lines.append(line)
    flush()
    return chunks
