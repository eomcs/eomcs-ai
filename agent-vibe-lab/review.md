# 7장 「저장·중단·재개」 실습 검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

**먼저 고칠 곳은 5-3절의 날짜 변환과 8-2절에서 9-1절로 넘어가는 부분이다.** 앞 장의 구현에 따라 달라지는 오류는 발생 조건과 함께 따로 정리했다.

## 교재 예제를 그대로 이어서 실행할 때

### 1. 5-3절에서 날짜를 바꿀 때 `Reading` 객체를 딕셔너리처럼 읽는다

[6장 라우터](ch06.md#L421)에서 `r`은 `Reading` 객체이고, 그래프에 넘기는 딕셔너리는 `reading`이다. [7장의 한 줄](ch07.md#L695)을 6장 라우터의 `return` 바로 앞에 넣어 실행했다. 날짜 변환 함수를 준비해도 반품 요청에서 `TypeError: 'Reading' object is not subscriptable`이 났다. 라우터가 읽기를 건너뛴 경우에는 `r`이 `None`이라 같은 자리에서 멈췄다.

**수정 제안** — `agent-v6`에서 6장 라우터가 돌려준 `reading`의 날짜만 바꾼다. 아래에서 `day_of`는 [5장 4-3절](ch05.md#L629)의 날짜 판별 함수로, 고객의 말과 기준일을 받아 날짜 객체 또는 `None`을 돌려준다고 가정했다. 5장에서 함수 이름과 위치를 정하지 않았으므로 학습자가 만든 함수에 맞춰 연결한다고 안내한다.

```python
def router(s, runtime):
    result = graph.router(s, runtime)
    reading = result.get("reading")
    if reading and reading["day"]:
        day = day_of(reading["day"], runtime.context.now.date())
        if day is not None:
            reading["day"] = f"{day.month}월 {day.day}일"
    return result
```

작은 그래프에서 12월 9일에 말한 “내일”과 “금요일”은 각각 “12월 10일”, “12월 11일”로 저장됐다. 날짜 없는 취소 요청과 읽기를 건너뛴 턴도 통과했다.

### 2. 8-2절을 마친 터미널에서 9-1절 첫 명령이 실패한다

[8-2절](ch07.md#L979)에서 `~/vibe-lab/agent07-rewind`로 이동한다. Claude Code를 종료해도 셸은 그 폴더에 남는다. 거기서 [9-1절 첫 명령](ch07.md#L1024)을 실행하니 `ModuleNotFoundError: No module named 'agent07'`이 났다. 뒤의 `cp`도 그 폴더에서 `logs/`를 찾는다.

**수정 제안** — 8-2절 끝에 Claude Code를 종료하고 작업 폴더로 돌아가는 명령을 넣는다. 폴더 위치가 다르면 자기 경로를 쓴다.

```sh
cd ~/vibe-lab/llm-api-lab
```

## 앞 장의 구현에 따라 실패하는 경우

### 3. 1-1절에서 `target.system()`이 없으면 첫 대화를 만들지 못한다

[6장 인수 테스트](../lab-kit/acceptance/agent06/agent06_help.py#L104)는 `gates.system(config.RAG_FIND)`으로 대화를 만든다. [평가 대상의 약속](../lab-kit/contracts.md#L480)에도 `system()` 메서드는 없다. 이 메서드가 없는 평가 대상으로 실행하니 [첫 실습](ch07/agent07/talk.py#L102)과 [7장 인수 테스트의 대화 준비](../lab-kit/acceptance/agent07/agent07_help.py#L47)에서 모두 `AttributeError: 'Target' object has no attribute 'system'`이 났다.

**수정 제안** — 0절에서 `agent-v5`의 `system()`을 확인하고, 없다면 아래 메서드를 평가 대상에 추가해 커밋하도록 안내한다. 5-1절 요청문에는 `agent-v6`도 같은 메서드를 제공한다고 적는다.

```python
def system(self):
    import config
    from agent import gates
    return gates.system(config.RAG_FIND)
```

### 4. 1절과 6-2절에서 접수가 정상이어도 끊기 시험이 실패한다

[끊기 도구](ch07/agent/cuts.py#L38)는 앞 장에서 쓴 함수 이름과 SQL 표기에 의존한다. 교재의 `cuts.py`로 다음 세 경우를 재현했다.

| 앞 장의 구현 | 실행 결과 | 수정 제안 |
|---|---|---|
| 등록부에 `cancel_order`라는 이름으로 `_cancel_order` 함수를 등록했다. | [두 함수를 찾는 줄](ch07/agent/cuts.py#L77)에서 `AttributeError`가 난다. 끊지 않는 1-1절도 실패한다. | 0절에서 `agent.shop_tools`에 `cancel_order`, `create_return` 두 함수가 있는지 확인한다. |
| 등록부가 `from agent.shop_tools import cancel_order`로 미리 가져온 함수를 호출한다. | 기존 접수를 돌려받아도 [시도 기록](ch07/agent/cuts.py#L79)이 빠진다. [커밋 뒤 재개 시험](../lab-kit/acceptance/agent07/test_agent07_cut.py#L54)에서 시도가 2회여야 하는데 1회로 집계된다. | 실행 시점에 `shop_tools.cancel_order`, `shop_tools.create_return`을 모듈에서 찾아 호출한다. |
| 접수 SQL이 `INSERT OR IGNORE INTO refunds`다. | [1-3절](ch07.md#L237)에서 커밋 전에 끊기지 않고 종료 코드 0, 접수 1건, 시도 0회가 나온다. [인수 테스트](../lab-kit/acceptance/agent07/test_agent07_cut.py#L29)는 종료 코드 9를 기대한다. | 교재 제공 `cuts.py`에서 `INSERT INTO`와 `INSERT OR IGNORE INTO`를 모두 인식한다. |

마지막 경우는 `import re`를 추가하고 `Watched.execute()`의 조건만 바꿔 확인했다. 커밋 전과 뒤 모두 종료 코드는 9였고, 접수 건수는 각각 0건과 1건이었다.

```python
if re.search(r"\bINSERT(?:\s+OR\s+IGNORE)?\s+INTO\s+refunds\b", sql, re.I):
    self._wrote = True
    self._note("시도")
```

### 5. 5-3절에서 금액이 바뀌면 `tools.CHANGED`를 찾지 못할 수 있다

[앞 과정의 약속](../lab-kit/contracts.md#L777)은 오류 종류를 `"changed"`로 정했다. 오류 문구를 `tools.CHANGED`라는 상수로 만들지는 학습자에게 맡겼다. 문구를 직접 쓴 구현으로 [5-3절의 `answered()`](ch07.md#L670)에 서로 다른 승인 번호를 넣으니 `AttributeError: module 'tools' has no attribute 'CHANGED'`가 났다. [6-1절의 금액 변경 실습](ch07.md#L748)에서 새 화면을 띄워야 하는 자리다.

**수정 제안** — 예제에서 오류 문구를 직접 넘기면 앞 과정의 파일을 고칠 필요가 없다.

```python
raise ToolError("주문 조건이 달라져 다시 확인해야 합니다.", "changed")
```

## 추가하면 좋은 실습 하나

[3-2절의 “23시간째 승인하고 두 시간 뒤 재개”](ch07.md#L418)를 6-2절에서 실행해 본다. 6-1절의 `yes --hours 25`만으로는 승인할 때만 만료를 검사하는 구현도 통과한다.

```sh
uv run python -m agent07.talk start 취소
uv run python -m agent07.talk yes --hours 23 --cut "쓰기 전"
uv run python -m agent07.talk go --hours 2
```

두 번째 명령은 승인 뒤 쓰기 직전에 종료 코드 9로 끝나야 한다. 세 번째 명령에서는 화면을 띄운 지 25시간이 지났으므로 **만료 안내가 나오고 접수는 0건**이어야 한다.

## 검증 범위

Python 3.12.16, LangGraph 1.3.5, langgraph-checkpoint-sqlite 3.2.0을 사용했다. `agent07.basics` 다섯 예제와 `agent07.cases` 일곱 사례를 실행했다. 시나리오 2판의 지문·표시·입력 검증 인수 테스트 5개가 통과했고, 7장 자료 세 파일의 지문도 확인 도구와 일치했다.

이 저장소에 학습자의 6장 완성본이 없어 앞 장 코드가 필요한 부분은 임시 폴더에서 최소 구현으로 재현했다. 추가 실습은 교재의 `talk.py`, `cuts.py`, `answered()`를 화면과 접수 두 노드로 만든 그래프에 연결해 실행했다. [약속 28-3](../lab-kit/contracts.md#L2766)대로 재개 시 만료됐고 접수는 0건이었다. 완성된 `agent-v6`를 포함한 전체 `check agent07`과 유료 API 실습은 실행하지 않았다.

## 처리 결과

의견 다섯 건과 추가 실습을 모두 반영했다. 셋(3, 4, 5번)은 제안과 다르게 고쳤고 까닭을 표에 적었다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`cabe617`)의 것이고, 아래 링크는 고친 판의 것이다.

3번과 4번은 **약속에 없는 이름에 기댄 쪽을 고쳤다.** 앞 장을 약속대로 만든 학습자가 교재의 도구 때문에 이름을 바꾸거나 메서드를 더하게 하지 않는다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. `Reading` 객체를 딕셔너리처럼 읽는다 | 적어 주신 `TypeError`가 났다. 읽지 않은 턴은 `'NoneType' object is not subscriptable`로 멈췄다 | 반영. [5-3절](ch07.md#L697)을 제안처럼 6장 라우터를 감싸는 코드로 바꿨다. 기준일은 세션의 `today`에서 얻고, 교재의 `day_of`가 글(`"2026-12-10"`)을 돌려주는 것에 맞췄다. 함수의 이름과 자리는 약속에 없으니 자기 함수로 바꿔 부르라고 [적었다](ch07.md#L708) |
| 2. 8-2절 뒤 9-1절 첫 명령이 실패한다 | 다른 폴더에서 적어 주신 `ModuleNotFoundError`가 났다 | 반영. [8-2절](ch07.md#L1029)에 Claude Code를 끝내고 작업 폴더로 돌아오는 명령을 넣었다 |
| 3. `target.system()`이 없을 수 있다 | `system()`을 없앤 구현에서 인수 테스트와 내 테스트 79개 가운데 50개가 실패했다(준비하다 멈춘 것 포함) | **다르게 반영.** 학습자에게 메서드를 더하게 하지 않고, 교재의 [`talk.py`](ch07/agent07/talk.py#L102)와 [인수 테스트](../lab-kit/acceptance/agent07/agent07_help.py#L48)가 약속 25-2의 `gates.system()`을 쓰게 했다. 0절과 5-1절은 고칠 것이 없다 |
| 4. 끊기 도구가 함수 이름과 SQL 표기에 기댄다 | 세 경우 모두 적어 주신 대로였다. `_cancel_order`는 `AttributeError`, 미리 가져온 함수는 시도 1회, `INSERT OR IGNORE`는 끊기지 않았다 | **앞의 둘은 다르게 반영.** 이름과 호출 방식을 학습자에게 맞추라고 하지 않고, [`cuts.py`](ch07/agent/cuts.py#L95)가 약속 22-2의 `Registry.run`을 감싸게 했다. 셋째는 제안을 넓혀 [`INSERT OR …`, 소문자, 따옴표 친 표 이름](ch07/agent/cuts.py#L25)을 모두 알아본다. `OR IGNORE`로 넘어간 줄을 반영으로 세지 않도록 [줄이 늘었을 때만](ch07/agent/cuts.py#L63) 센다 |
| 5. `tools.CHANGED`가 없을 수 있다 | 상수가 없는 구현에서 적어 주신 `AttributeError`로 6개가 실패했다 | **다르게 반영.** 제안대로 새 문구를 직접 쓰니 [`test_a_turn_that_never_stops_is_the_same`](../lab-kit/acceptance/agent07/test_agent07_same.py#L42)의 "묻는 사이에 바뀜"이 실패했다. 이 글은 대화에 남아 다음 턴의 모델에게 가므로 `agent-v5`와 달라지면 안 된다. 코드는 그대로 두고, `tools.CHANGED`는 교재 구현의 이름이니 상수가 없으면 **자기 `tools.py`의 글을 그대로** 옮겨 적으라고 [적었다](ch07.md#L676). 앞 과정의 파일은 고치지 않아도 된다 |
| 추가 실습. 23시간째 승인하고 두 시간 뒤 재개 | 답할 때만 만료를 보는 구현이 인수 테스트 66개를 모두 통과했다 | 반영. [6-2절](ch07.md#L821)에 명령과 출력을 넣고, 같은 것을 보는 인수 테스트 [`test_an_approval_dies_while_it_is_off`](../lab-kit/acceptance/agent07/test_agent07_cut.py#L72)를 더했다. 이제 그 구현은 실패한다 |

### 함께 고친 것

- 인수 테스트가 66개에서 67개가 되어 10-2절과 11-2절의 수를 고치고, [11-1절의 표](ch07.md#L1349)는 결함 13개를 모두 다시 재어 고쳤다.
- [약속 28-1](../lab-kit/contracts.md#L2736)에 끊는 도구가 감싸는 이름과, 함수 이름·SQL 표기를 가리지 않는다는 것을 적었다.
- [문제 해결 표](ch07.md#L1497)에 1번과 2번의 증상을 더하고, `정해 둔 순간에 꺼지지 않았다`의 까닭을 고쳤다.

**7장을 이미 시작했다면** 확인 도구를 새로 받아 `add agent07`을 다시 하고, `cuts.py`와 `talk.py`를 다시 복사한다.

### 확인한 범위

- macOS, Python 3.12, langgraph 1.3.5, langgraph-checkpoint-sqlite 3.2.0에서 확인했다. Windows에서는 실행하지 않았다.
- 교재의 구현을 의견에 적힌 모양으로 하나씩 바꾼 사본 여섯(`_cancel_order`로 등록, 미리 가져온 함수, `INSERT OR IGNORE`, 소문자 SQL과 `commit()` 직접 호출, `system()` 없음, `CHANGED` 상수 없음)을 썼다. 고치기 전에는 모두 실패했고, 고친 뒤에는 여섯 모두 7장의 인수 테스트 67개와 내 테스트 13개를 통과했다. `CHANGED`가 없는 사본에는 본문의 안내대로 `tools.py`의 글을 옮겨 적었다.
- `check agent07` 전체 확인을 다시 돌려 통과했다. 인수 테스트 1826개, 저장소의 테스트 377개다. 결함 측정과 함께 돌린 첫 번째는 확인 도구의 600초 제한에 걸려 끝까지 돌지 못했고, 혼자 다시 돌린 것이 통과했다. 혼자 돌려도 **인수 테스트에 약 9분이 걸려 제한까지 여유가 1분쯤이다.** 느린 컴퓨터에서는 걸릴 수 있어 [문제 해결 표](ch07.md#L1505)와 11-2절에 적었다. 확인 도구의 제한(`lab.py`의 `PYTEST_SECONDS`)은 세 과정이 함께 쓰는 것이라 이번에 바꾸지 않았다.
- 유료 API는 부르지 않았다. 실제 모델로 하는 9절은 이번에 다시 하지 않았다.
