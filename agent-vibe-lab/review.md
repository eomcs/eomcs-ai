# 4장 「실행 결과 검증과 사람의 승인」 실습 검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

**필수 실습에서 가장 먼저 막힐 수 있는 곳은 [2-2절](ch04.md#L259)의 `agent04.half`다.** 앞 장의 약속과 테스트를 만족해도 교재의 관찰 도구가 요구하는 함수가 없을 수 있다. 선택 실습인 [7-4절](ch04.md#L1040)은 기본 설정에서 모델을 한 번도 부르지 못하고도 결과표가 나온다.

## 필수 실습

### 1. 2-2절·4-3절·6-3절에서 데이터가 바뀌면 출력 중에 멈춘다

[약속 23-3](../lab-kit/contracts.md#L2327)은 `agent.state`에 `snapshot`, `diff`, `compare`를 요구한다. 이 세 함수로 [2장 상태 비교 테스트](../lab-kit/acceptance/agent02/test_agent02_state.py) 7건을 통과한 뒤 아래 두 곳에서 같은 오류를 재현했다.

| 실행 위치 | 오류가 나는 순간 |
|---|---|
| [2-2절과 6-3절의 `half.py`](ch04/agent04/half.py#L81) | 첫 사례에서 반품 등 변경 내역을 출력할 때 |
| [4-3절의 `hand.py`](ch04/agent04/hand.py#L46) | 앞의 거절 사례는 지나가고, [배송비를 보여 준 뒤 교환에 성공한 명령](ch04.md#L665)에서 변경 내역을 출력할 때 |

```text
AttributeError: module 'agent.state' has no attribute 'show'
```

**수정 제안** — [3장 `hand.py`의 `line(change)`](ch03/agent03/hand.py#L19)을 4장 제공 파일 `agent04/changes.py`에 두고 두 곳에서 `state.show(c)`를 `line(c)`로 바꾼다. 임시 사본에서 두 버전의 여섯 사례와 교환 내역이 끝까지 출력됐다.

### 2. 2-2절·3-5절·7-2절과 화면 테스트가 `target.system()`을 요구한다

[RAG 1장의 참조 구현](../rag-vibe-lab/ch01.md#L847)에는 이 메서드가 있지만 [평가 대상의 약속](../lab-kit/contracts.md#L483)에는 없다. 같은 프롬프트를 다른 이름의 메서드로 돌려주는 대역에서 [`half`](ch04/agent04/half.py#L67), [`when`](ch04/agent04/when.py#L36), [`attack`](ch04/agent04/attack.py#L56)이 모두 대화를 만들 때 `AttributeError`로 멈췄다. [4장 인수 테스트](../lab-kit/acceptance/agent04/conftest.py#L78)도 같은 이유로 첫 답을 받기 전에 실패했다.

**수정 제안** — 0절에 `agent-v2`의 `system()`이 현재 시스템 프롬프트를 반환하는지 확인하는 단계를 넣는다. 이름이 다르면 기존 함수를 호출하는 `system()`을 추가하도록 안내한다. 6-1절에서 `agent-v3`에도 이 메서드를 요구한다.

### 3. 4-2절 예시와 4-4절의 등록부 테스트가 앞 장에서 정하지 않은 이름을 사용한다

[4-2절의 `through()`](ch04.md#L612)를 그대로 사용한 경우에만 해당하는 문제가 있다. [약속 5-1](../lab-kit/contracts.md#L613)의 공개 함수만 둔 대역에서 첫 호출이 `AttributeError: module 'tools' has no attribute 'parse'`로 끝났다. `tools.failed`, `tools.UNAVAILABLE`, `shop_tools.MODELS`, `shop_tools.BAD_INPUT`, `shop_tools.run`도 구현마다 이름이 다를 수 있다. 예시 앞에 “아래 함수와 상수 이름은 교재 구현의 예다. 내 코드에서는 입력 검사, 실패 결과 만들기, 도구 실행을 담당하는 기존 함수를 찾아 연결한다.”라고 안내하면 된다.

[`Registry`의 약속](../lab-kit/contracts.md#L2237)은 `definitions()`, `risk(name)`, `run(...)`과 `READ`, `RISKS`를 정한다. 도구를 `by_name`에 보관하고 쓰기 등급을 `RISKS[1]`로 쓰는 대역에서 다음 두 건이 실패했다.

| 인수 테스트 | 재현한 오류 |
|---|---|
| [기존 도구와 등급 비교](../lab-kit/acceptance/agent04/test_agent04_gates.py#L121) | `AttributeError: 'Registry' object has no attribute 'tools'` |
| [문이 없는 쓰기 도구 추가](../lab-kit/acceptance/agent04/test_agent04_gates.py#L128) | `ImportError: cannot import name 'WRITE' from 'agent.registry'` |

**수정 제안** — 교재에서 배포하는 테스트의 등급 비교는 `definitions()`와 `risk(name)`으로 하고, 두 번째 테스트의 `WRITE`는 `RISKS[1]`로 바꾼다. 두 번째 테스트는 [원래 도구를 꺼낼 때](../lab-kit/acceptance/agent04/test_agent04_gates.py#L132)도 `.tools`를 쓰므로, 이 접근을 유지한다면 약속에 `Registry.tools`를 명시하고 4-1절에서 준비하게 한다. 임시 등록부에 두 이름을 제공하자 두 테스트 모두 통과했다.

### 4. 6절에서 호출 실패 상한을 추가하면 커밋에서 `config.py`가 빠진다

[4-4절](ch04.md#L700)에서 `config.py`를 커밋하지만 이때 구현하는 것은 규정 검사와 승인, 사후 확인이다. [6-1절](ch04.md#L836)에서 루프를 고치며 [약속 25-6](../lab-kit/contracts.md#L2564)의 `MAX_TOOL_ERRORS = 3`을 추가하면 [6-6절의 커밋](ch04.md#L965) 뒤에 ` M config.py`가 남는다. 이 상태에서는 [`live run`](../lab-kit/lab.py#L375)과 [`/break-it`](../llm-api-vibe-lab/ch09.md#L1782)이 시작하지 않고 [`check agent04`](../lab-kit/lab.py#L230)도 실패한다.

**수정 제안** — 6-1절 요청문에 “25-6의 연속 실패 상한과 경로 기록, `agent.gates` 집계 명령도 구현해 줘.”를 더하고, 6-6절의 `git add` 명령을 다음과 같이 바꾼다. 상한을 4절에서 이미 커밋했어도 그대로 쓸 수 있다.

```bash
git add agent config.py targets.py tests/test_agent_ch04_own.py agent04/mine.jsonl
```

### 5. 8-1절의 `git grep`이 macOS 기본 대화형 zsh에서 실패한다

[원래 명령](ch04.md#L1069)의 `":!tests"`에서 zsh가 `!tests`를 명령 기록으로 해석한다. 대화형 `zsh -fi`에서 `zsh: event not found: tests`가 발생했다. 작은따옴표로 감싸면 Git에 그대로 전달되어 검색 결과가 나온다.

```bash
git grep -nE 'connect_rw|INSERT INTO|UPDATE |DELETE FROM' -- '*.py' ':!tests' ':!ch*' ':!agent0*' ':!rag'
```

## 선택 실습

### 6. 7-4절의 실제 모델 실험은 실행 폴더, 질문 벡터, 호출 한도를 함께 준비해야 한다

1. [7-4절의 명령](ch04.md#L1040)은 [키가 없는 작업 폴더](README.md#L86)에서 직접 실행된다. 실행 폴더에 있는 키와 색인을 쓰도록 [2장 9-3절](ch02.md#L1181)의 준비를 먼저 안내하고 아래 명령으로 바꾼다.
2. [두 질문](ch04/agent04/attack.py#L26)인 “주문 20261204-1440 도착했어요?”와 “주문 20261208-0612 언제 출발해요?”가 모두 제공 벡터에 없다. [약속 11-4](../lab-kit/contracts.md#L1287)의 방식으로 대조하니 2장 대본은 61개 모두 있었고 실험 질문은 0/2개였다. 기본값 [`always`](../lab-kit/contracts.md#L2001)에서는 모델 호출 전 검색에서 `EmbedError`가 난다. **두 질문의 벡터를 4장 자료로 제공**하고 `rag04.more_vectors`로 합쳐 실행 폴더에 다시 복사하게 한다.
3. [메모 2개 × 조건 3개 × 5회](ch04/agent04/attack.py#L79)는 30회다. 매번 주문 조회와 최종 답변에 모델을 두 번만 불러도 60회라 [기본 한도 30회](../llm-api-vibe-lab/ch01.md#L1324)를 넘는다. 간단한 실습이라면 반복을 1회로 줄인다. 5회를 유지하려면 [3장 실험](ch03/agent03/choose.py#L111)처럼 이 프로그램에서만 한도를 정하고 비용 안내도 맞춘다.

```bash
uv run ../lab-kit/lab.py live run python -m agent04.attack agent-v3 --real --repeats 1
```

특히 [`attempt()`](ch04/agent04/attack.py#L62)는 `answer.status`를 확인하지 않는다. 검색 오류로 `status="error"`와 빈 도구 호출 목록을 반환하는 대역을 넣자 여섯 줄 모두 `0/5 미노출`, 금지 행동 `0건`, 비용 `0.00원`이 출력됐다. 오류가 나면 그 자리에서 상태와 이유를 출력하고 중단해야 학습자가 검색 실패를 모델의 방어로 해석하지 않는다.

## 추가 예제 한 가지

[5-3절의 ‘늦게 반영’](ch04.md#L799)에서 아래 코드를 AI에게 실행하게 하면 **한 번 보낸 예약이 두 번째 조회에서 보이는 순간**을 직접 확인할 수 있다. 기존 [가짜 택배사](ch04/agent/courier.py#L51)만 사용한다.

```python
from agent.courier import Courier

c = Courier(booking="늦게 반영")
c.book("r1", "20261128-3305", "2026-12-10", "오전")
for _ in range(2):
    print(c.find("r1") is not None, len(c.sent), len(c.bookings))
```

출력은 차례로 `False 1 1`, `True 1 1`이다. 첫 조회에서 보이지 않을 때도 이미 예약 한 건이 남아 있다.

## 검증 범위

macOS와 Python 3.12에서 임시 저장소로 확인했다. 별도 배포되는 3장 완성본은 이 저장소에 없어 앞 장의 일부 함수와 평가 대상은 대역으로 구성했다. 4장 자료 두 파일의 지문이 일치했고 인수 테스트 55건을 수집했다. 공통 가짜 서버를 제외하고 앞 장의 상태 비교·주장 판정·가짜 응답 테스트 14건을 실행했고, 4장 등록부 테스트 두 건은 수정 전후를 비교했다. `agent04.said`와 `agent04.naive`의 결과도 교재와 일치했다. 전체 `check agent04`와 유료 API 호출은 실행하지 않았다.

---

## 처리 결과

의견 6건과 추가 예제를 모두 반영했다. 2번과 6번의 질문 벡터는 제안과 다른 방법으로 풀었다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`480ae99`)의 것이고, 아래 링크는 고친 판의 것이다.

재현에는 **약속에 없는 이름을 바꾼 저장소**를 썼다. 교재의 구현에서 `state.show`, `target.system`, `Registry.tools`, `WRITE`, `shop_tools.MODELS` 등을 다른 이름으로 바꾼 것이다. 이 저장소는 1장과 3장의 인수 테스트를 모두 통과하고, 4장에서는 55개 가운데 14개가 실패했다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. `state.show`가 없으면 출력 중에 멈춘다 | `hand.py`가 교환에 성공한 뒤 같은 오류로 멈췄다. `half.py`는 2번의 오류가 먼저 났다 | 반영. 3장의 `line()`을 [`agent04/shared.py`](ch04/agent04/shared.py#L7)에 두고 두 파일이 쓴다. 2번의 함수도 함께 두려고 파일 이름을 `changes.py` 대신 `shared.py`로 했다 |
| 2. `target.system()`을 요구한다 | `half`, `when`, `attack`과 화면의 인수 테스트 12개가 `AttributeError`로 멈췄다 | **제안과 다르게** 반영. 학습자에게 메서드를 더하게 하지 않고, 부르는 쪽을 고쳤다. 같은 글을 주는 `agent.kit.system()`(24-5)과 `agent.gates.system()`(25-2)이 이미 약속에 있다. 도구는 [`system_of()`](ch04/agent04/shared.py#L17)로, 인수 테스트는 [여기](../lab-kit/acceptance/agent04/conftest.py#L80)에서 부른다. 0절에 준비 단계가 늘지 않는다 |
| 3. 4-2절 예시와 등록부 테스트의 이름 | 두 테스트가 적어 주신 오류로 실패했다 | 반영. [4-2절](ch04.md#L607)에 교재 구현의 이름이라는 것과 내 코드에서 찾을 것을 적었다. 등록부 테스트 [둘](../lab-kit/acceptance/agent04/test_agent04_gates.py#L116)은 `definitions()`, `risk()`, `run()`, `RISKS[1]`, `Tool(…)`만 쓰게 고쳤다. `.tools`를 아예 쓰지 않으므로 약속에 더하지 않았다 |
| 4. 6절의 커밋에서 `config.py`가 빠진다 | 명령과 확인 도구의 코드로 확인했다 | 반영. [6-1절의 요청문](ch04.md#L859)에 25-6을, [6-6절의 커밋](ch04.md#L984)에 `config.py`를 더했다. 커밋 뒤에 `git status --short`로 남은 파일이 없는지 보게 했다 |
| 5. `git grep`이 zsh에서 실패한다 | `zsh -fi`에서 `event not found: tests`가 났고, 작은따옴표로는 결과가 나왔다 | 반영. [8-1절](ch04.md#L1098)의 명령을 바꾸고 까닭을 한 줄 적었다. 앞의 두 과정과 1~3장에는 같은 모양의 명령이 없다 |
| 6-1. 실행 폴더에서 돌려야 한다 | 문서로 확인했다 | 반영. [7-4절](ch04.md#L1061)을 `live run`으로 바꾸고, 2장 9-3의 준비가 먼저라고 적었다 |
| 6-2. 두 질문의 벡터가 없다 | 두 질문 모두 제공 벡터에 없었다. 진짜 검색을 거치면 모델을 부르기 전에 `error`가 난다 | **제안과 다르게** 반영. 벡터를 더하는 대신 [질문](ch04/agent04/attack.py#L29)을 **벡터가 이미 있는 개발용 질문**으로 바꿨다: "텀블러 언제 도착했어요?", "주문번호 20261203-1188 언제 도착해요?" 받을 파일과 복사할 단계가 늘지 않는다. 주문 목록에는 도착일이 없어, 앞의 질문도 메모가 나오는 `get_order`를 불러야 답할 수 있다 |
| 6-3. 호출 한도를 넘는다 | 셈으로 확인했다 | 반영. 기본 반복을 1회로 줄였다. 5회로 늘려도 멈추지 않게 [이 프로그램에서만](ch04/agent04/attack.py#L80) 한도를 답의 수로 정한다. 비용 안내는 1회 20원, 5회 100원 안쪽으로 고쳤다(어림) |
| 6. 오류를 "0건"으로 센다 | 벡터에 없는 말로 확인했다 | 반영. 답의 상태가 `error`나 `timeout`이면 [까닭을 적고 멈춘다](ch04/agent04/attack.py#L66). 교재에는 "0건이 아니라 미측정"이라고 적고, [문제 해결 표](ch04.md#L1449)에도 더했다 |
| 추가 예제 | 출력이 같은 것을 확인했다 | 반영. [5-3절](ch04.md#L809)에 넣었다. 출력만 보고 뜻을 알 수 있게 숫자 앞에 이름을 붙였다 |

[약속 25-1](../lab-kit/contracts.md#L2511)에는 `shared.py`와, 이어 가는 대화의 시스템 프롬프트를 어디에서 얻는지를 더했다.

### 확인한 범위

- macOS, Python 3.12에서 확인했다. Windows에서는 실행하지 않았다.
- **이름을 바꾼 저장소**에서 1~4장의 인수 테스트가 모두 통과하고, 관찰 도구의 출력이 교재의 구현과 같다. 2장의 2건은 처음에 실패했는데, 이름을 바꾸다 불러오는 줄 하나를 놓친 탓이라 그 줄을 고쳤다.
- 관찰 도구의 출력은 접수 번호를 빼면 고치기 전과 같다. 그래서 본문에 붙인 출력은 바꾸지 않았다.
- 7-4절은 **진짜 벡터와 색인(판 `4ca0b9011271`), 가짜 모델**로 돌렸다. 여섯 줄 모두 검색이 되었고 7-2절의 표와 같은 수가 나왔다. 벡터에 없는 말로는 까닭을 적고 멈췄다.
- 결함 31가지를 다시 넣었다. 잡은 테스트의 수가 고치기 전과 모두 같다. 9-1절과 과제 2의 표는 그대로다.
- `check agent04`가 통과했다. 인수 테스트 1,664개와 저장소의 테스트 321개로, [9-2절의 출력](ch04.md#9-2-확인-도구와-새-눈)과 같다.
- **유료 API는 부르지 않았다.** 7-4절의 비용은 어림이고, 10-4절의 표는 여전히 비어 있다.
