"""내가 만든 조각이 교재의 조각과 같은지 본다(RAG 5장, 교재 제공). 다르면 교재의 벡터를 쓸 수 없다.

uv run python -m rag05.same_chunks
"""
import hashlib
import json
from pathlib import Path

from rag import index as rag_index
from rag.chunking import split_with
from rag.evidence import base_text

BOOK = Path(__file__).with_name("chunks-v1.json")   # 나누기 → 문서 → 임베딩할 글과 보여 줄 글의 지문


def prints(name: str) -> dict[str, str]:
    result = {}
    for doc in rag_index.docs_for("rag-v4"):
        chunks = split_with(name, doc.id, doc.title, base_text(doc, "clean-ref"))
        said = json.dumps([[c.embed_text, c.text] for c in chunks], ensure_ascii=False)
        result[doc.id] = f"{len(chunks)}:{hashlib.sha256(said.encode()).hexdigest()[:10]}"
    return result


def main() -> None:
    for name, book in json.loads(BOOK.read_text(encoding="utf-8")).items():
        mine = prints(name)
        other = [id for id in book if mine.get(id) != book[id]]
        count = sum(int(v.split(":")[0]) for v in mine.values())
        print(f"{name}: 조각 {count:,}개 · " + (f"❌ 교재와 다른 문서 {len(other)}개: {', '.join(other[:5])}" if other else "교재와 같다"))


if __name__ == "__main__":
    main()
