"""3장의 bge-m3 벡터 파일에 이 장의 새 질문을 더한다(RAG 4장, 교재 제공). 여러 번 돌려도 같다.

uv run python -m rag04.more_vectors ~/eomcs-ai/rag-vibe-lab/ch04/more-bge-m3.npz
"""
import sys
from pathlib import Path

import numpy as np

import config


def main() -> None:
    path = config.VECTOR_DIR / "vectors-bge-m3.npz"
    if len(sys.argv) != 2 or not path.is_file():
        raise SystemExit(f"더할 파일의 경로를 적는다. {path.name}은 3장의 것을 data/vectors/에 먼저 복사한다")
    with np.load(path) as old, np.load(Path(sys.argv[1]).expanduser()) as more:
        keys, vectors = old["keys"].tolist(), old["vectors"]
        new = [i for i, k in enumerate(more["keys"].tolist()) if k not in set(keys)]
        keys, vectors = keys + more["keys"][new].tolist(), np.concatenate([vectors, more["vectors"][new]])
    np.savez_compressed(path, keys=np.array(keys), vectors=vectors)
    print(f"{path.name}: 새로 {len(new)}개를 더해 모두 {len(keys):,}개")


if __name__ == "__main__":
    main()
