# 2장 「작업 시나리오 평가셋」 실습 검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

교재 순서대로 진행하면 **2-2절에서 주문 조회가 막힌다.** 선택 실습인 **9-3절에서는 첫 질문부터 검색에 실패한다.** 이 두 문제와 학습자가 앞서 만든 코드에 따라 발생하는 오류 두 가지를 구분했다.

## 교재 순서와 제공 자료에서 확인한 오류

### 1. 2-2절과 3-1절에서 아직 만들지 않은 상태 채점기를 불러온다

[2-2절](ch02.md#L295)의 `uv run python -m agent02.look`과 `uv run python -m agent02.look C-1001`이 모두 다음 오류로 멈춘다.

```text
ImportError: cannot import name 'state' from 'agent'
```

[look.py 14행](ch02/agent02/look.py#L14)에서 `state`를 불러오지만, [0절에서 복사하는 파일](ch02/agent/)에는 `state.py`가 없다. 학습자는 [7-2절](ch02.md#L881)에서야 이 파일을 만든다. 모듈을 불러오는 시점에 실패하므로 `state.snapshot()`을 쓰지 않는 고객별 조회와 수거 자리 조회도 실행되지 않는다.

**수정 제안** — 교재 제공 파일 `look.py`의 14행을 `from agent import scenario`로 바꾸고, [39행](ch02/agent02/look.py#L39)에서 이미 열린 SQLite 연결로 행 수만 센다. 다음 코드로 교체한 임시 사본에서 교재와 같은 표 15개의 행 수, C-1001의 주문 5건, 12월 10일 오전 수거 잔여 2자리를 확인했다.

```python
tables = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
counts = []
for (name,) in tables:
    count = con.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
    counts.append(f"{name} {count}줄")
print(f"시작 데이터의 판 {scenario.snapshot_id()} · 오늘은 2026-12-09(수)\n표: " + ", ".join(counts))
```

### 2. 9-3절의 실제 모델 실행에 필요한 질문 벡터가 없다

[9-3절](ch02.md#L1177)의 첫 시험 명령은 `agent-v1 --only t06 --repeats 1`로 패딩 환불 접수를 확인한다. [0절](ch02.md#L164)의 `file/bge-m3`와 기본 검색 방식 `always`를 쓰면 도우미는 모델을 부르기 전에 질문 벡터부터 찾는다.

[RAG 인계 절차](../rag-vibe-lab/ch11.md#L1101)대로 모은 벡터에서 [약속 11-4](../lab-kit/contracts.md#L1287)의 방식으로 질문 키를 대조했다. 기존 2판 질문은 41개 모두 있었지만, **개발용 고객 시나리오 22개의 첫 질문은 t06을 포함해 한 개도 없었다.** 첫 질문에 대응하는 교재의 질문 다듬기 기록도 없어서 원문으로 검색하게 된다.

이때 `rag-v9`와 `agent-v1`은 검색 중 `EmbedError`가 발생해 생성 모델을 부르지 않고 `status="error"`를 반환한다. 작업 기록은 남아도 접수 단계까지 가지 못한다. [검색 실패 인수 테스트](../lab-kit/acceptance/rag09/test_rag09_runs.py#L100)와 [두 버전의 검색 약속](../lab-kit/contracts.md#L2278)에서 확인할 수 있다.

**수정 제안** — 교재에 개발용 대본의 첫말과 후속 발화에 필요한 질문 벡터를 추가로 제공한다. [기존 벡터 병합 명령](../rag-vibe-lab/ch04/more_vectors.py)을 실행한 뒤 실행 폴더로 다시 복사하도록 안내한다. 1장에서 이미 복사한 학습자도 갱신해야 한다. 2장 시작 저장소를 새로 받은 경우에는 복사할 원본도 없으므로 [1장 0절 ④](ch01.md#L147)의 벡터·색인 복원부터 안내한다.

## 학습자가 만든 코드에 따라 발생하는 오류

### 3. 4-4절의 `agent.multi`가 약속에 없는 두 번째 인자를 넘긴다

[약속 4-2](../lab-kit/contracts.md#L427)대로 `load_cases(path=None)`를 구현한 경우, [multi.py 48행](ch02/agent/multi.py#L48)의 `load_cases(PATH, Multi)`에서 아래 오류가 발생한다. [4-4절](ch02.md#L537)의 두 명령이 모두 같은 줄에서 멈춘다.

```text
TypeError: load_cases() takes from 0 to 1 positional arguments but 2 were given
```

**수정 제안** — `multi.py`에서 `load_cases` 가져오기를 빼고 `load()`가 직접 `Multi`로 읽게 한다. 다음 코드로 개발용 16문항의 기본 집계와 공지 연결 후 m12·m13의 판정이 교재와 일치했다.

```python
def load() -> list[Multi]:
    lines = PATH.read_text(encoding="utf-8").splitlines()
    return [Multi.model_validate_json(line) for line in lines if line.strip()]
```

### 4. 9-1절의 승인 확인 명령이 실행기의 내부 클래스에 의존한다

[약속 23-6](../lab-kit/contracts.md#L2360)과 [인수 테스트](../lab-kit/acceptance/agent02/test_agent02_run.py#L9)는 `run_tasks()`로 실행한다. 반면 [wired.py 13행](ch02/agent02/wired.py#L13)은 `Attempt`를 직접 가져와 [43행](ch02/agent02/wired.py#L43)에서 인자 네 개로 생성한다. 실행기를 함수로만 만든 경우 인수 테스트를 통과해도 `uv run python -m agent02.wired`에서 다음 오류가 난다.

```text
ImportError: cannot import name 'Attempt' from 'agent.task_run'
```

**수정 제안** — [7-3절](ch02.md#L889)의 구현 요청문에 다음 한 줄을 더하면 제공 코드와 연결하는 데 필요한 호출 방법이 명확해진다.

> `agent02/wired.py`에서 쓰는 `Attempt(target, scenario, customer, db_path).run()`을 제공해 줘. 반환값은 한 시도의 `approvals`, `turns`, `changes`가 든 딕셔너리야.

## 검증 범위

교재 제공 자료 7개의 지문이 확인 도구와 일치했다. 별도 배포되는 1장 완성본이 없어 Python 3.12 임시 환경에서 앞 장의 필요한 함수만 대역으로 두고 1·3·4번의 오류를 재현했다. 2번은 제공 벡터와 질문, 검색 실패 시 동작을 대조했다. 전체 `check agent02`와 유료 API 호출은 실행하지 않았다.

세 층의 채점과 재시도 집계는 기존 가짜 실행 네 개와 A·B 예제로 확인할 수 있어 추가 학습 예제는 필요하지 않다.

---

## 처리 결과

의견 4건을 모두 재현했고 모두 반영했다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`7938198`)의 것이고, 아래 링크는 고친 판의 것이다.

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 2-2절과 3-1절에서 아직 없는 `state`를 불러온다 | 7절에서 만드는 파일을 모두 뺀 저장소로 확인했다. 교재의 시험 저장소에는 `state.py`가 이미 있어 놓쳤다 | 반영. [`look.py`](ch02/agent02/look.py#L39)가 열린 연결로 줄 수를 센다. 출력은 전과 같다 |
| 2. 9-3절에 질문 벡터가 없다 | 앞 과정의 벡터와 색인으로 찾고 생성 모델만 가짜로 두었다. `rag-v9`와 `agent-v1` 모두 고객 시나리오 22개가 첫 턴에서 `error`, 모델 호출 0번이었다 | 반영. [`more-bge-m3.npz`](ch02/more-bge-m3.npz)를 더했다. 시나리오 30개의 첫말과 뒷말 61개다. [9-3](ch02.md#L1181)에 복원, 병합, **실행 폴더로 다시 복사**하는 순서를 적었다. 1장에서 쟀더라도 해야 한다고 밝혔다 |
| 3. `agent.multi`가 약속에 없는 인자를 넘긴다 | `load_cases(path=None)`로 바꾼 저장소에서 확인했다 | 반영하고 범위를 넓혔다. [`load()`](ch02/agent/multi.py#L55)가 직접 읽는다. 아래 "더 찾은 것"을 본다 |
| 4. `agent02.wired`가 내부 클래스에 의존한다 | `Attempt`의 이름을 바꾼 저장소에서 확인했다 | 다르게 반영. 요청문에 클래스를 더하지 않고 [`wired.py`](ch02/agent02/wired.py#L28)가 약속에 있는 `run_tasks()`로 돌려 기록을 읽게 했다. 학습자가 만들 것이 늘지 않고, 9-3에서 쓸 바로 그 길을 확인한다 |

### 더 찾은 것

- **3번과 같은 문제가 더 있었다.** 교재의 파일이 약속에 없는 이름 `Strict`, `check_words`, `Case2`(`evalset.py`), `compact`, `has_key`(`grading.py`), `CORRECTION`(`assistant.py`)도 불러왔다. 학습자의 코드에 없으면 1-1절과 4-1절의 첫 명령부터 멈춘다. 함께 쓰는 것을 [`agent/words.py`](ch02/agent/words.py)로 따로 주고, 2판의 문항은 `load_version("v2")`로 읽는다. [약속 23-1](../lab-kit/contracts.md#L2314)에 "교재의 파일은 이 약속에 있는 이름만 불러온다"를 적었다.
- **승인이 이어지지 않은 실행기에서 `wired.py`가 오류로 죽었다.** 이 명령이 찾아야 할 바로 그 경우다. 이제 `묻지 않았다`와 `연결이 틀렸다. 기준을 재지 않는다`를 보여 준다.
- **LLM 고객과 내가 쓴 시나리오는 교재의 벡터로 잴 수 없다.** 말이 미리 정해져 있지 않다. [5-1](ch02.md#L622)과 [문제 해결 표](ch02.md#L1381)에 적었다.
- **질문 다듬기도 되지 않는다.** 미리 만들어 둔 기록에 시나리오의 말이 없어 원문으로 찾는다. 두 버전에 똑같이 걸리므로 견줄 수는 있다. [9-3의 읽는 법](ch02.md#L1249)과 재는 조건에 넣었다.
- 9-3이 쓰는 `--only`, `--repeats`, `--label` 같은 명령의 인자가 약속에 없었다. [23-6](../lab-kit/contracts.md#L2374)~23-8에 더했다.

### 확인한 범위

- macOS, Python 3.12에서 확인했다. Windows에서는 실행하지 않았다.
- **7절을 하기 전의 저장소**에서 `agent02.claimed`, `agent02.look`(네 가지), `agent.scenario`, `agent.multi`(두 가지)가 모두 돌고, 견주어 본 세 명령의 출력이 고치기 전과 같다.
- **약속에 없는 이름을 모두 바꾼 저장소**에서 2장의 인수 테스트 56개와 가짜 실행 4개가 통과하고, `agent02.wired`는 `agent-v1`과 `v6`에서 모두 0건, 1건, 0건이다. 승인 함수를 일부러 빼면 `연결이 틀렸다`로 끝난다.
- 벡터는 앞 과정과 같은 방법(`BAAI/bge-m3`)으로 계산했다. 2판의 질문 41개를 다시 계산해 앞 파일과 견주니 유사도가 모두 0.9999998 이상이다. 더한 뒤에도 색인의 판은 `4ca0b9011271`이다.
- 벡터를 더한 뒤 같은 조건으로 다시 돌리니 고객 시나리오 22개가 두 버전 모두 끝까지 갔다(48턴, 검색 실패 0). 확인용을 넣은 30개에서도 검색 실패가 없다. 확인용의 결과는 보지 않았다.
- `check agent02`가 통과했다. 인수 테스트 1,475개와 저장소의 테스트 258개다. 앞 장의 수와 결과는 바뀌지 않았다.
- **유료 API는 부르지 않았다.** 9-3의 표는 여전히 비어 있다. `live run`은 사람이 터미널에서만 실행할 수 있어, 9-3의 네 줄 가운데 병합과 색인만 시험 저장소에서 돌려 보았다.
