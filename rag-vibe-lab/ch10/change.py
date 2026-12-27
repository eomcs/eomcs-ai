"""새 공지가 올라오고 규정이 고쳐진 뒤(RAG 10장, 교재 제공). index/change10/의 사본에서만 한다. 원본 문서, 색인, 평가셋은 그대로다.

uv run python -m rag10.change                차례로 셋: 지금 → 공지 Z01을 올림 → 규정 D2도 고침. 단계마다 색인을 맞추고 검색 평가셋을 돌린다. 1분쯤 걸린다
uv run python -m rag10.change --show s019    그 질문에서 단계마다 넣을 것
uv run python -m rag10.change --answers      단계마다 받아 둔 답(두 질문 × 두 번. 교재가 Claude Code의 Haiku로 받았다)

Z01은 지어낸 공지다: 12월 7일 신청부터 단순 변심 반품 배송비 3,000원 → 3,500원, 교환 왕복 6,000원 → 7,000원.
"""
import argparse
import json
import shutil
import warnings
from datetime import date
from pathlib import Path

import config
from evalset import load_search
from rag import index as rag_index
from rag import registry
from rag.authority import pick
from rag.cache import CachedEmbedder
from rag.embedding import EmbedError, Embedder
from rag.evidence import Library, marks, piece
from rag.policy import POLICIES
from rag.search import SearchStopped, open_search
from rag.sync import sync
from tools import Session

warnings.filterwarnings("ignore", category=DeprecationWarning)
ROOT = config.INDEX_DIR / "change10"
STEPS = ("지금", "공지를 올림", "규정도 고침")
RULE = [("① 단순 변심 반품은 반품 배송비 3,000원을", "① 단순 변심 반품은 반품 배송비 3,500원을"), ("② 단순 변심 교환은 왕복 배송비 6,000원을", "② 단순 변심 교환은 왕복 배송비 7,000원을")]
ASKER = Session(None, date(2026, 12, 9))


def elsewhere(embedder: Embedder) -> None:
    """이 프로그램 안에서만 문서, 정제본, 색인의 자리를 사본으로 바꾼다. 첫 색인은 지금 것을 베낀다."""
    shutil.rmtree(ROOT, ignore_errors=True)
    shutil.copytree(registry.HANDBOOK, ROOT / "handbook")
    shutil.copytree(config.WAREHOUSE_DIR, ROOT / "warehouse")
    shutil.copytree(config.PREPARED_DIR / config.CLEAN_EDITION, ROOT / "prepared" / config.CLEAN_EDITION)
    now = rag_index.current("rag-v6", embedder)
    registry.HANDBOOK, config.WAREHOUSE_DIR = ROOT / "handbook", ROOT / "warehouse"
    config.INDEX_DIR, config.INDEX_RUNS_DIR = ROOT / "index", ROOT / "index-runs"
    config.PREPARED_DIR, config.EMBED_CACHE_PATH = ROOT / "prepared", ROOT / "cache.sqlite"
    config.RAG_STORE = "chroma"
    config.INDEX_DIR.mkdir(parents=True)
    rag_index.save(now)
    CachedEmbedder(embedder).embed([c.embed_text for c in now.chunks], kind="document")      # 지금까지의 글은 이미 계산해 둔 것으로 친다


def rewrite(id: str, ver: str, text: str) -> None:
    """정제본의 그 문서를 갈아 끼우거나 더한다. Markdown이라 머리말만 뗀다. 진짜 문서라면 rag.prepare가 하는 일이다."""
    path = config.PREPARED_DIR / config.CLEAN_EDITION / "docs.jsonl"
    rows = [r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["id"] != id]
    old = next((r for r in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if r["id"] == id), {})
    rows.append(old | {"id": id, "ver": ver, "text": text})
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def do(step: str) -> None:
    if step == "공지를 올림":
        path = config.WAREHOUSE_DIR / "notices" / "Z01.md"
        shutil.copy(Path(__file__).with_name("change") / "Z01.md", path)
    elif step == "규정도 고침":
        path = next(registry.HANDBOOK.glob("D2*.md"))
        text = path.read_text(encoding="utf-8")
        for old, new in RULE:
            if text.count(old) != 1:
                raise ValueError(f"D2에서 고칠 줄을 찾지 못했다: {old}")
            text = text.replace(old, new)
        path.write_text(text, encoding="utf-8")
    else:
        return
    doc = next(d for d in registry.build([registry.HANDBOOK, config.WAREHOUSE_DIR])[0] if d.path == path)
    rewrite(doc.id, doc.sha[:6], path.read_text(encoding="utf-8").split("---", 2)[2].strip())


def look(cases: list) -> tuple[dict, dict]:
    """문항마다 넣을 것과, 근거가 모두 있는가(판이 달라 알 수 없으면 None)."""
    search, given, ok = open_search("rag-v9"), {}, {}
    library = Library.of_run(search.settings() | {"docs": {id: d["sha"] for id, d in search.index.recipe["docs"].items()}})
    try:
        for c in cases:
            hits = search.search(c.text, config.RAG_POOL, session=ASKER, policy=POLICIES["current"]).hits
            given[c.id] = pick(hits, config.RAG_TOP_K, config.RAG_BUDGET, slot=config.RAG_RULE_SLOT)[0]
            got = marks([u for g in c.docs.required for u in g], [piece(h, library) for h in given[c.id]], library)
            ok[c.id] = None if got is None else all(any(set(row) & set(g) for row in got) for g in c.docs.required)
    finally:
        search.close()
    return given, ok


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--show", metavar="문항")
    parser.add_argument("--answers", action="store_true")
    args = parser.parse_args()
    if args.answers:
        for line in (Path(__file__).with_name("change") / "answers.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["attempt"] == 1:
                print(f"\n── {r['step']} · {r['question']}")
            print(f"  {r['attempt']}번째: {r['answer']}")
        return
    cases = [c for c in load_search() if not c.holdout and c.docs.status == "근거 있음" and args.show in (None, c.id)]
    if not cases:
        parser.error(f"{args.show}: 근거가 있는 개발용 문항이 아니다")
    try:
        embedder, before = rag_index.embedder_for("rag-v6"), None
        elsewhere(embedder)
        for step in STEPS:
            do(step)
            c = sync("rag-v6", embedder)
            given, ok = look(cases)
            ids = {id: [h.chunk.id for h in hits] for id, hits in given.items()}
            if args.show:
                print(f"\n── {step}" + ("" if before else f"\n질문: {cases[0].text}"))
                for h in given[args.show]:
                    print(f"  [{h.doc['kind']} · {h.doc['title']}] {h.chunk.id} {' '.join(h.chunk.text.split())[:110]}")
            else:
                known = [v for v in ok.values() if v is not None]
                print(f"── {step}")
                print("색인: 처음 채움(지금의 색인을 베낌)" if before is None else f"색인: {c.before} → {c.after} · 더함 {c.added} · 글이 바뀜 {c.changed} · 새로 임베딩한 글 {c.embedded}개")
                print(f"검색 평가셋: 넣은 것에 근거가 모두 {sum(known)}/{len(known)}" + (f" · ⚠️ 판이 달라 잴 수 없는 문항 {len(ok) - len(known)}개" if len(known) < len(ok) else ""))
                if before:
                    print("넣은 것이 달라진 문항: " + (" ".join(id for id in ids if ids[id] != before[id]) or "없음"))
                print()
            before = ids
    except (EmbedError, OSError, ValueError, SearchStopped) as e:
        raise SystemExit(f"하지 못했다: {e}") from None


if __name__ == "__main__":
    main()
