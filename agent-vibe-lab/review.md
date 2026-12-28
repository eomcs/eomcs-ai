# 6장 「LangChain과 LangGraph」 재검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

이전 의견 6건의 반영 내용을 확인했다. **추가로 권하는 수정은 6-5절의 `play()` 호출과 3-1절의 라우터 예시 두 곳이다.** 둘 다 학습자가 앞 절에서 만든 코드에 따라 실행이 멈추는 경우다.

## 1. 6-5절의 JSON 테스트가 5-2절의 도우미로 실행되지 않는다

[5-2절](ch06.md#L673)은 `play()`가 시나리오 **하나**를 실행한다고 설명하고 `play(name, case, repeats=3)`으로 호출한다. [6-5절](ch06.md#L884)은 같은 도우미에 `play("agent-v5", "t03", "t17")`처럼 시나리오 **둘**을 한 번에 넘긴다.

5-2절에 맞춰 `def play(name, case, *, repeats=1)`로 만든 도우미에 6-5절의 테스트를 그대로 넣고 실행했다. 그래프를 한 번도 실행하기 전에 실패했다.

```text
TypeError: play.<locals>.play() takes 2 positional arguments but 3 were given
```

**수정 제안** — 6-5절에서 `play()`를 부르는 한 줄만 다음과 같이 바꾼다. 여러 시나리오를 받는 도우미에서도 쓸 수 있다.

```python
    for case in ("t03", "t17"):
        play("agent-v5", case, repeats=1)
```

[교재의 가짜 응답](ch05/data/agent/fake-plays-v4-mixed.jsonl)을 작은 그래프에 한 턴씩 넣어 다시 실행했다. 첫 회차에서 `t03`은 상태 3개, `t17`은 2개를 모았고 기존 JSON 검증식이 통과했다.

## 2. 3-1절의 라우터가 5장에서 정하지 않은 두 가지를 가정한다

[수정된 라우터](ch06.md#L424)는 `loop.reading.model_dump() if loop.reading else None`으로 값을 꺼낸다. `loop.reading`을 미리 `None`으로 초기화하고 `Reading`을 Pydantic 모델로 만든 구현에서는 정상 동작한다. 다음 두 경우에는 각각 오류를 재현했다.

| 5장에서 만든 코드 | 6장 실행 결과 |
|---|---|
| `read(loop)`를 호출할 때 처음으로 `loop.reading`을 만든다. [5장 라우터](ch05.md#L862)는 판매자일 때 그 호출 전에 돌아온다. | [판매자 대화](../lab-kit/acceptance/agent06/agent06_help.py#L80)에서 `if loop.reading`을 평가하다가 `AttributeError: 'Loop' object has no attribute 'reading'`이 난다. |
| `Reading`을 일반 `@dataclass`로 만든다. [약속 26-3](../lab-kit/contracts.md#L2613)의 일곱 칸과 [5장 테스트](../lab-kit/acceptance/agent05/test_agent05_reader.py#L22)의 속성 접근은 그대로 지원한다. | 반품 요청을 정상적으로 읽은 뒤 `AttributeError: 'Reading' object has no attribute 'model_dump'`가 난다. |

**수정 제안** — 3-1절에서 `yes, why = flows.route(loop)` 다음에 아래처럼 약속에 있는 일곱 칸만 옮긴다. 5장 파일을 고치지 않고도 다음 노드가 딕셔너리로 읽을 수 있다.

```python
    r = getattr(loop, "reading", None)
    fields = ("ask", "product", "order_id", "reason", "day", "slot", "rest")
    reading = {key: getattr(r, key) for key in fields} if r is not None else None
    return {"route": yes, "why": why, "to": FIND if yes else END, "reading": reading}
```

이 코드로 판매자와 읽기 실패는 에이전트로 넘어갔다. Pydantic 모델과 데이터 클래스 모두 반품 요청에서 `사유` 노드가 값을 읽었고, JSON으로 저장했다가 읽은 상태가 원래 값과 같았다.

## 재검증 범위

수정한 3-3절과 3-6절은 본문대로 실행됐다. 6-2절의 `build()`를 넣은 작은 그래프에서 구조 검사 4개가 통과했다. 임시 Git 저장소에서 6-5절과 7-4절의 커밋 후 모두 `git status --short` 출력이 비었다.

Python 3.12.16과 LangGraph 1.3.5를 사용했다. 학습자의 5장 완성본은 이 저장소에 없어 해당 부분은 최소 구현으로 검증했다. 전체 인수 테스트와 유료 API 실습은 실행하지 않았다.

## 처리 결과

의견 2건을 모두 반영했다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`e7f63cf`)의 것이고, 아래 링크는 고친 판의 것이다. 고친 파일은 `ch06.md` 하나다.

재현에는 교재의 구현을 의견에 적힌 모양으로 바꾼 저장소 셋을 썼다. `play()`가 시나리오를 하나만 받는 것, 루프가 `reading`을 미리 만들지 않는 것, `Reading`을 일반 `@dataclass`로 만든 것이다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 6-5절의 JSON 테스트가 5-2절의 `play()`로 실행되지 않는다 | 적어 주신 `TypeError`로 그래프를 돌리기 전에 멈췄다. 교재의 도우미는 시나리오를 여럿 받아 드러나지 않았다 | 반영. [6-5절](ch06.md#L889)을 제안대로 한 시나리오씩 부르게 바꿨다 |
| 2-1. `loop.reading`이 없는 턴이 있다 | 대화 21개 가운데 판매자의 대화 하나만 적어 주신 `AttributeError`로 실패했다 | 반영. [3-1절](ch06.md#L424)의 라우터를 제안대로 바꾸고, 판매자의 말이나 첨부가 있는 턴은 5장의 `route()`가 읽기 전에 돌아온다는 까닭을 적었다 |
| 2-2. `Reading`에 `model_dump()`가 없을 수 있다 | 대화 21개 가운데 20개가 적어 주신 `AttributeError`로 실패했다. 통과한 하나는 읽지 않는 판매자의 대화다 | 반영. 위와 [같은 곳](ch06.md#L425)에서 약속 26-3의 일곱 칸을 이름으로 옮긴다. `Reading`을 무엇으로 만들었는지는 약속에 없다는 것도 적었다 |

[문제 해결 표](ch06.md#L1346)에 두 `AttributeError`의 증상을 한 줄로 더하고, 바로 앞줄의 `model_dump()`로 바꾸라는 안내도 일곱 칸을 옮기는 것으로 고쳤다.

### 확인한 범위

- macOS, Python 3.12, langgraph 1.3.5에서 확인했다. Windows에서는 실행하지 않았다.
- **고친 본문의 라우터와 테스트를 그대로 뽑아** 세 구현(교재의 구현, `reading`을 미리 만들지 않는 구현, 데이터 클래스 구현)에 넣었다. `play()`는 셋 모두 시나리오를 하나만 받게 했다. 셋 모두에서 6장의 인수 테스트 48개와 내 테스트 8개가 통과했다.
- 확인 도구와 교재 제공 파일은 바꾸지 않아 `check agent06` 전체 확인은 다시 돌리지 않았다.
- 유료 API는 부르지 않았다.
