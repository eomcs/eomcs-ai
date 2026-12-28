# 5장 「흐름 설계: 워크플로와 에이전트」 실습 검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

**먼저 [7-2절](ch05.md#L949) 끝에 `agent05/mine.jsonl`을 커밋하는 명령을 추가해야 한다.** 교재 순서대로 진행하면 선택 실습을 건너뛰어도 9절의 검증이 막힌다. 그 밖에 본문의 두 코드 예시를 연결할 때 생기는 오류 1건과 앞 장의 구현에 따라 생기는 오류 3건을 재현했다.

## 1. 7-2절에서 만든 파일이 남아 9절 검증이 실패한다

[7-2절](ch05.md#L949)에서 대화 다섯 개를 저장한 뒤 [8-1절](ch05.md#L991)의 명령대로 기준 파일 두 개를 커밋했다. `git status --short`에 다음 줄이 남았다.

```text
?? agent05/mine.jsonl
```

| 실습 | 영향 |
|---|---|
| [7-3절](ch05.md#L956)과 [10-3절](ch05.md#L1169)의 선택 실습 | [`live run`](../lab-kit/lab.py#L375)이 “작업 폴더에 커밋하지 않은 변경이 있다”라며 API를 부르기 전에 멈춘다. |
| [9-1절](ch05.md#L1015)의 결함 넣기 | [앞 과정에서 만든 `/break-it`](../llm-api-vibe-lab/ch10.md#L1010)은 `git status --short`에 한 줄이라도 나오면 시작하지 않는다. |
| [9-2절](ch05.md#L1052)의 필수 검사 | [확인 도구](../lab-kit/lab.py#L230)가 `커밋하지 않은 변경: agent05/mine.jsonl`을 실패 사유로 기록한다. 테스트가 모두 통과해도 [최종 판정은 실패](../lab-kit/lab.py#L311)다. |

**수정 제안** — 7-2절에서 직접 만든 파일의 `fake` 칸을 지운 직후 다음 명령을 넣는다. 8절까지 미루면 7-3절이 먼저 막힌다.

```sh
git add agent05/mine.jsonl
git commit -m "라우터를 확인할 대화 다섯 개"
git status --short
```

마지막 명령의 출력이 비어 있으면 된다. 임시 저장소에서 커밋한 뒤 `live run`이 미커밋 검사 다음 단계로 넘어가는 것까지 확인했다.

## 2. 4-4절의 테스트가 올바른 전이도 찾지 못한다

[4-2절의 `Path.go()`](ch05.md#L561)는 `[앞, 뒤]`를 리스트로 저장한다. [4-4절의 테스트](ch05.md#L623)는 `(앞, 뒤)` 튜플을 만든다. `go(r, **given).moves`가 `Path.moves`를 그대로 돌려주면 첫 줄부터 실패한다.

```text
AssertionError: assert ('주문 확인', '사유') in [['주문 확인', '사유']]
```

**수정 제안** — `ROWS[move]`는 튜플 키로 조회하고, 전이 기록을 확인하는 줄만 바꾼다. [교재의 인수 테스트](../lab-kit/acceptance/agent05/test_agent05_flow.py#L104)처럼 기록을 튜플로 맞추면 된다.

```python
assert move in [tuple(m) for m in go(r, **given).moves]
```

3-5절의 전이 18개를 각각 출발 상태에서 한 번씩 실행해 비교했다. 원래 비교식은 18개 모두 실패했고, 자료형을 맞추면 18개 모두 통과했다. 별도의 `go()` 도우미가 이미 튜플로 바꿔 준다면 이 오류는 발생하지 않는다.

## 앞 장의 구현에 따라 달라지는 오류

[약속 26-1](../lab-kit/contracts.md#L2594)은 교재 파일과 인수 테스트가 약속에 있는 이름만 사용한다고 안내한다. 아래 세 곳은 학습자가 앞 장에서 어떤 이름과 자료형을 선택했는지에 따라 실행 결과가 달라진다.

### 3. 2-2절의 `agent05.walk`가 다섯 길을 읽기 전에 멈춘다

[약속 22-6](../lab-kit/contracts.md#L2284)에는 `agent.paths.rows`가 없다. JSONL을 읽는 함수를 다른 이름으로 둔 구현에서 [2-2절](ch05.md#L252)의 명령을 실행하면 [`walk.py`의 import](ch05/agent05/walk.py#L12)에서 바로 멈춘다. [2-3절](ch05.md#L308)과 [5-3절](ch05.md#L719)도 같은 모듈을 쓴다.

```text
ImportError: cannot import name 'rows' from 'agent.paths'
```

**수정 제안** — `walk.py`에서 해당 import를 지우고 아래 함수를 둔다. 기존 `json`과 `Path`를 그대로 쓸 수 있다. 이 도구가 읽는 파일은 작업 기록이나 교재의 다섯 길이므로 별도 경로 파일을 찾는 `paths.load()`를 호출할 필요가 없다.

```python
def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]
```

임시 사본에서 다섯 길이 모두 출력됐다. `--moves`로 실행하면 교재처럼 3번에 ✗ 네 개, 4번에 한 개가 나왔고 5번에는 없었다.

### 4. 6-5절에서 라우터 오류를 시험하는 두 테스트가 도우미를 부르기 전에 실패한다

[라우터 테스트 두 건](../lab-kit/acceptance/agent05/test_agent05_router.py#L30)은 `fakes.ok(...)`와 `fakes.error(...)`로 만든 응답을 그대로 넘긴다. [`Talk.say()`](../lab-kit/acceptance/agent05/conftest.py#L68)는 응답의 종류를 알아내려고 `step[0]`을 읽는다. [앞 과정의 약속 2-4](../lab-kit/contracts.md#L205)는 `FakeAPI`에 응답을 넘기는 방법만 정했고, 응답의 첫 칸에 상태 코드를 넣도록 정하지 않았다.

일반 응답을 `Reply` 데이터 클래스로 만든 대역으로 실행하니 두 테스트 모두 아래 예외로 멈췄다. 이때는 라우터가 실패한 뒤 에이전트가 답하는지까지 도달하지 못한다.

```text
TypeError: 'Reply' object is not subscriptable
```

**수정 제안** — 교재의 `Talk.say()`에 `raw_first=False` 키워드 인자를 더한다. 위 두 테스트에서만 `raw_first=True`로 호출하고, 첫 응답은 `one()`을 거치지 않고 그대로 `FakeAPI`에 넘긴다. 임시 사본에서 두 테스트 모두 이 방식으로 응답을 전달했다.

### 5. 10-1절의 `agent05.compare`가 네 흐름의 표를 출력하지 못한다

[약속 23-7](../lab-kit/contracts.md#L2386)에 맞춰 집계 함수의 이름을 정해도 [비교 명령](ch05.md#L1100)이 실패할 수 있다. [2장의 집계 테스트](../lab-kit/acceptance/agent02/test_agent02_tally.py) 6건을 통과하는 대역에 가짜 기록 네 개를 넣고, 한 곳씩 고치며 다음 오류를 확인했다.

| 실패 위치 | 재현한 오류 | 수정 제안 |
|---|---|---|
| [개발용 선별](ch05/agent05/compare.py#L20) | `agent.tally`에 `split`이 없어 `AttributeError` | `dev = [s for s in scenario.load(meta["scenarios"]) if not s.holdout]`로 고른다. |
| [지문 계산](ch05/agent05/compare.py#L26)과 [유형별 집계](ch05/agent05/compare.py#L31) | `Case`에 `scenario`가 없어 `AttributeError` | 지문과 유형은 `dev`의 시나리오에서 읽는다. `wins`와 `grades`도 약속에 없으므로 [달라진 시나리오 출력](ch05/agent05/compare.py#L79)까지 아래의 건수를 쓴다. |
| [비율 출력](ch05/agent05/compare.py#L39) | `agent.tally`에 `ratio`가 없어 `AttributeError` | `compare.py`에서 분자와 분모를 `성공 수/실행 수`로 표시한다. [기준 판정](ch05/agent05/compare.py#L50)도 같은 함수를 쓴다. |

시나리오별 성공 수와 유효한 실행 수는 2장의 `total()`에서 바로 얻을 수 있다.

```python
by_id = {s.id: s for s in dev}
stats = {key: tally.total({key: case}).runs for key, case in cases.items()}
```

`by_id[key].kind`가 유형이고 `stats[key]`가 `(성공 수, 유효한 실행 수)`다. 임시 사본에서 이 값으로 바꾸니 네 열이 출력됐고, 가짜 기록에서는 흐름을 고르지 않고 끝났다.

## 추가 예제 제안 하나

[4-2절](ch05.md#L565) 뒤에서 **금지된 전이가 실패한 직후 상태가 어디에 남는지** 한 번 보여 주면 좋다. [3-5절의 표](ch05.md#L408)를 쓴 예다. 모델이나 데이터베이스 없이 실행할 수 있다.

```python
from agent.flow import NoWay, Path

p = Path()
p.go("사유")
p.go("가능 판정")
try:
    p.go("접수")
except NoWay:
    print("막힌 뒤", p.at)

for state in ("금액 확정", "승인 대기", "접수"):
    p.go(state)
print("통과한 길", " → ".join([p.moves[0][0], *(b for _, b in p.moves)]))
```

```text
막힌 뒤 가능 판정
통과한 길 주문 확인 → 사유 → 가능 판정 → 금액 확정 → 승인 대기 → 접수
```

금지된 전이는 상태도 기록도 바꾸지 않는다. 두 번째 줄은 전이표가 허용한 순서만 보여 준다. 실제 고객의 승인을 확인하고 반품을 저장하는 일은 4장의 문을 거쳐야 한다.

## 검증 범위

macOS와 Python 3.12에서 임시 Git 저장소를 사용했다. `lab.py add agent05`로 인수 테스트 47건을 수집했고, 5장 자료 다섯 파일의 지문을 확인했다. 교재의 전이표와 `Path` 예시로 구성한 구현에서 전이표 인수 테스트 7건이 통과했다. 가짜 라우터 응답 20건을 대역으로 읽었을 때 교재와 같은 16건이 일치했다.

이 저장소에는 별도 배포하는 4장 완성본이 없어 필요한 부분만 대역으로 구성했다. 집계와 전이표 테스트는 공통 가짜 서버 없이 실행했다. 전체 `check agent05`, 실제 에이전트의 네 흐름별 점수, 유료 API 호출은 검증하지 않았다.

---

## 처리 결과

의견 5건과 추가 예제를 모두 반영했다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`5fbd44f`)의 것이고, 아래 링크는 고친 판의 것이다.

재현에는 **약속에 없는 이름을 바꾼 저장소**를 썼다. 교재의 구현에서 `paths.rows`, `tally.split`, `tally.ratio`, `Case`의 `scenario`, `wins`, `grades`를 다른 이름으로 바꾸고, `fakes`의 응답을 첨자로 읽을 수 없는 `Reply` 객체로 바꾼 것이다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 7-2절의 `mine.jsonl`이 커밋되지 않아 9절이 막힌다 | 확인 도구의 `uncommitted()`가 이 파일을 잡는 것을 확인했다. `live run`과 `/break-it`이 멈추는 것은 코드와 문서로 확인했다 | 반영. [7-2절](ch05.md#L992)에 제안하신 커밋을 넣고 까닭을 적었다. [7-3절](ch05.md#L1007)에 이 파일을 따로 재는 방법을, [문제 해결 표](ch05.md#L1389)에 증상을 더했다 |
| 2. 4-4절의 비교식이 리스트와 튜플을 견준다 | 교재의 구현은 `go()` 도우미가 이미 튜플로 바꾸고 있어 통과했다. 본문에는 그 도우미의 설명이 없어, 본문만 보고 만들면 적어 주신 오류가 난다 | 반영. [4-4절](ch05.md#L657)의 비교식을 제안대로 바꾸고, `go(…)`가 하는 일과 튜플로 맞추는 까닭을 적었다 |
| 3. `agent05.walk`가 `paths.rows`를 찾는다 | 적어 주신 `ImportError`로 멈췄다 | 반영. [`walk.py`](ch05/agent05/walk.py#L18)에 제안하신 함수를 두었다 |
| 4. 라우터 오류를 시험하는 두 테스트가 `step[0]`을 읽는다 | 47개 가운데 그 두 개만 적어 주신 `TypeError`로 실패했다 | 반영. [`Talk.say()`](../lab-kit/acceptance/agent05/conftest.py#L63)에 `raw_first`를 더하고 [두](../lab-kit/acceptance/agent05/test_agent05_router.py#L33) [테스트](../lab-kit/acceptance/agent05/test_agent05_router.py#L40)에서만 쓴다. 응답의 모양을 살피는 코드는 지웠다 |
| 5. `agent05.compare`가 `tally`의 안쪽 이름을 쓴다 | `tally.split`에서 `AttributeError`로 멈췄다 | 반영. 제안대로 유형과 지문은 시나리오에서, 건수는 `total()`에서 [읽는다](ch05/agent05/compare.py#L18). "k번을 채웠는가"도 약속에 없는 `measured` 대신 `total()`의 분모로 본다. 유효한 실행이 하나도 없는 유형은 `0/0` 대신 "미측정"으로 나온다 |
| 추가 예제 | 출력이 같은 것을 확인했다 | 반영. [4-2절](ch05.md#L568)에 넣었다. 파일을 저장소 안에 만들면 1번과 같은 문제가 생겨 **저장소 밖에** 두고 돌리게 했다. 아무도 승인하지 않았는데 `접수`에 닿는다는 점을 짚어, 표는 차례를 보고 문은 조건을 본다는 설명으로 이었다 |

### 함께 고친 것

1번과 같은 까닭으로 9절이 막힐 수 있는 자리가 둘 더 있었다.

- [5-2절](ch05.md#L748): 그림을 맞추다 명세를 고치면 커밋하는 명령이 없어 `specs/agent-ch05.md`가 남았다. 커밋을 넣었다.
- [7-1절](ch05.md#L958): `git add`에 `tests`가 없어, 두 흐름의 테스트를 더하면 남았다. `tests`를 더했다.

### 고치지 않고 남긴 것

4번과 같은 문제가 **4장의 인수 테스트에도 한 곳** 있다. [`agent04/conftest.py`](../lab-kit/acceptance/agent04/conftest.py#L90)가 `step[0]`을 읽어, 이름을 바꾼 저장소에서 `test_a_broken_ending_still_tells_the_facts`가 같은 `TypeError`로 실패한다. 5장의 `check agent05`도 앞 장의 테스트를 함께 돌리므로 이런 구현에서는 통과하지 못한다. 이미 4장을 마친 사람의 인수 테스트가 원본과 달라지는 변경이라 이번 검토의 범위에 넣지 않았다.

### 확인한 범위

- macOS, Python 3.12에서 확인했다. Windows에서는 실행하지 않았다.
- **이름을 바꾼 저장소**에서 5장의 인수 테스트 47개가 모두 통과한다. 1~3장은 고치기 전에도 모두 통과했고, 4장은 위의 한 개만 실패한다.
- 두 저장소에서 `agent05.walk`(다섯 길, `--moves`, 내 기록)와 `agent05.compare`(가짜 기록 넷, 기준에 견주기)의 출력이 고치기 전과 글자까지 같다. 그래서 본문에 붙인 출력은 바꾸지 않았다. 기준에 견주는 시험은 가짜 기록에 진짜라고 표시를 바꿔 넣은 것이다.
- 결함 17가지를 깨끗한 폴더에서 다시 넣었다. 실패한 테스트의 수가 9-1절과 과제 2의 표와 모두 같다. 고친 테스트 둘은 라우터 호출의 실패를 세지 않는 결함을 전처럼 잡는다.
- 교재의 구현에서 `check agent05`가 통과했다. 인수 테스트 1,711개와 저장소의 테스트 356개로, [9-2절의 출력](ch05.md#9-2-확인-도구와-새-눈)과 같은 수다.
- **유료 API는 부르지 않았다.** 7-3절과 10-3절의 비용은 여전히 어림이다.
