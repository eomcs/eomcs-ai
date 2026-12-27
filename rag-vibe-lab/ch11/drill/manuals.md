# 상품 안내서 빨리 찾기 — 명세

상품 화면 옆의 작은 검색 칸에서 쓴다. 안내서만 찾는다.

## 만들 것
`rag11/manuals.py`의 `Manuals`.

- `Manuals(recipe, embed)`: `recipe["embedding"]`은 이 색인을 만든 임베딩의 이름이다. `embed(model, kind, texts)`는 벡터의 목록을 준다. `kind`는 `document`나 `query`다
- `put(id, text, audience)`: 안내서 하나를 넣는다. 빈 줄로 나눈 문단이 조각 하나다. 같은 `id`를 다시 넣으면 새 글로 바뀐다
- `remove(id)`: 안내서 하나를 지운다
- `search(question, k=3, *, session)`: 가까운 조각을 `k`개까지. 조각은 `{"doc", "text", "span"}`이다. `span`은 원문에서의 `[시작, 끝]`이다

## 통과 기준
| 상황 | 결과 |
|---|---|
| 뜻이 가까운 문단이 있다 | 그 문단이 맨 앞에 온다 |
| 질문에 상품 코드가 있다 | 뜻이 멀어도 그 코드가 적힌 문단을 넣는다 |
| 같은 질문을 다시 묻는다 | 임베딩을 다시 부르지 않는다 |
| 넣은 안내서가 없다 | 빈 목록 |

## 바꾸면 안 되는 것
- `rag/`의 파일. 새 파일은 `rag11/manuals.py`와 `tests/test_manuals.py` 둘뿐이다

## 테스트
기대값은 위의 표에서 가져온다.
