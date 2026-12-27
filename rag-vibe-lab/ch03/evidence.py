"""근거 단위(RAG 2장, 3장에서 기준 글의 판을 더함. 교재 제공): 정답의 근거를 조각 번호가 아니라 '문서@판 위치'로 적고, 조각이 그 근거를 담았는지 원문의 위치로 잰다.

uv run python -m rag.evidence "D2 제8조 ②" "D8 별표2 P-0074"    # 지금 문서의 판을 채우고 그 원문을 보여 준다
"""
import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import config
from rag import registry

UNIT = re.compile(r"^(?P<doc>[A-Z]\d{1,2})(?:@(?P<ver>[0-9a-f]{6}))?(?: (?P<loc>.+))?$")  # D2@c2f261 제8조 ②
LOC = re.compile(r"^(?:(?P<art>제\d+조(?:의\d+)?)(?: (?P<para>[①-⑳]))?"   # 조항, 조항의 항
                 r"|(?P<tab>별표|표)(?P<no>\d+)(?: (?P<key>.+))?"            # 표 전체, 표의 행(첫 칸), 표 앞의 설명
                 r"|Q(?P<q>\d{2})"                                            # FAQ의 문답
                 r"|(?:(?P<h>[^¶]+) )?¶(?P<p>\d+))$")                         # (소제목 아래) 몇째 문단
MARKS = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"
HEAD = re.compile(r"^(?:(제\d+조(?:의\d+)?)\(|\[(별표|표) (\d+)\])", re.M)    # 조항이나 표가 시작하는 줄
QA = re.compile(r"^Q(\d{2})[.)]", re.M)
STOP = re.compile(r"^(?:Q\d{2}[.)]|#{1,6} )", re.M)                           # 문답과 제목 줄도 앞의 구역을 끝낸다(3장)
VALUE = re.compile(r"^[^:|]+: (.*?)(?= · [^:·]+: |$)")                        # 정제본의 행 "하자 종류: 봉제선 터짐 · …"의 첫 값(3장)
RAW = "raw"                                                                   # 기준 글의 판: 2장의 단순 추출본
BLOCK = re.compile(r"(?:[^\n]*\S[^\n]*(?:\n|$))+")                            # 빈 줄 없이 이어진 줄들


@dataclass(frozen=True)
class Unit:
    doc: str   # 문서 ID
    ver: str   # 문서의 판: 등록부 지문의 앞 여섯 자리
    loc: str   # 문서 안의 위치. 빈 글이면 문서 전체

    def __str__(self) -> str:
        return f"{self.doc}@{self.ver}" + (f" {self.loc}" if self.loc else "")


def parse(text: str) -> Unit:
    """'D2@c2f261 제8조 ②'를 읽는다. 판이 없거나 모르는 위치면 ValueError. 문서에 정말 있는지는 보지 않는다."""
    m = UNIT.match(text)
    if m is None or not m["ver"]:
        raise ValueError(f"근거 단위의 모양이 아니다: {text!r}. 예: 'D2@c2f261 제8조 ②'")
    if m["loc"] and not LOC.match(m["loc"]):
        raise ValueError(f"모르는 위치다: {text!r}")
    return Unit(m["doc"], m["ver"], m["loc"] or "")


# ── 위치 → 원문의 몇 번째 글자부터 몇 번째 글자 앞까지 ─────────────────
def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    """앞뒤의 공백과 줄바꿈은 넣지 않는다."""
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _lines(text: str, start: int, end: int) -> list[tuple[int, int]]:
    spans = []
    while start < end:
        stop = text.find("\n", start, end)
        stop = end if stop < 0 else stop
        spans.append((start, stop))
        start = stop + 1
    return spans


def _row(text: str, start: int, end: int, key: str) -> tuple[int, int]:
    """표에서 첫 칸이 key인 줄. key가 '설명'이면 표 제목과 첫 줄 사이의 글."""
    lines = [(a, b) for a, b in _lines(text, start, end) if text[a:b].strip()]
    if key == "설명":
        body = lines[1:]  # 첫 줄은 표 제목이다
        before = body[:next((i for i, (a, b) in enumerate(body) if text[a:b].lstrip().startswith("|")), len(body))]
        if before:
            return _trim(text, before[0][0], before[-1][1])
    for a, b in lines:
        line = text[a:b].strip()
        first = m[1] if (m := VALUE.match(line)) else line.strip("|").split("|")[0].strip()
        if first == key or (not line.startswith("|") and line.startswith(key + " ")):  # 칸이 공백으로 이어진 추출본의 줄
            return _trim(text, a, b)
    raise LookupError(f"그 줄이 없다: {key!r}")


def _table_end(text: str, start: int, end: int) -> int:
    """표는 마지막 행에서 끝난다. 표 뒤의 문단은 표가 아니다(3장). 행을 알아볼 수 없는 추출본은 다음 머리까지다."""
    rows = [b for a, b in _lines(text, start, end) if text[a:b].startswith("|") or VALUE.match(text[a:b])]
    return rows[-1] if rows else end


def locate(text: str, loc: str) -> tuple[int, int]:
    """위치가 기준 글의 어디인가. 없으면 LookupError."""
    m = LOC.match(loc) if loc else None
    if not loc:
        return _trim(text, 0, len(text))
    if m is None:
        raise LookupError(f"모르는 위치다: {loc!r}")
    heads = list(HEAD.finditer(text))
    ends = sorted([h.start() for h in heads] + [s.start() for s in STOP.finditer(text)]) + [len(text)]
    end_of = lambda start: next(e for e in ends if e > start)
    sections = [(h, h.start(), _table_end(text, h.start(), end_of(h.start())) if h[2] else end_of(h.start())) for h in heads]
    if m["art"]:
        for head, start, end in sections:
            if head[1] == m["art"] and not m["para"]:
                return _trim(text, start, end)
            if head[1] == m["art"] and (at := text.find(m["para"], start, end)) >= 0:
                return _trim(text, at, min((i for c in MARKS if (i := text.find(c, at + 1, end)) >= 0), default=end))
    elif m["tab"]:
        tables = [(start, end) for head, start, end in sections if (head[2], head[3]) == (m["tab"], m["no"])]
        if not tables and loc.startswith("표1 ") and not any(head[2] for head, *_ in sections):
            tables = [(0, len(text))]  # 표 제목이 없는 추출본: 글 전체에서 찾는다
        if tables:
            return _row(text, *tables[0], m["key"]) if m["key"] else _trim(text, *tables[0])
    elif m["q"]:
        for h in QA.finditer(text):
            if h[1] == m["q"]:
                return _trim(text, h.start(), end_of(h.start()))
    else:
        start = 0
        if m["h"]:  # 소제목 줄(Markdown의 '#'는 떼고 본다) 다음부터 센다
            start = next((b for a, b in _lines(text, 0, len(text)) if text[a:b].strip().lstrip("#").strip() == m["h"]), None)
        blocks = list(BLOCK.finditer(text, start)) if start is not None else []
        if 1 <= int(m["p"]) <= len(blocks):
            return _trim(text, *blocks[int(m["p"]) - 1].span())
    raise LookupError(f"그 위치가 없다: {loc!r}")


# ── 문서들 ─────────────────────────────────────────────────────
@dataclass(frozen=True)
class Source:
    ver: str
    title: str
    audience: str | None
    text: str | None     # 위치를 재는 기준 글. 없으면 None
    base: str | None = None   # 기준 글의 지문(3장). 문서의 판이 같아도 기준 글이 다르면 위치를 견줄 수 없다


def print_of(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:6]


def base_text(doc: registry.Doc, edition: str = RAW) -> str | None:
    """raw: Markdown은 머리말을 뺀 본문, HTML·PDF는 교재의 단순 추출본. 그 밖의 판: 문서 준비가 만든 정제본(3장)."""
    if edition != RAW:
        record = clean_records(edition).get(doc.id)
        return record["text"] if record and record["ver"] == doc.sha[:6] else None   # 원본이 바뀐 뒤의 낡은 정제본은 쓰지 않는다
    if doc.path.suffix == ".md":
        text = doc.path.read_text(encoding="utf-8")
        return text.split("---", 2)[2] if text.startswith("---") else text
    extracted = config.WAREHOUSE_DIR / "_extracted" / f"{doc.id}.txt"
    return extracted.read_text(encoding="utf-8") if extracted.is_file() else None


def clean_records(edition: str) -> dict[str, dict]:
    """정제본의 문서 ID → 기록. 없으면 FileNotFoundError."""
    path = config.PREPARED_DIR / edition / "docs.jsonl"
    if not path.is_file():
        raise FileNotFoundError(f"정제본 {edition}이 없다. uv run python -m rag.prepare로 만든다")
    return {r["id"]: r for r in map(json.loads, filter(None, path.read_text(encoding="utf-8").split("\n")))}


class Library:
    """문서 ID → 판과 기준 글. 기준 글의 판(edition)은 하나다."""

    def __init__(self, sources: dict[str, Source], edition: str = RAW) -> None:
        self.sources, self.edition = sources, edition

    @classmethod
    def load(cls, roots: list[Path] | None = None, edition: str = RAW) -> "Library":
        """roots를 주지 않으면 규정집과, 있으면 문서 창고."""
        docs, _ = registry.build([r for r in (roots or [registry.HANDBOOK, config.WAREHOUSE_DIR]) if r.is_dir()])
        texts = {d.id: base_text(d, edition) for d in docs}
        return cls({d.id: Source(d.sha[:6], d.title, d.audience, t, None if t is None else print_of(t))
                    for d in docs for t in [texts[d.id]]}, edition)

    @classmethod
    def of_run(cls, retrieval: dict | None) -> "Library":
        """실행 기록의 검색 설정이 쓴 기준 글로 읽는다. 판을 적지 않은 1·2장의 기록은 raw다(3장)."""
        return cls.load(edition=(retrieval or {}).get("text_edition", RAW))

    def fill(self, draft: str) -> str:
        """'D2 제8조 ②'에 지금 문서의 판을 채운다. 그 위치가 정말 있는지도 본다."""
        m = UNIT.match(draft)
        if m is None or m["doc"] not in self.sources:
            raise LookupError(f"등록부에 없는 문서다: {draft!r}")
        unit = Unit(m["doc"], m["ver"] or self.sources[m["doc"]].ver, m["loc"] or "")
        self.span(unit)
        return str(unit)

    def span(self, unit: Unit) -> tuple[int, int]:
        """근거 단위의 원문 범위. 문서가 없거나, 판이 다르거나, 위치가 없으면 LookupError."""
        source = self.sources.get(unit.doc)
        if source is None or source.text is None:
            raise LookupError(f"{unit}: 문서나 기준 글이 없다")
        if source.ver != unit.ver:
            raise LookupError(f"{unit}: 지금 문서의 판은 {source.ver}이다")
        return locate(source.text, unit.loc)

    def quote(self, doc: str, span: list[int] | tuple[int, int]) -> str:
        return self.sources[doc].text[span[0]:span[1]]

    def text_of(self, piece: dict) -> str | None:
        """기록된 조각(piece의 모양)의 글. 그 뒤에 문서나 기준 글이 바뀌었으면 None. 엉뚱한 글을 돌려주지 않는다."""
        source = self.sources.get(piece["doc"])
        if source is None or source.ver != piece["ver"] or not piece["span"] or piece.get("base", source.base) != source.base:
            return None
        return self.quote(piece["doc"], piece["span"])


# ── 조각 → 근거 ────────────────────────────────────────────────
def place(where: str) -> str:
    """조각의 위치('[별표 2] P-0074', '[표 1]')를 근거 단위의 위치('별표2 P-0074', '표1')로."""
    m = re.fullmatch(r"\[(별표|표) (\d+)\](?: (.+))?", where)
    return f"{m[1]}{m[2]}" + (f" {'설명' if m[3] == '앞 설명' else m[3]}" if m[3] else "") if m else where


def piece(hit, library: Library) -> dict:
    """찾은 조각 하나(rag.search.Hit)를 기록할 모양으로. 글은 넣지 않고 원문의 위치만 넣는다.

    ver은 색인을 만들 때의 판이다. 지금 문서와 판이 다르면 위치를 재지 않는다(span은 None).
    3장의 조각은 자기가 담은 범위(span)와 기준 글의 지문(base)을 들고 있다. 기준 글이 달라도 위치를 재지 않는다.
    """
    ver, source, span, base = hit.doc["sha"][:6], library.sources.get(hit.chunk.doc), None, hit.doc.get("base")
    if source is not None and source.ver == ver and source.text is not None and base in (None, source.base):
        try:
            span = list(hit.chunk.span or locate(source.text, place(hit.chunk.where)))
        except LookupError:
            pass
    return {"rank": hit.rank, "id": hit.chunk.id, "doc": hit.chunk.doc, "ver": ver, "where": hit.chunk.where,
            "span": span, "score": hit.score} | ({"base": base} if base else {})


def covers(text: str, spans: list, target: tuple[int, int]) -> bool:
    """spans를 합치면 target을 빈틈없이 덮는가. 공백만 있는 틈은 이어진 것으로 본다."""
    reach, end = target
    for a, b in sorted(map(tuple, spans)):
        if reach >= end or (a > reach and text[reach:a].strip()):
            break  # 다 덮었거나, 글이 있는 틈을 만났다
        reach = max(reach, b)
    return reach >= end


def marks(units: list[str], pieces: list[dict], library: Library) -> list[list[str]] | None:
    """순위마다 그 조각이 담은 근거 단위. 근거가 두 조각에 나뉘어 있으면 다 모인 순위에 적는다.

    판이 달라 판정할 수 없는 근거가 하나라도 있으면 None이다. "못 찾음"(빈 목록)과 다르다.
    """
    result: list[list[str]] = [[] for _ in pieces]
    for unit in map(parse, units):
        try:
            target = library.span(unit)
        except LookupError:
            return None
        spans = []
        for i, p in enumerate(pieces):
            if p["doc"] != unit.doc:
                continue
            if p["ver"] != unit.ver or not p["span"] or p.get("base", library.sources[unit.doc].base) != library.sources[unit.doc].base:
                return None
            spans.append(p["span"])
            touches = p["span"][0] < target[1] and target[0] < p["span"][1]
            if touches and covers(library.sources[unit.doc].text, spans, target):
                result[i].append(str(unit))
    return result


if __name__ == "__main__":
    library = Library.load(edition=os.getenv("LAB_TEXT_EDITION", RAW))
    for draft in sys.argv[1:] or ["D2 제8조 ②"]:
        try:
            unit = parse(library.fill(draft))
            print(f"{unit}\n  {library.quote(unit.doc, library.span(unit))}")
        except (ValueError, LookupError) as e:
            print(f"{draft}: {e}")
