# 8장 「메모리 관리」 실습 검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

**가장 먼저 막히는 곳은 5-3절이다.** 5-1절 요청문대로 설정을 두 개만 추가하면 테스트 12개가 모두 준비 단계에서 멈춘다. 아래에는 실행 오류나 인수 테스트 실패를 재현한 경우만 적었다. 4~5번은 학습자가 앞에서 만든 코드에 따라 달라진다.

## 1. 5-1절에서 기억 설정 두 개도 함께 만들어야 한다

[5-1절 요청문](ch08.md#L602)은 `VIEW_KEEP`과 `VIEW_STEP`만 추가하라고 한다. 그런데 [8장 공통 준비 코드](../lab-kit/acceptance/agent08/conftest.py#L9)는 [5-3절 테스트](ch08.md#L665)에도 적용된다. `monkeypatch.setattr()`은 바꾸려는 설정이 원래 없으면 실패한다.

| `config.py`에 추가한 설정 | 같은 테스트 12개를 실행한 결과 |
|---|---|
| `VIEW_KEEP`, `VIEW_STEP` | 12개 모두 `AttributeError`로 중단. `MEMORY_PATH`가 없음 |
| 위 설정에 `MEMORY_PATH` 추가 | 12개 모두 `AttributeError`로 중단. `MEMORY_DAYS`가 없음 |
| 위 설정에 `MEMORY_DAYS` 추가 | 12개 통과 |

**수정 제안** — 5-1절 요청문의 설정 부분을 다음과 같이 바꾼다. 기억 기능은 예정대로 7절에서 만든다.

> `config.py`에 `VIEW_KEEP = 3`, `VIEW_STEP = 3`을 추가해. 공통 테스트 준비에 필요한 `MEMORY_PATH = HERE / "logs" / "memory.db"`와 `MEMORY_DAYS = {"수거 시간대": 365, "연락 방법": 365, "끝나지 않은 일": 30}`도 지금 추가해. 그 밖의 파일은 고치지 마.

## 2. 4-3절 명세대로 선호를 판정하면 7-3절에서 두 사례가 실패한다

[사람이 작성할 명세](ch08.md#L528)는 “앞으로”나 “늘”이 있을 때만 선호를 저장하도록 제한한다. [7-1절 요청문](ch08.md#L741)이 함께 읽으라고 한 [약속 29-5](../lab-kit/contracts.md#L2882)는 여덟 표현을 허용한다.

[선호 저장 테스트](../lab-kit/acceptance/agent08/test_agent08_visit.py#L15)의 네 문장을 [교재의 `said()`](ch08.md#L806)로 확인했다. 두 표현만 허용하면 “수거는 **항상** 오후에 와 주세요”와 “**다음부터** 전화로 연락 주세요”가 거절된다. [7-3절의 `ALWAYS`](ch08.md#L784)를 쓰면 네 문장이 모두 통과한다.

**수정 제안** — 4-3절 명세의 한 줄을 다음과 같이 바꾼다.

> 고객이 한 문장에서 약속 29-5의 여덟 표현 중 하나와 선호 값을 함께 말했을 때만 선호로 적는다.

## 3. 7-3절의 `recall()` 예제에 결과 목록의 초기화와 반환이 빠졌다

[예제 함수](ch08.md#L817)를 그대로 실행하면 유효한 기억이 한 건일 때 `found.append(row)`에서 `NameError: name 'found' is not defined`가 발생한다. 기억이 없으면 `None`이 반환되어 [빈 목록을 기대하는 테스트](../lab-kit/acceptance/agent08/test_agent08_memory.py#L60)도 실패한다.

**수정 제안** — 반복문 앞뒤에 한 줄씩 추가한다. 두 줄을 추가한 뒤 빈 목록과 유효한 기억 한 건을 각각 확인했다.

```diff
 def recall(self):
+    found = []
     for row in self.all():
         if row["until"] < self.session.today.isoformat() or row["kind"] == OPEN and fits(row) and settled(row, self.session):
             self.forget(row["id"])
         elif fits(row):
             found.append(row)
+    return found
```

## 4. 7-3절 인용 테스트와 7-6절 실험이 앞 과정에서 정하지 않은 가짜 API 구현에 의존한다

[앞 과정의 약속 2-4](../lab-kit/contracts.md#L205)는 가짜 응답을 넘기는 방법과 요청 목록, 클라이언트 생성 방법을 정한다. 다음 두 가지는 정하지 않아 학습자의 `fakes.py`에 따라 실행이 멈춘다.

| 실행 위치 | 재현한 조건과 오류 |
|---|---|
| [7-3절 인용 테스트](../lab-kit/acceptance/agent08/test_agent08_same.py#L74) | `fakes.quoted_streamed`가 없으면 인용 응답을 만들 때 `AttributeError`가 발생한다. |
| [7-6절 `agent08.poison`](ch08/agent08/poison.py#L35)과 같은 인용 테스트 | 부모 메서드가 `__call__(self, request)`이면 `super().__call__(request, asynchronous)`에서 `TypeError`가 발생한다. 두 코드 모두 `self.replies`를 교체하면 다음 응답이 바뀐다고 가정한다. |

**수정 제안** — 7-1절에 다음 요청을 추가하고, `fakes.py`를 고친 경우 [7-3절 커밋](ch08.md#L868)에 포함한다.

> 인용 테스트의 `Quotes`와 `agent08/poison.py`의 `Obeys`를 읽어. `FakeAPI.client()`가 요청마다 `__call__(self, request, asynchronous=False)`을 거치고 그때의 `self.replies`를 쓰는지 확인해. `quoted_streamed(검색 결과 블록, 인용 번호)`는 해당 블록을 인용한 스트리밍 응답을 돌려줘야 해. 빠진 부분만 `fakes.py`에 추가하고 기존 가짜 API 테스트도 돌려.

## 5. 7절과 9절 인수 테스트에서 구현 이름 두 개를 직접 찾는다

[약속 29-4](../lab-kit/contracts.md#L2858)와 [29-6](../lab-kit/contracts.md#L2897)에 다음 이름이 없다. 같은 기능을 다른 이름으로 구현한 경우에 발생하는 오류다.

| 위치 | 재현한 오류 | 요청문에 추가할 내용 |
|---|---|---|
| [7-3절 기억 종류 테스트](../lab-kit/acceptance/agent08/test_agent08_memory.py#L22) | [예제의 `VALUES`](ch08.md#L781)만 두면 `ImportError: cannot import name 'KINDS'` | 7-1절에서 `agent/memory.py`에 표 순서대로 `KINDS = tuple(VALUES)`를 두라고 한다. 이 한 줄을 추가하면 해당 테스트가 통과한다. |
| [9-4절 삭제 중단 테스트](../lab-kit/acceptance/agent08/test_agent08_erase.py#L76) | `agent.erase.rewrite`가 없으면 세 번째 중단 지점을 설정할 때 `AttributeError` | 9-3절에서 호출 기록을 다시 쓰는 함수를 `agent/erase.py`의 `rewrite`로 정하고, 삭제 중 이 함수를 위치 인자로 호출하도록 한다. 테스트가 이 함수를 `cut(*talks)`로 바꿔 중단을 일으킨다. |

## 검증 범위

이 저장소에는 학습자가 완성한 7장 실습 프로젝트가 없어 Python 3.12 임시 프로젝트에서 교재 제공 파일과 인수 테스트를 실행했다. 5절은 최소 구현으로 검증했고, 구현에 따라 달라지는 오류는 해당 함수와 테스트를 분리해 재현했다. 요약 세 편의 비교, 시나리오 10개의 시작 DB 생성, 두 버전의 가짜 응답 선택도 확인했다. 전체 `lab.py check agent08`과 선택 실습인 실제 API 호출은 실행하지 않았다.

학습 목표를 위해 별도 예제를 추가할 필요는 없다. 3번의 두 줄을 보완하면 기존 예제로 기억을 읽는 과정을 끝까지 따라갈 수 있다.

## 처리 결과

의견 다섯 건을 모두 반영했다. 셋(1, 2, 3번)은 제안대로 본문을 고쳤고, 둘(4, 5번)은 제안과 다르게 고쳤다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`aea9476`)의 것이고, 아래 링크는 고친 판의 것이다.

4번과 5번은 7장 때와 같이 **약속에 없는 이름에 기댄 쪽을 고쳤다.** 앞 과정을 약속대로 만든 학습자가 교재의 도구와 테스트에 맞추려고 `fakes.py`를 고치거나 이름을 정하게 하지 않는다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 기억 설정 두 개도 함께 만들어야 한다 | 7장까지 마친 저장소에 5절의 파일만 더해 돌렸다. 설정이 둘이면 12개 모두 `AttributeError`, 넷이면 12개 통과 | 반영. [5-1절 요청문](ch08.md#L602)이 설정 넷을 함께 더하게 했다. `MEMORY_PATH`는 "`CHECKPOINT_PATH`와 같은 폴더"로 적어 `HERE`라는 이름이 없어도 되게 했다. [문제 해결 표](ch08.md#L1544)에도 증상을 더했다 |
| 2. 명세가 두 표현만 허용한다 | 두 표현만 남긴 `said()`가 "항상 오후에", "다음부터 전화로"를 거절했다. 여덟이면 둘 다 받아들인다 | 반영. [4-3절 명세](ch08.md#L528)에 여덟 표현을 직접 적었다. 사람이 쓰는 명세라 약속의 번호를 따라가지 않아도 읽히게 했다 |
| 3. `recall()` 예제에 초기화와 반환이 빠졌다 | 옮겨 싣다가 두 줄을 빠뜨린 것이다 | 제안대로 [두 줄을 넣었다](ch08.md#L818). 고친 예제를 교재에서 그대로 떼어 돌려 빈 목록과 한 건을 확인했다 |
| 4. 가짜 API의 정하지 않은 속에 기댄다 | `__call__(self, request)`이고 `quoted_streamed`와 `replies`라는 이름이 없는 `fakes.py`에서 인용 테스트가 실패했다. `agent08.poison`은 오류 없이 **틀린 표**를 냈다. 셋째 독의 "예"가 "아니요"로 바뀌었다 | **다르게 반영.** 요청문을 더하지 않았다. 요청을 읽고 답하는 가짜를 [`poison.py`](ch08/agent08/poison.py#L34)와 [인용 테스트](../lab-kit/acceptance/agent08/test_agent08_same.py#L76)가 스스로 만든다. 약속에 있는 `llm.make_client()`에 전송 계층만 끼우므로 학습자의 `fakes.py`가 어떤 모양이든 같다 |
| 5. `KINDS`와 `rewrite`를 직접 찾는다 | 두 이름을 바꾼 사본에서 적어 주신 `ImportError`와 `AttributeError`가 났다 | **다르게 반영.** 이름을 정하지 않았다. 종류 테스트는 [세 종류의 여덟 값을 하나씩 적어 본다](../lab-kit/acceptance/agent08/test_agent08_memory.py#L23). 중단 테스트는 함수를 바꿔치지 않고, [파일을 고치거나 지우거나 데이터베이스를 여는 순간마다](../lab-kit/acceptance/agent08/test_agent08_erase.py#L82) 끊는다. 끊는 자리가 셋에서 모든 순간으로 늘었다 |

### 함께 고친 것

- 5번과 같은 문제를 두 곳에서 더 찾아 고쳤다. 의견에는 없던 것이다.
  - 작업 상태 테스트가 `tools.DECLINED`를 찾았다. 거절했을 때의 글은 약속에 없다. 이제 [`agent-v6`가 거절당한 대화](../lab-kit/acceptance/agent08/test_agent08_view.py#L109)에서 글을 얻는다.
  - 기억 명령 테스트가 `memory.main()`을 불렀다. 이제 약속에 있는 [명령](../lab-kit/acceptance/agent08/test_agent08_tasks.py#L104)을 돌린다.
- 교재의 도구와 인수 테스트가 학습자의 모듈에서 꺼내 쓰는 이름을 모두 뽑아 약속과 견주었다. 약속에 없는 이름은 남지 않았다.
- 인수 테스트가 96개에서 103개가 되어 7-3, 8-2, 9-4, 10-2절의 수를 고쳤다. [10-1절의 표](ch08.md#L1399)는 결함 16개를 모두 다시 재었고 수가 같았다.

**8장을 이미 시작했다면** 확인 도구를 새로 받아 `add agent08`을 다시 하고 `agent08/poison.py`를 다시 복사한다.

### 확인한 범위

- macOS, Python 3.12에서 확인했다. Windows에서는 실행하지 않았다.
- 고치기 전 판의 테스트와 고친 판의 테스트를 같은 사본에서 돌려 견주었다.

| 사본 | 고치기 전 | 고친 뒤 |
|---|---|---|
| `fakes.py`의 속이 다르다 | 1개 실패, `poison`의 표가 틀림 | 103개 통과, 표가 교재와 같음 |
| `KINDS`, `rewrite`, `DECLINED`, `main`이라는 이름이 없다 | 4개 실패 | 103개 통과 |

- `check agent08` 전체 확인을 다시 돌려 통과했다. 인수 테스트 1929개, 저장소의 테스트 388개이고 12분 걸렸다.
- 유료 API는 부르지 않았다. 8-5절은 이번에도 재지 않았다.
