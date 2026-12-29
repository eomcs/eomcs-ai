"""사람이 직접 찾는다(에이전트 10장, 교재 제공). 모델도 벡터도 쓰지 않는다. 문서는 키워드로, 공지는 search_notices로 찾는다.

uv run python -m agent10.hand m01        문항의 질문을 보고, 충분하다고 느낄 때까지 찾는다. 끝나면 찾은 길이 표로 나온다
uv run python -m agent10.hand m01 --no-npx      Node.js가 없을 때. 공지를 교재의 대역에서 읽는다

9장의 공지 저장소가 있으면 공지도 찾는다. 문항의 사람(고객, 판매자)이 볼 수 있는 것만 나온다.
"""
import json
import sys
from datetime import date

import config
from agent import multi
from agent.notices import NoticeDesk
from agent10.stand_in import stand_in
from rag import index
from rag.desk import Desk
from rag.fakes import HashEmbedder
from rag.policy import POLICIES
from rag.scoped import ScopedSearch
from tools import Session

WHERE = {"1": ("문서", "search_docs"), "2": ("공지", "search_notices")}


def main() -> None:
    cases = {c.id: c for c in multi.load() if not c.holdout}
    names = [a for a in sys.argv[1:] if a != "--no-npx"]
    if len(names) != 1 or names[0] not in cases:
        raise SystemExit(f"개발용 문항 하나를 적는다: {', '.join(cases)}")
    with stand_in("--no-npx" in sys.argv):
        search(cases[names[0]])


def search(case) -> None:
    words = HashEmbedder()
    print("문서를 읽는 중…", flush=True)
    who = Session(case.user, date(2026, 12, 9), role=case.asker)
    desks = {"1": Desk(ScopedSearch("rag-v6", words, method="keyword", index=index.build("rag-v6", index.docs_for("rag-v6"), words)), POLICIES["current"]), "2": NoticeDesk("v1")}
    for t in case.history:
        print(f"\n고객: {t.customer}\n도우미: {t.assistant}")
    print(f"\n{case.asker}: {case.text}\n")
    path, have = [], set()
    for query in iter(lambda: input("찾을 말(충분하면 그냥 Enter): ").strip(), ""):
        pick = input("어디에서? 1 문서  2 공지: ").strip()
        if pick not in WHERE:
            print("1이나 2를 적는다\n")
            continue
        why = input("왜 이 말로? ").strip()
        where, name = WHERE[pick]
        done = desks[pick].run(name, {"query": query} | ({"kind": None, "product": None} if pick == "1" else {}), "hand", who)
        found = [] if done.record["error"] else done.record["result"]["found"]
        if done.record["error"] or not found:
            print(f"  {done.block['content'] if done.record['error'] else '없다'}")
        elif pick == "1":
            for b in done.block["content"]:
                print(f"\n  ■ {b['title']}\n    " + "\n    ".join(c["text"][:160] for c in b["content"][:6]))
        else:
            for n in json.loads(done.block["content"])["notices"]:
                print(f"\n  ■ {n['from']} · {n['title']}\n    " + n["text"].replace("\n", "\n    "))
        new = [i for i in found if i not in have]
        have |= set(found)
        path.append((where, query, why, len(new), done.record["error"]))
        print(f"\n  새로 본 대목 {len(new)}개\n")
    print("\n| # | 어디 | 찾은 말 | 까닭 | 새로 본 대목 |\n|---|---|---|---|---:|")
    for n, (where, query, why, new, error) in enumerate(path, 1):
        print(f"| {n} | {where} | {query} | {why} | {error or new} |")
    print(f"\n찾은 횟수 {len(path)} · agent-v9의 상한 {getattr(config, 'SEEK_LIMIT', '아직 없음')}. 언제, 왜 충분하다고 느꼈는지 한 문장으로 적는다")


if __name__ == "__main__":
    main()
