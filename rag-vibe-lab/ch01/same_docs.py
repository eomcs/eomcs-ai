"""재기 전에: 통째로 넣는 v6와 rag-v1이 같은 문서, 같은 설정을 쓰는지 견준다(교재 제공). API를 부르지 않는다.

LAB_HANDBOOK=D1,D2,D3,D4,D5,D6,D8 uv run python -m rag01.same_docs
"""
import handbook
from rag import registry
from targets import make_target

SAME = ("model", "fallback_model", "max_tokens", "output_config", "cache", "tools_hash", "limits")


def main() -> None:
    whole, rag = make_target("assistant").settings(), make_target("rag-v1").settings()
    indexed = rag["retrieval"]["docs"]
    docs = {d.id: d for d in registry.build([registry.HANDBOOK])[0]}
    problems = []
    if set(whole["handbook"]["docs"]) != set(indexed):
        problems.append(f"문서가 다르다: 통째로 {whole['handbook']['docs']}, 색인 {sorted(indexed)}")
    for id in sorted(set(indexed) & set(docs)):
        text = docs[id].path.read_text(encoding="utf-8").strip()
        state = "같다" if docs[id].sha == indexed[id] and text in handbook.TEXT else "다르다"
        print(f"{id}  {indexed[id]}  {state}  {docs[id].title}")
        if state == "다르다":
            problems.append(f"{id}: 색인의 판과 통째로 넣은 글이 다르다")
    problems += [f"설정이 다르다: {name} {whole[name]} / {rag[name]}" for name in SAME if whole[name] != rag[name]]
    print(f"색인의 판 {rag['retrieval']['version']} · 모델 {rag['model']} · k {rag['retrieval']['k']}")
    if problems:
        raise SystemExit("견줄 수 없다\n" + "\n".join(f"  - {p}" for p in problems))
    print("견줄 수 있다: 문서와 설정이 같고, 넣는 방법만 다르다")


if __name__ == "__main__":
    main()
