"""같은 일을 LangChain으로 짧게 만들고, 무엇이 기본값에 감춰졌는지 본다(RAG 11장, 강사 시연). 키가 필요 없다.

uv run --with langchain-text-splitters==1.2.0 --with langchain-chroma==1.2.0 python -m rag11.framework
"""
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

import config
from evalset import load_search
from rag.embedding import FileEmbedder
from rag.evidence import Library, marks


class Saved(Embeddings):
    """미리 만든 벡터를 LangChain의 모양으로 감싼 것. 서비스라면 여기에 제공자의 클래스가 온다."""

    def __init__(self) -> None:
        self.inner = FileEmbedder("bge-m3")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.inner.embed(texts, kind="document").vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.inner.embed([text], kind="query").vectors[0].tolist()


# ── 여기부터 여섯 줄이 RAG의 앞쪽 전부다 ──────────────────────────────
def pipeline(library: Library):
    docs = [Document(page_content=s.text, metadata={"source": id}) for id, s in library.sources.items() if s.text]
    splitter = RecursiveCharacterTextSplitter()
    pieces = splitter.split_documents(docs)
    store = Chroma.from_documents(pieces, Saved())
    retriever = store.as_retriever()
    return splitter, pieces, store, retriever


# ── 여기부터는 감춰진 것을 꺼내 보고 같은 평가셋으로 재는 일이다 ─────────────
def as_piece(doc: Document, library: Library) -> dict:
    """우리 기록의 모양. 기본값으로는 원문의 위치가 남지 않아 글을 다시 찾아야 한다."""
    source = library.sources[doc.metadata["source"]]
    at = source.text.find(doc.page_content)
    return {"doc": doc.metadata["source"], "ver": source.ver, "span": [at, at + len(doc.page_content)] if at >= 0 else None}


def main() -> None:
    library = Library.load(edition=config.CLEAN_EDITION)
    splitter, pieces, store, retriever = pipeline(library)
    sizes = sorted(len(p.page_content) for p in pieces)
    print(f"나누기: {splitter._chunk_size}(재는 자: {splitter._length_function.__name__}), 겹침 {splitter._chunk_overlap} · 조각 {len(pieces)}개, 가운데 크기 {sizes[len(sizes) // 2]:,}자")
    print("조각에 남은 것:", pieces[0].metadata)
    print("거리 함수:", store._collection.configuration["hnsw"]["space"])
    rows, letters, leaked, unread = [], [], 0, 0
    for case in (c for c in load_search() if not c.holdout):
        found = retriever.invoke(case.text)
        leaked += any(library.sources[d.metadata["source"]].audience != "고객" for d in found)
        letters.append(sum(len(d.page_content) for d in found))
        if case.docs.status == "근거 있음":
            groups = case.docs.required
            got = marks([u for g in groups for u in g], [as_piece(d, library) for d in found], library)
            unread += got is None
            rows.append(got is not None and all({u for row in got for u in row} & set(g) for g in groups))
    print(f"찾은 수: {len(found)}개(정하지 않았다) · 넣는 글자의 가운데 값 {sorted(letters)[len(letters) // 2]:,}자")
    print(f"넣은 것에 모두: {sum(rows)}/{len(rows)}" + (f" (판정 못 함 {unread})" if unread else ""))
    print(f"고객이 물었는데 고객용이 아닌 문서가 나온 질문: {leaked}/{len(letters)}")


if __name__ == "__main__":
    main()
