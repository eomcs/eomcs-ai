"""k03: Chroma 컬렉션을 열고 가까운 조각을 찾는다. 점수는 1에 가까울수록 가깝다."""


def open_collection(client, name: str):
    return client.get_or_create_collection(name, embedding_function=None)


def similar(collection, vector, k: int) -> list[tuple[str, float]]:
    got = collection.query(query_embeddings=[[float(x) for x in vector]], n_results=k)
    return [(id, round(1.0 - d, 4)) for id, d in zip(got["ids"][0], got["distances"][0])]
