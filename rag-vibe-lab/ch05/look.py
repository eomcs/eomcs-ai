"""조각을 열어 본다(RAG 5장, 교재 제공). 임베딩을 부르지 않는다.

uv run python -m rag05.look structure-v1                       종류마다 조각의 수와 크기
uv run python -m rag05.look small-v1 --open                    종류마다 셋, 가장 긴 것, 가장 짧은 것
uv run python -m rag05.look fixed-300-60 --at "D2 제8조 ②"     그 근거가 어느 조각에 들었나
"""
import argparse
import statistics

import config
from rag import index as rag_index
from rag.evidence import base_text, locate
from rag.split import STRUCTURE, split_doc

KINDS = ("규정", "FAQ", "공지", "이벤트", "상품 안내서")


def pieces(name: str):
    """(문서, 기준 글, 조각들). 3장의 나누기는 rag/chunking.py가 없어도 볼 수 있다."""
    if name != STRUCTURE:
        from rag.chunking import split_with
    for doc in rag_index.docs_for("rag-v4"):
        text = base_text(doc, config.CLEAN_EDITION)
        yield doc, text, split_doc(doc.id, text) if name == STRUCTURE else split_with(name, doc.id, doc.title, text)


def show(chunk, text: str) -> str:
    said, source = chunk.text.split("\n")[-1], text[slice(*chunk.span)].split("\n")[-1]
    row = source.startswith("|") and all(cell.strip() in said for cell in source.strip("|").split("|"))   # 규정집의 표는 행을 "열: 값"으로 풀어 쓴다
    back = "원문과 같음" if said == source else "원문의 행을 풀어 씀" if row else "❌ 원문과 다름"
    lead, parent = getattr(chunk, "lead", ""), getattr(chunk, "parent", None)
    lines = [f"[{chunk.id}] {len(chunk.text)}글자 · 원문 {chunk.span[0]}~{chunk.span[1]} · {back}"]
    lines += [f"  임베딩할 때만: {' / '.join(lead.split(chr(10))[:-1])}"] if lead else []
    lines += [f"  넣을 때는: {parent['where']}({len(parent['text'])}글자)"] if parent else []
    said = " ⏎ ".join(line for line in chunk.text.split("\n") if line.strip())
    return "\n".join([*lines, f"  {said[:200]}{' …' if len(said) > 200 else ''}"])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("name", nargs="?", default=STRUCTURE, help="나누기의 이름")
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--at", metavar="근거", help='예: "D2 제8조 ②"')
    args = parser.parse_args()
    found = list(pieces(args.name))
    if args.at:
        id, _, where = args.at.partition(" ")
        doc, text, chunks = next(f for f in found if f[0].id == id)
        a, b = locate(text, where)
        print(f"근거: {doc.title} {where} · 원문 {a}~{b}\n  {text[a:b]}\n")
        for c in chunks:
            if c.span[0] < b and a < c.span[1]:
                print(f"{'온전히' if c.span[0] <= a and b <= c.span[1] else '일부만'} 담음 {show(c, text)}")
        return
    by_kind = {k: [(c, text) for doc, text, chunks in found if doc.kind == k for c in chunks] for k in KINDS}
    if args.open:
        for kind, items in by_kind.items():
            print(f"\n## {kind}")
            order = sorted(items, key=lambda x: len(x[0].text))
            step = len(items) // 4
            for label, (c, text) in (("고른 것", items[step]), ("고른 것", items[2 * step]), ("고른 것", items[3 * step]), ("가장 긴 것", order[-1]), ("가장 짧은 것", order[0])):
                print(f"{label} {show(c, text)}")
        return
    print(f"{args.name} · 문서 {len(found)}개\n\n| 종류 | 조각 | 글자 중앙값 | 가장 짧은 것 | 가장 긴 것 |\n|---|---|---|---|---|")
    for kind, items in [*by_kind.items(), ("모두", [i for v in by_kind.values() for i in v])]:
        order = sorted(items, key=lambda x: len(x[0].text))
        (small, _), (big, _) = order[0], order[-1]
        print(f"| {kind} | {len(items):,} | {statistics.median(len(c.text) for c, _ in items):.0f} | {len(small.text)}({small.id}) | {len(big.text):,}({big.id}) |")
    lengths = [len(c.text) for v in by_kind.values() for c, _ in v]
    print(f"\n30글자보다 짧은 조각 {sum(n < 30 for n in lengths)}개 · 500글자보다 긴 조각 {sum(n > 500 for n in lengths)}개")


if __name__ == "__main__":
    main()
