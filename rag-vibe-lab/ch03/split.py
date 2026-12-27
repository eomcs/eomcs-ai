"""문서를 조각으로 나눈다(RAG 1장의 split_text, 3장의 split_doc. 교재가 제공하는 분할 함수).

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
    span: tuple[int, int] | None = None   # 기준 글에서 이 조각이 온 범위(3장). 1장의 조각에는 없다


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


# ── RAG 3장: 규정집 밖의 문서까지. 문서가 이름을 붙여 둔 단위 하나가 조각 하나다 ───────────────
STRUCTURE = "structure-v1"
NAMED = re.compile(r"^(?:(?P<art>제\d+조(?:의\d+)?)\(|\[(?P<tab>(?:별표|표) \d+)\] ?(?P<title>.*)$|(?P<q>Q\d{2})[.)])", re.M)
HEADING = re.compile(r"^#{1,6} +(\S.*)$")


def split_doc(doc: str, text: str) -> list[Chunk]:
    """기준 글을 조항, 표의 행, 문답, 그 밖의 문단(¶n)으로 나눈다. 규정집에서는 split_text()와 같은 조각이 나온다.

    조각마다 기준 글의 범위(span)를 남긴다. 제목 줄(## …)은 조각이 아니라 바로 아래 문단들의 첫 줄로 붙는다.
    행을 알아볼 수 없는 표는 멈추지 않고 표 전체를 한 조각으로 둔다.
    """
    from rag.evidence import BLOCK, locate, place
    chunks: list[tuple[int, Chunk]] = []
    taken: list[tuple[int, int]] = []

    def add(where: str, said: str, span: tuple[int, int]) -> None:
        chunks.append((span[0], Chunk(f"{doc} {where}", doc, where, said, span)))

    for m in NAMED.finditer(text):
        where = m["art"] or m["q"] or f"[{m['tab']}]"
        span = locate(text, place(where))
        taken.append(span)
        lines = text[span[0]:span[1]].split("\n")
        rows = [line for line in lines[1:] if ": " in line and not line.startswith("|")] if m["tab"] else []
        if m["tab"] and any(line.startswith("|") for line in lines):              # Markdown 표: 1장과 같은 조각
            for c in _table(doc, m["tab"], m["title"], lines[1:]):
                add(c.where, c.text, locate(text, place(c.where)))
        elif rows:                                                                  # 정제본의 표: 행이 이미 "열: 값"이다
            at = span[0] + len(lines[0]) + 1
            for n, line in enumerate(lines[1:], start=1):
                key = re.split(r" · [^:·]+: ", line.split(": ", 1)[1], maxsplit=1)[0]
                add(f"[{m['tab']}] {key}", f"{lines[0]}\n{line}", (at, at + len(line)))
                at += len(line) + 1
        else:
            add(where, text[span[0]:span[1]], span)

    heading = ""
    for n, m in enumerate(BLOCK.finditer(text), start=1):
        start, end = m.start(), m.start() + len(m[0].rstrip())
        if any(a <= start < b for a, b in taken):
            heading = ""
        elif h := HEADING.match(text[start:end]):
            heading = h[1]
        else:
            end = min([end, *(a for a, _ in taken if start < a < end)])            # 문단 안에서 조항이나 표가 시작하면 거기까지다
            body = text[start:end].rstrip()
            add(f"¶{n}", f"{heading}\n{body}" if heading else body, (start, start + len(body)))
    return [c for _, c in sorted(chunks, key=lambda item: item[0])]
