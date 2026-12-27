"""(선택) 내 컴퓨터의 리랭커로 점수를 매겨 파일에 더한다(RAG 8장, 교재 제공). 처음 한 번 모델 2.3GB를 내려받는다.

uv run --with torch --with "transformers>=5" python -m rag08.local_rerank --steps rerank       지금의 LAB_SEARCHSET에서 없는 짝만
uv run --with torch --with "transformers>=5" python -m rag08.local_rerank --time 10           개발용 10개로 시간만 잰다. 파일은 바꾸지 않는다
"""
import argparse
import time
from datetime import date

import numpy as np

import config
from evalset import load_search
from rag.policy import POLICIES
from rag.rerank import Reranked, pair_key
from rag.search import open_search
from rag.stepped import SteppedSearch
from rag08.order import scores_of
from tools import Session

MODEL = "BAAI/bge-reranker-v2-m3"      # Apache-2.0
LIMIT = 512                            # 질문과 글을 더한 토큰. 넘으면 글의 뒤가 잘린다


class Local:
    name = "file/bge-reranker-v2-m3"

    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        self.torch, self.device = torch, "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        self.tok = AutoTokenizer.from_pretrained(MODEL)
        self.model = AutoModelForSequenceClassification.from_pretrained(MODEL).eval().to(self.device)
        self.known, self.new, self.cut, self.spent = scores_of(), 0, 0, []

    def score(self, query: str, texts: list[str]) -> Reranked:
        keys = [pair_key(query, t)[:16] for t in texts]
        todo = [i for i, k in enumerate(keys) if k not in self.known]
        start = time.perf_counter()
        for n in range(0, len(todo), 16):
            part = [texts[i] for i in todo[n:n + 16]]
            self.cut += sum(len(x) > LIMIT for x in self.tok([query] * len(part), part)["input_ids"])
            batch = self.tok([query] * len(part), part, padding=True, truncation="only_second", max_length=LIMIT, return_tensors="pt").to(self.device)
            with self.torch.no_grad():
                got = self.torch.sigmoid(self.model(**batch).logits.view(-1).float()).cpu().tolist()
            self.known |= {keys[i]: round(s, 4) for i, s in zip(todo[n:n + 16], got)}
        self.new += len(todo)
        if len(todo) == len(texts):
            self.spent.append(time.perf_counter() - start)
        return Reranked([self.known[k] for k in keys], None, 0.0, 0.0)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", default="rerank")
    parser.add_argument("--time", type=int, metavar="개수")
    args = parser.parse_args()
    local = Local()
    saved, local.known = local.known, {} if args.time else local.known
    search, who = SteppedSearch(open_search("rag-v7"), args.steps, reranker=local), Session(None, date.today(), role="고객")
    for c in [c for c in load_search() if not c.holdout][:args.time] if args.time else load_search():
        search.search(c.text, config.RAG_POOL, session=who, policy=POLICIES["current"], history=c.history)
    if args.time:
        far = max((abs(s - saved[k]) for k, s in local.known.items() if k in saved), default=0)
        print(f"{len(local.spent)}개 · 질문 하나에 {config.RAG_POOL}개까지 매기는 시간({local.device}): 가운데 {np.median(local.spent):.2f}초, 가장 긴 것 {max(local.spent):.2f}초 · 교재의 점수와 가장 큰 차이 {far:.4f}")
        return
    path = config.VECTOR_DIR / "rerank-bge-reranker-v2-m3.npz"
    np.savez_compressed(path, keys=np.array(list(local.known)), scores=np.array(list(local.known.values()), np.float32))
    print(f"{path.name}: 새로 {local.new}짝, 모두 {len(local.known):,}짝 · {LIMIT}토큰에서 잘린 글 {local.cut}개")
    if local.spent:
        print(f"질문 하나에 {config.RAG_POOL}개까지 매기는 시간({local.device}): 가운데 {np.median(local.spent):.2f}초, 가장 긴 것 {max(local.spent):.2f}초")


if __name__ == "__main__":
    main()
