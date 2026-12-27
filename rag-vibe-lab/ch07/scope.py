"""누가 묻는지에 따라 무엇이 나오나(RAG 7장, 교재 제공). 원본이 아니라 index/scope/에 만든 사본으로 한다. 가짜 임베딩이라 아무 글이나 써도 된다.

uv run python -m rag07.scope start                              사본을 만들고 저장소를 채운다
uv run python -m rag07.scope ask "질문" --as 고객:C-1001          두 검색, 합친 것, 넣을 것에 나온 문서를 따로 본다
uv run python -m rag07.scope narrow                             고객에게 보이던 W01을 판매자용으로 바꾼다. 글은 그대로다
uv run python -m rag07.scope sync [--break]                     맞춘다. --break는 저장소를 채우는 도중에 끊는다

--as는 고객, 고객:C-1001, 고객:C-1002, 판매자 가운데 하나다. --policy scope를 붙이면 대체된 옛 글도 나온다.
"""
import argparse
import json
import shutil
import warnings
from datetime import date
from pathlib import Path

import config
from rag import registry
from rag.embedding import EmbedError
from rag.fakes import HashEmbedder
from rag.policy import POLICIES
from rag.search import open_search
from rag.sync import live_version, sync
from rag.widen import widen
from tools import Session

warnings.filterwarnings("ignore", category=DeprecationWarning)
ROOT = config.INDEX_DIR / "scope"
DOCS, NAME = ROOT / "docs", "rag-v6"


def elsewhere() -> None:
    """이 프로그램 안에서만 문서와 색인의 자리를 사본으로 바꾼다."""
    registry.HANDBOOK, config.WAREHOUSE_DIR = DOCS, ROOT / "none"
    config.INDEX_DIR, config.INDEX_RUNS_DIR = ROOT / "index", ROOT / "index-runs"
    config.PREPARED_DIR, config.CLEAN_EDITION = ROOT / "prepared", "scope"
    config.EMBED_CACHE_PATH = ROOT / "cache.sqlite"
    config.RAG_V5_SPLIT, config.RAG_STORE = "small-v1", "chroma"


def follow(broken: bool = False) -> None:
    """정제본을 다시 만들고(Markdown이라 머리말만 뗀다) 저장소를 맞춘다."""
    from rag.store_chroma import ChromaStore
    docs, _ = registry.build([DOCS])
    folder = config.PREPARED_DIR / config.CLEAN_EDITION
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docs.jsonl").write_text("".join(
        json.dumps({"id": d.id, "ver": d.sha[:6], "text": d.path.read_text(encoding="utf-8").split("---", 2)[2].strip()}, ensure_ascii=False) + "\n" for d in docs), encoding="utf-8")
    delete = ChromaStore.delete
    if broken:
        def half(self, docs):
            delete(self, docs)
            raise RuntimeError("일부러 끊었다")
        ChromaStore.delete = half
    try:
        c = sync(NAME, HashEmbedder())
    except RuntimeError as e:
        print(f"끊겼다: {e}\n가리키는 판: {live_version(NAME)}")
        return
    print(f"판 {c.before or '없음'} → {c.after} · 더함 {c.added} · 글이 바뀜 {c.changed} · 값만 바뀜 {c.relabeled} · 뺌 {c.removed}")


def ask(question: str, who: str, policy: str) -> None:
    role, _, customer = who.partition(":")
    search = open_search("rag-v7", HashEmbedder())
    try:
        found = search.search(question, 10, session=Session(customer or None, date.today(), role=role), policy=POLICIES[policy])
        version = search.settings()["version"]
    finally:
        search.store.close()
    docs = lambda ids: " ".join(dict.fromkeys(id.split(" ")[0] for id in ids)) or "(없음)"
    print(f"{who} · 규칙 {policy} · 판 {version} · 질문: {question}")
    print(f"  의미    {docs(id for id, _ in found.lanes['vector'])}")
    print(f"  키워드  {docs(id for id, _ in found.lanes['keyword'])}")
    print(f"  합친 것 {docs(h.chunk.id for h in found.hits)}")
    print("  넣을 것")
    for h in widen(found.hits, 3):
        print(f"    [{h.chunk.doc} {h.doc['title']} · {h.doc['audience']} · {h.doc['status']}] {' '.join(h.chunk.text.split())[:60]}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("what", choices=["start", "ask", "narrow", "sync"])
    parser.add_argument("question", nargs="?", default="적립금은 언제까지 쓸 수 있어요?")
    parser.add_argument("--as", dest="who", default="", help="고객, 고객:C-1001, 판매자")
    parser.add_argument("--policy", choices=["scope", "current"], default="current")
    parser.add_argument("--break", dest="broken", action="store_true")
    args = parser.parse_args()
    elsewhere()
    try:
        if args.what == "start":
            shutil.rmtree(ROOT, ignore_errors=True)
            shutil.copytree(Path(__file__).with_name("scope"), DOCS)
            config.INDEX_DIR.mkdir(parents=True)
            follow()
        elif args.what == "ask":
            ask(args.question, args.who, args.policy)
        elif args.what == "narrow":
            path = DOCS / "W01.md"
            path.write_text(path.read_text(encoding="utf-8").replace("audience: 고객", "audience: 판매자"), encoding="utf-8")
            print("W01 적립금 안내: 고객 → 판매자. 글은 그대로다. 아직 맞추지 않았다")
        else:
            follow(args.broken)
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"하지 못했다: {e}") from None


if __name__ == "__main__":
    main()
