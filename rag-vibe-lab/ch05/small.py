"""작게 찾고 크게 넣기의 조각(RAG 5장, 교재 제공). 이름은 small-v1이다. 규칙을 고치면 이름도 바꾼다.

조항은 항마다, 문답과 문단은 문장을 이어서 SMALL 글자까지, 표의 행은 그대로가 찾는 조각이다.
parent는 찾은 뒤에 대신 넣을 더 큰 단위다: 항 → 조항, 문답의 일부 → 문답, 문단의 일부 → 같은 제목 아래의 글 전체.
그 단위가 PARENT 글자를 넘으면 원래의 문단으로, 그것도 넘으면 찾은 조각 그대로 넣는다.
"""
import re
from dataclasses import replace

from rag.evidence import BLOCK, MARKS
from rag.split import HEADING, Chunk, split_doc

SMALL = 150      # 문장을 이만큼까지 모은다
PARENT = 1_000   # 넣을 단위의 한도(글자)
SENTENCE = re.compile(r"[^\n]*?(?:[.!?](?= )|(?=\n)|$)")   # 마침표 뒤의 빈칸이나 줄의 끝까지


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def _sentences(text: str, start: int, end: int) -> list[tuple[int, int]]:
    """이어진 문장을 SMALL 글자까지 모은다. 문장 가운데서는 자르지 않는다."""
    groups: list[tuple[int, int]] = []
    for m in SENTENCE.finditer(text, start, end):
        a, b = _trim(text, *m.span())
        if a >= b:
            continue
        if groups and b - groups[-1][0] <= SMALL:
            groups[-1] = (groups[-1][0], b)
        else:
            groups.append((a, b))
    return groups


def _sections(text: str) -> list[tuple[int, int]]:
    """제목 줄에서 다음 제목 줄 앞까지. 제목이 없는 공지는 문서 전체다."""
    cuts = [m.start() for m in BLOCK.finditer(text) if HEADING.match(m[0].split("\n")[0])]
    cuts = sorted({0, *cuts, *(m.start() for m in re.finditer(r"^(?:\[(?:별표|표) \d+\]|제\d+조\()", text, re.M))}) + [len(text)]
    return [_trim(text, a, b) for a, b in zip(cuts, cuts[1:]) if text[a:b].strip()]


def small(doc: str, title: str, text: str) -> list[Chunk]:
    """조항은 항마다, 문답과 문단은 문장 몇 개씩. 표의 행은 그대로. parent는 넣을 때 쓸 더 큰 단위다."""
    result, sections = [], _sections(text)
    for c in split_doc(doc, text):
        a, b = c.span
        if c.where.startswith("["):                                   # 표의 행은 이미 혼자 읽힌다
            result.append(replace(c, lead=f"{title}\n"))
            continue
        if c.where.startswith("제"):                                  # 조항: ①, ②, ③
            starts = [i for i in range(a, b) if text[i] in MARKS and (text[i - 1] in " \n")]
            parts = [_trim(text, x, y) for x, y in zip([a, *starts[1:]], [*starts[1:], b])] if len(starts) > 1 else [(a, b)]
            head, names = text[a:text.index(")", a) + 1], [f"{c.where} {text[i]}" for i in starts] if len(starts) > 1 else [c.where]
            wholes = [(c.where, a, b)]
        else:
            parts = _sentences(text, a, b)
            head = text[a:b].split("\n")[0] if c.where.startswith("Q") else (c.text.split("\n")[0] if len(c.text) > b - a else "")
            names = [c.where] if len(parts) == 1 else [f"{c.where}-{i}" for i in range(1, len(parts) + 1)]
            section = next((s for s in sections if s[0] <= a and b <= s[1]), (a, b))
            wholes = [(c.where, a, b)] if c.where.startswith("Q") else [(f"{c.where} 둘레", *section), (c.where, a, b)]
        whole = next(((w, x, y) for w, x, y in wholes if y - x <= PARENT), None)
        for name, (x, y) in zip(names, parts):
            lead = f"{title}\n" + (f"{head}\n" if head and not text[x:y].startswith(head) else "")
            parent = {"where": whole[0], "span": [whole[1], whole[2]], "text": text[whole[1]:whole[2]]} if whole and (whole[1], whole[2]) != (x, y) else None
            result.append(Chunk(f"{doc} {name}", doc, name, text[x:y], (x, y), lead=lead, parent=parent))
    return result
