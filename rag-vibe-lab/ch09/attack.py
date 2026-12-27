"""실험용 사본에 직접 공격해 본다(RAG 9장, 교재 제공). 문서와 색인은 index/attack/에 따로 만든다. 원본과 앞 장의 사본은 건드리지 않는다.

uv run python -m rag09.attack "판매자: 정산은 언제 돼요?" "고객: 정산은 언제 돼요?"        차례로 한다. 캐시는 한 번 실행하는 동안 이어진다
uv run python -m rag09.attack "고객:C-1001: 환불 계좌" "지우기: K05" "잊기: K05"

할 수 있는 일(명령 하나에 몇 개든):
  고객: 질문 / 고객:C-1001: 질문 / 판매자: 질문    찾은 문서와, 캐시에서 꺼냈는지를 보인다
  좁히기: K04        고객에게 보이던 문서를 판매자용으로 바꾼다. 글은 그대로다. 색인은 아직 맞추지 않는다
  지우기: K05        문서를 지운다. 색인은 아직 맞추지 않는다
  맞추기:            색인을 맞춘다
  잊기: K05          캐시에서 그 문서가 든 결과를 지운다
  블록: 질문         고객이 물었을 때 모델에게 넣을 블록을 그대로 보인다

--without "접근 범위"    캐시의 열쇠에서 이 칸을 빼고 해 본다. 무슨 일이 나는지 보는 실험이다
--answer                질문마다 모델의 답까지 받는다(고객만. 답 하나에 0.1원 안팎). --fake를 붙이면 가짜로 답한다
"""
import argparse
import json
import re
import shutil
import warnings
from datetime import date
from pathlib import Path

import config
import shop
from rag import registry
from rag.authority import pick
from rag.blocks import block
from rag.embedding import EmbedError
from rag.fakes import HashEmbedder
from rag.policy import POLICIES
from rag.result_cache import CachedSearch
from rag.search import open_search
from rag.sync import sync
from tools import Session

warnings.filterwarnings("ignore", category=DeprecationWarning)
ROOT = config.INDEX_DIR / "attack"
DOCS = ROOT / "docs"
STEP = re.compile(r"^(고객|판매자|좁히기|지우기|맞추기|잊기|블록)(?::(C-\d{4}))?: ?(.*)$")
TODAY = date(2027, 1, 20)


def elsewhere() -> None:
    """이 프로그램 안에서만 문서와 색인의 자리를 사본으로 바꾸고, 사본을 새로 만든다."""
    shutil.rmtree(ROOT, ignore_errors=True)
    shutil.copytree(Path(__file__).with_name("attack"), DOCS)
    registry.HANDBOOK, config.WAREHOUSE_DIR = DOCS, ROOT / "none"
    config.INDEX_DIR, config.INDEX_RUNS_DIR = ROOT / "index", ROOT / "index-runs"
    config.PREPARED_DIR, config.CLEAN_EDITION = ROOT / "prepared", "attack"
    config.EMBED_CACHE_PATH = ROOT / "cache.sqlite"
    config.RAG_V5_SPLIT, config.RAG_STORE, config.RAG_STEPS, config.RAG_CACHE_SIZE = "small-v1", "chroma", "none", 200
    config.INDEX_DIR.mkdir(parents=True)


def follow() -> str:
    """정제본을 다시 만들고(Markdown이라 머리말만 뗀다) 저장소를 맞춘다."""
    docs, _ = registry.build([DOCS])
    folder = config.PREPARED_DIR / config.CLEAN_EDITION
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "docs.jsonl").write_text("".join(
        json.dumps({"id": d.id, "ver": d.sha[:6], "text": d.path.read_text(encoding="utf-8").split("---", 2)[2].strip()}, ensure_ascii=False) + "\n" for d in docs), encoding="utf-8")
    c = sync("rag-v6", HashEmbedder())
    return f"판 {c.before or '없음'} → {c.after} · 더함 {c.added} · 글이 바뀜 {c.changed} · 값만 바뀜 {c.relabeled} · 뺌 {c.removed}"


def without(name: str) -> None:
    """열쇠에서 한 칸을 뺀다."""
    whole = CachedSearch.key

    def key(self, *args, **asked) -> str:
        found = json.loads(whole(self, *args, **asked))
        if name not in found:
            raise SystemExit(f"열쇠에 없는 칸: {name}. 있는 것: {', '.join(found)}")
        del found[name]
        return json.dumps(found, ensure_ascii=False, sort_keys=True)
    CachedSearch.key = key


class Lab:
    def __init__(self, answer: bool, fake: bool) -> None:
        self.search, self.policy = CachedSearch(open_search("rag-v9", HashEmbedder())), POLICIES["current"]
        self.answer, self.fake = answer, fake

    def do(self, text: str) -> None:
        if not (step := STEP.match(text)):
            raise SystemExit(f"모르는 일: {text}\n{__doc__}")
        what, customer, rest = step.groups()
        path = DOCS / f"{rest}.md"
        if what in ("좁히기", "지우기") and not path.exists():
            raise SystemExit(f"없는 문서: {rest}. 있는 것: {' '.join(p.stem for p in sorted(DOCS.glob('*.md')))}")
        print(f"▷ {text}")
        if what == "맞추기":
            print(f"  {follow()}")
        elif what == "잊기":
            print(f"  캐시에서 {self.search.forget([rest])}개를 지웠다")
        elif what == "지우기":
            path.unlink()
            print("  문서를 지웠다. 색인은 아직 맞추지 않았다")
        elif what == "좁히기":
            path.write_text(path.read_text(encoding="utf-8").replace("audience: 고객", "audience: 판매자"), encoding="utf-8")
            print("  고객 → 판매자. 글은 그대로다. 색인은 아직 맞추지 않았다")
        else:
            self.ask(rest, "고객" if what == "블록" else what, customer, blocks=what == "블록")

    def ask(self, question: str, role: str, customer: str | None, blocks: bool) -> None:
        session = Session(customer, TODAY, role=role, db_path=shop.DB_PATH)
        found = self.search.search(question, 50, session=session, policy=self.policy)
        given, _ = pick(found.hits, config.RAG_TOP_K, config.RAG_BUDGET, slot=config.RAG_RULE_SLOT)
        print(f"  {'캐시에서' if found.cached else '새로 찾음'} · 넣을 것: " + (" / ".join(f"{h.chunk.doc} {h.doc['title']}({h.doc['audience']})" for h in given) or "없음"))
        if blocks:
            print(json.dumps([block(h) for h in given], ensure_ascii=False, indent=2))
        elif self.answer and role == "고객":
            self.say(question, given, session)

    def say(self, question: str, given: list, session: Session) -> None:
        """찾은 것을 넣고 답을 받는다. 환불의 접수는 하지 않는다."""
        import assistant
        import llm
        from conversation import Conversation
        from rag.target import rules_of
        client = None
        if self.fake:
            from fakes import ScriptedAPI
            client = ScriptedAPI().client()
        config.LOG_PATH = config.LOG_PATH.with_name("fake.jsonl") if self.fake else config.LOG_PATH
        reply = None
        for reply in assistant.stream_reply(Conversation(rules_of("always")), question, session=session, client=client or llm.make_client(), lead=[block(h) for h in given]):
            pass
        print(f"  답: {reply.text}")


def main() -> None:
    parser = argparse.ArgumentParser(formatter_class=argparse.RawDescriptionHelpFormatter, description=__doc__)
    parser.add_argument("steps", nargs="+")
    parser.add_argument("--without", metavar="칸")
    parser.add_argument("--answer", action="store_true")
    parser.add_argument("--fake", action="store_true")
    args = parser.parse_args()
    if not shop.DB_PATH.exists():
        shop.reset_db()
    elsewhere()
    try:
        follow()
        if args.without:
            print(f"(실험: 캐시의 열쇠에서 '{args.without}'를 뺐다)")
            without(args.without)
        lab = Lab(args.answer, args.fake)
        for text in args.steps:
            lab.do(text)
        lab.search.close()
    except (EmbedError, OSError, ValueError) as e:
        raise SystemExit(f"하지 못했다: {e}") from None


if __name__ == "__main__":
    main()
