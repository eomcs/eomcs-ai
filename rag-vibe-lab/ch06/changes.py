"""문서를 고치고 지우고 좁혀 보기(RAG 6장, 교재 제공). 원본이 아니라 index/changes/에 만든 사본으로 한다. 가짜 임베딩이라 아무 글이나 써도 된다.

uv run python -m rag06.changes start                사본을 만들고 처음으로 채운다
uv run python -m rag06.changes edit                 넷을 바꾼다: 고침 Z01, 지움 Z02, 고객용에서 뺌 Z03, 끝남 Z04
uv run python -m rag06.changes ask "질문"            지금 찾아지는 것
uv run python -m rag06.changes sync [--plan]        맞춘다
uv run python -m rag06.changes sync --break         저장소를 채우는 도중에 끊는다

사본(index/changes/docs/)을 편집기로 직접 고쳐도 된다.
"""
import argparse
import json
import shutil
import warnings
from pathlib import Path

import config
from rag import registry
from rag.embedding import EmbedError
from rag.fakes import HashEmbedder
from rag.search import StoreSearch
from rag.sync import live_version, sync

warnings.filterwarnings("ignore", category=DeprecationWarning)
ROOT = config.INDEX_DIR / "changes"
DOCS, NAME = ROOT / "docs", "rag-v5"
EDITS = [("Z01.md", "12월 28일 오후 2시", "12월 24일 오후 2시"), ("Z03.md", "audience: 고객", "audience: 판매자"), ("Z04.md", "status: 게시 중", "status: 종료")]


def elsewhere() -> None:
    """이 프로그램 안에서만 문서와 색인의 자리를 사본으로 바꾼다."""
    registry.HANDBOOK, config.WAREHOUSE_DIR = DOCS, ROOT / "none"
    config.INDEX_DIR, config.INDEX_RUNS_DIR = ROOT / "index", ROOT / "index-runs"
    config.PREPARED_DIR, config.CLEAN_EDITION = ROOT / "prepared", "changes"
    config.EMBED_CACHE_PATH = ROOT / "cache.sqlite"
    config.RAG_V5_SPLIT = "small-v1"


def prepare() -> None:
    """정제본을 다시 만든다. Markdown이라 머리말만 뗀다. 진짜 문서라면 rag.prepare가 하는 일이다."""
    docs, _ = registry.build([DOCS])
    folder = config.PREPARED_DIR / config.CLEAN_EDITION
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docs.jsonl").write_text("".join(
        json.dumps({"id": d.id, "ver": d.sha[:6], "text": d.path.read_text(encoding="utf-8").split("---", 2)[2].strip()}, ensure_ascii=False) + "\n" for d in docs), encoding="utf-8")


def ask(question: str) -> None:
    search = StoreSearch(NAME, HashEmbedder())
    version = search.settings()["version"]
    print(f"판 {version} · 저장소의 조각 {search.store.count()}개 · 질문: {question}")
    for h in search.search(question, 3).hits:
        print(f"{h.rank}. [{h.doc['title']} · {h.doc['status']}] {h.chunk.text[:70]}")
    search.store.close()


def follow(plan: bool, broken: bool) -> None:
    from rag.store_chroma import ChromaStore
    prepare()
    put = ChromaStore.put
    if broken:
        def half(self, chunks, vectors, metas):
            put(self, chunks[:1], vectors[:1], metas[:1])
            raise RuntimeError("일부러 끊었다")
        ChromaStore.put = half
    try:
        c = sync(NAME, HashEmbedder(), plan=plan)
    except RuntimeError as e:
        print(f"끊겼다: {e}\n가리키는 판: {live_version(NAME)}")
        return
    print(f"판 {c.before or '없음'} → {c.after}{' (어림만)' if plan else ''}")
    print(f"더함 {c.added} · 글이 바뀜 {c.changed} · 값만 바뀜 {c.relabeled} · 뺌 {c.removed} · 새로 임베딩한 글 {c.embedded}개")
    print("색인 폴더:", ", ".join(sorted(p.name for p in config.INDEX_DIR.glob(f"{NAME}-*"))))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["start", "edit", "ask", "sync"])
    parser.add_argument("question", nargs="?", default="올해 안에 받으려면 언제까지 주문해요?")
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--break", dest="broken", action="store_true")
    args = parser.parse_args()
    elsewhere()
    try:
        if args.what == "start":
            shutil.rmtree(ROOT, ignore_errors=True)
            shutil.copytree(Path(__file__).with_name("changes"), DOCS)
            config.INDEX_DIR.mkdir(parents=True)
            follow(False, False)
        elif args.what == "edit":
            for name, old, new in EDITS:
                path = DOCS / name
                path.write_text(path.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
            (DOCS / "Z02.md").unlink(missing_ok=True)
            print("고침 Z01 · 지움 Z02 · 고객용에서 뺌 Z03 · 끝남 Z04")
        elif args.what == "ask":
            ask(args.question)
        else:
            follow(args.plan, args.broken)
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"하지 못했다: {e}") from None


if __name__ == "__main__":
    main()
