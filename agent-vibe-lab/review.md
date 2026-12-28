# 7장 「저장·중단·재개」 재검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

커밋 `de31d07`의 처리 결과와 수정된 교재를 확인했다. **추가 의견은 두 건이다.** 두 경우 모두 앞 장을 어떻게 구현했는지에 따라 발생한다.

## 1. 5-3절에서 날짜 객체를 쓰는 경우 안내대로 한 줄을 지우면 `d`가 사라진다

[라우터 예제](ch07.md#L697)는 날짜를 문자열로 받으면 정상 동작한다. 그런데 [바로 아래 안내](ch07.md#L708)에 따라 `date` 객체를 돌려주는 함수에서 `d = date.fromisoformat(day)` 줄만 빼면 다음 줄에서 `d.month`를 읽을 수 없다. “내일 오전”이 들어 있는 [6-1절 반품 요청](ch07.md#L739)으로 재현했다.

```text
NameError: name 'd' is not defined
```

**수정 제안** — 5-3절의 안내 문장 하나만 다음과 같이 바꾼다.

> 날짜 객체를 돌려주는 함수라면 `d = date.fromisoformat(day)`를 `d = day`로 바꾼다.

[6장 라우터](ch06.md#L421)를 7장 예제로 감싸 작은 그래프에서 실행했다. 위와 같이 바꾸면 문자열을 받는 원래 예제와 날짜 객체를 받는 예제 모두 “내일”, “금요일”, “다음 주 목요일”, 날짜 없는 취소 요청, 읽기를 건너뛴 턴에서 같은 값이 저장됐다.

## 2. 1-3절에서 별도 커서로 접수하면 커밋 전에 꺼지지 않는다

[1-3절 명령](ch07.md#L237)을 실행했다. `shop.connect_rw()`로 연 연결과 접수 SQL은 그대로 두고, 실행하는 줄만 바꿨다.

| 접수하는 줄 | 종료 코드 | 접수 | 시도 | 반영 |
|---|---:|---:|---:|---:|
| `con.execute(sql, args)` | 9 | 0 | 1 | 0 |
| `con.cursor().execute(sql, args)` | 0 | 1 | 0 | 0 |

둘째 경우는 커밋이 끝나 접수까지 남았다. [6-2절 인수 테스트](../lab-kit/acceptance/agent07/test_agent07_cut.py#L29)도 준비 단계에서 `AssertionError: 정해 둔 순간에 꺼지지 않았다`로 멈췄다.

[교재의 끊기 도구](ch07/agent/cuts.py#L38)는 `con.execute()`에서 접수 시도를 기록한다. `con.cursor()`는 `__getattr__`을 거쳐 원래 SQLite 커서를 돌려준다. 이 커서가 실행한 접수는 `Watched.execute()`를 지나지 않아 [커밋 시점](ch07/agent/cuts.py#L63)에도 `_before`가 `None`으로 남는다.

**수정 제안** — 교재 제공 `cuts.py`에서 `Watched.execute()`를 아래 세 메서드로 바꾼다. 학습자가 앞 과정의 `tools.py`를 고칠 필요가 없다.

```python
    def _attempt(self, sql):
        if FILING.search(sql):
            self._before = self._rows()
            self._note("시도")

    def execute(self, sql, *rest):
        self._attempt(sql)
        return self._con.execute(sql, *rest)

    def cursor(self):
        watch = self

        class Cursor(sqlite3.Cursor):
            def execute(self, sql, *rest):
                watch._attempt(sql)
                return super().execute(sql, *rest)

        return self._con.cursor(factory=Cursor)
```

이 변경을 임시 사본에 적용했다. 별도 커서로 실행해도 커밋 전과 뒤 모두 종료 코드가 9였고, 접수는 각각 0건과 1건이었다. 연결에서 직접 실행하는 경우와 별도 커서를 쓰는 경우 모두 `test_agent07_cut.py`의 10개 테스트가 통과했다.

## 재검증 범위

- 이전 검토에서 제안한 `changed` 오류 문구는 대화 기록을 바꿀 수 있어 철회한다. [수정된 안내](ch07.md#L676)대로 앞 과정의 문구를 그대로 쓰는 것이 [6장과의 비교 기준](../lab-kit/contracts.md#L2685)에 맞다.
- Python 3.12.16, LangGraph 1.3.5, langgraph-checkpoint-sqlite 3.2.0으로 실행했다. 학습자의 6장 완성본이 이 저장소에 없어 앞 장 코드와 평가 대상은 임시 폴더의 최소 구현을 사용했다.
- 수정된 `talk.py`와 인수 테스트는 `target.system()` 없이 실행됐다. 소문자 `INSERT OR IGNORE`, 따옴표로 감싼 표 이름, 직접 호출한 `commit()`도 연결의 `execute()`로 실행하면 정상적으로 끊겼다.
- 새로 추가한 [23시간째 승인 후 2시간 뒤 재개](ch07.md#L821)는 만료 안내와 접수 0건을 확인했다. [8-2절](ch07.md#L1029)에서 작업 폴더로 돌아온 뒤 9-1절 첫 명령도 실행됐다.
- 7장 인수 테스트 67개 중 끊기 10개와 시나리오 5개를 실행했다. 전체 `check agent07`과 유료 API 실습은 실행하지 않았다.

## 처리 결과

의견 두 건을 모두 반영했다. 2번은 제안보다 넓게 고쳤다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`de31d07`)의 것이고, 아래 링크는 고친 판의 것이다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 날짜 객체를 쓰는 경우 안내대로 한 줄을 지우면 `d`가 사라진다 | 날짜 객체를 돌려주는 함수로 바꾸고 그 줄을 지우니 적어 주신 `NameError`가 났다. 인수 테스트와 내 테스트 80개 가운데 20개가 실패했다(준비하다 멈춘 것 포함) | 반영. [5-3절의 안내](ch07.md#L708)를 제안하신 문장으로 바꿨다 |
| 2. 별도 커서로 접수하면 커밋 전에 꺼지지 않는다 | 적어 주신 대로 시도 0, 반영 0이고 `정해 둔 순간에 꺼지지 않았다`로 멈췄다 | 반영. [`cuts.py`](ch07/agent/cuts.py#L68)의 커서도 접수를 알아본다. 앞 과정의 `tools.py`는 고치지 않는다 |

### 함께 고친 것

2번을 고치면서 **접수는 맞는데 끊는 도구 때문에 실패하는 구현**을 더 찾아보았다. 셋을 재현했고 모두 `정해 둔 순간에 꺼지지 않았다`로 멈췄다. 앞의 둘은 2번처럼 접수를 놓친 것이고, 셋째는 도구 안에서 `TypeError`가 난 것이다. 함께 고쳤다.

| 앞 과정의 구현 | 고친 곳 |
|---|---|
| `executemany()`로 접수한다 | [`executemany()`](ch07/agent/cuts.py#L65)도 같은 곳을 지난다 |
| `with`나 `commit()` 대신 `execute("COMMIT")`으로 끝낸다. 교재가 `BEGIN IMMEDIATE`를 직접 쓰므로 짝을 맞추기 쉽다 | [`COMMIT`과 `END`](ch07/agent/cuts.py#L26)도 커밋으로 본다 |
| 쓰기 도구 안에서 `con.row_factory`를 정한다 | 감싼 것에만 달리고 진짜 연결에는 닿지 않아, 줄을 열 이름으로 읽지 못했다. [진짜 연결에 단다](ch07/agent/cuts.py#L42) |

- 인수 테스트 [`test_waiting_is_not_working`](../lab-kit/acceptance/agent07/test_agent07_wait.py#L51)이 컴퓨터가 바쁠 때 **맞는 구현에서도** 한 번 실패했다(`0.78 < 0.6`). 일한 시간이 0.6초를 넘지 않는지 보고 있었다. 이제 전체 걸린 시간에서 기다린 0.6초가 빠졌는지 본다. 테스트의 수는 67개 그대로다.
- [약속 28-1](../lab-kit/contracts.md#L2736)과 [문제 해결 표](ch07.md#L1506)에 커서로 실행했는지도 가리지 않는다고 적었다.

**7장을 이미 시작했다면** 확인 도구를 새로 받아 `add agent07`을 다시 하고, `cuts.py`를 다시 복사한다.

### 확인한 범위

- macOS, Python 3.12, langgraph 1.3.5, langgraph-checkpoint-sqlite 3.2.0에서 확인했다. Windows에서는 실행하지 않았다.
- 교재의 구현과, 앞 장을 다르게 만든 사본 열하나(커서, `executemany()`, 커서로 `COMMIT`, 도구가 정한 `row_factory`, 날짜 객체, 지난번의 여섯)에서 7장의 인수 테스트 67개와 내 테스트 13개가 모두 통과했다. 답할 때만 만료를 보는 구현은 여전히 실패한다.
- 11-1절의 결함 13개를 다시 쟀다. 표의 수는 그대로다.
- `check agent07` 전체 확인을 다시 돌려 통과했다. 인수 테스트 1826개, 저장소의 테스트 377개다.
- 유료 API는 부르지 않았다. 실제 모델로 하는 9절은 이번에 다시 하지 않았다.
