# 약속 파일: 모듈·함수의 이름과 입출력, 기록 형식

이 파일은 교재가 제공한다. 작업 폴더의 `docs/contracts.md`에 두고, AI 코딩 도구와 사람이 함께 읽는다. **고치지 않는다.** 확인 도구가 원본과 대조한다.

약속은 바깥에서 보이는 것만 정한다. 파일 이름, 함수의 이름과 입출력, 기록의 칸, 지켜야 할 동작이다. 안에서 어떻게 만들지는 정하지 않는다. 여기에 없는 함수는 자유롭게 더해도 된다.

| 표시 | 뜻 |
|---|---|
| **확정** | 인수 테스트가 있다. 그대로 지킨다 |
| **초안** | 뒤의 장에서 만들 것의 이름을 미리 보여 준다. 그 장의 인수 테스트와 함께 확정되며, 그때 바뀔 수 있다 |

> AI 코딩 도구에게: 지금 하는 장까지만 만든다. 뒤의 장의 이름은 겹치지 않게 피하려고 읽을 뿐, 미리 만들지 않는다. 약속과 명세(`specs/`)가 어긋나거나 약속대로 만들 수 없으면 고치지 말고 물어본다.

## 0. 모든 장의 규칙

| 규칙 | 까닭 |
|---|---|
| 모델 이름·단가·한도는 `config.py`에만 둔다. 값을 지어내지 않는다 | 흩어지면 바꿀 때 빠뜨린다. AI는 학습한 뒤에 바뀐 값을 모른다 |
| 앱의 LLM 호출은 `llm.py`의 함수(9장부터는 `portable.py`의 제공사도)로만 한다 | 한도·기록·비용이 한 곳을 지난다. 실험 코드(`chNN/`)는 예외다 |
| **모르는 값은 `None`(기록에는 `null`)이다. 0이나 빈 목록으로 적지 않는다** | "돈이 들지 않았다"와 "얼마인지 모른다"는 다르다 |
| 권한에 관한 값(고객, 오늘 날짜, 데이터베이스)은 코드가 정한다. 도구의 인자로 받지 않는다 | 모델이 쓴 값은 남의 것을 가리킬 수 있다 |
| 실패를 정상 답으로 바꾸지 않는다. 잘림·거부·오류는 이름이 남는다 | 조용한 실패가 가장 늦게 발견된다 |
| 키, 원본 사진·PDF의 데이터, 저장한 대화는 Git에도 기록에도 남기지 않는다 | |
| 진짜 API를 부르는 테스트에는 `live` 표시를 한다. 평소의 `uv run pytest`는 이 테스트를 돌리지 않는다 | 표시가 없는 테스트가 외부로 요청하면 확인 도구가 막고 실패로 센다 |
| 뒤의 장은 이름과 칸을 **더하기만** 한다. 새 매개변수에는 기본값을 둔다 | 앞 장의 인수 테스트가 계속 통과해야 한다 |

바꾸거나 없애야 하는 약속은 맨 끝 "바뀌는 약속"에 까닭과 함께 적는다.

**환경** — Python 3.12 이상, uv, `anthropic==2.20.0`(API 버전 2026-10-21), pytest. SDK는 `pyproject.toml`에 `==`로 고정하고 `uv.lock`을 커밋한다. 이 SDK의 HTTP 라이브러리는 `httpx`가 아니라 `httpx2`다.

**이름 규칙**

| | LLM API 활용 | RAG | 에이전트 개발 |
|---|---|---|---|
| 명세 | `specs/ch05.md` | `specs/rag-ch05.md` | `specs/agent-ch05.md` |
| 인수 테스트(교재 제공) | `tests/acceptance/ch05/` | `tests/acceptance/rag05/` | `tests/acceptance/agent05/` |
| 실험 코드 | `ch05/` | `rag05/` | `agent05/` |
| 제품 코드 | 저장소 맨 위의 모듈 | 패키지 `rag/` | 패키지 `agent/` |
| 도우미의 버전 | `v0`~`v6` | `rag-v1`~ | `agent-v1`~ |

직접 만든 테스트는 `tests/`에 두고 `tests/acceptance/`에는 아무것도 더하지 않는다.

---

## 1장. 호출 모듈과 도우미 v0 — 확정

### 1-1. `config.py`

| 이름 | 뜻 |
|---|---|
| `HERE` | 저장소의 맨 위 폴더(`Path`) |
| `MODEL` | 기본 모델. 환경 변수 `LAB_MODEL`이 있으면 그 값 |
| `PRICES` | 모델 → `{"input": …, "output": …}`. 100만 토큰당 미국 달러 |
| `PRICES_CHECKED_ON` | 단가를 공식 가격표에서 확인한 날(`"YYYY-MM-DD"`) |
| `USD_TO_KRW` | 원화로 어림할 때 쓰는 환율 |
| `MAX_TOKENS`, `MAX_TOKENS_LIMIT` | 호출 하나의 기본 최대 출력 토큰, 넘으면 보내지 않는 값 |
| `MAX_CALLS_PER_RUN` | 프로그램을 한 번 실행할 때 보낼 수 있는 호출 수 |
| `LOG_PATH` | 호출 기록. `HERE / "logs" / "calls.jsonl"` |
| `LOG_TEXT` | 원문을 기록에 남길지. 환경 변수 `LAB_LOG_TEXT`가 `0`이면 거짓, 없으면 참 |

- `.env`를 읽는 곳은 `config.py`뿐이다(`python-dotenv`). 이미 있는 환경 변수는 덮어쓰지 않는다. `.env`가 없어도 불러올 수 있어야 한다.
- 다른 모듈은 `import config`로 불러 `config.LOG_PATH`처럼 쓴다. `LOG_PATH`, `LOG_TEXT`, `PRICES`, `MAX_CALLS_PER_RUN`은 **쓸 때마다** `config`에서 읽는다. 다른 이름으로 복사해 두지 않는다.

### 1-2. `llm.py`의 함수

```python
def call(messages: str | list[dict], *, system: str | None = None, model: str | None = None,
         max_tokens: int = config.MAX_TOKENS, purpose: str = "", **params) -> CallResult
def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float
def get_client() -> anthropic.Anthropic
class CallLimitError(Exception)
```

- `model`을 생략하면(`None`) **부를 때의** `config.MODEL`을 쓴다. `None`일 때만 그렇다. 빈 문자열(`""`)은 생략이 아니라 `PRICES`에 없는 모델이므로 `ValueError`로 막는다. 기본 인자에 `config.MODEL`을 적으면 모듈을 불러올 때의 값으로 굳어, 같은 프로그램 안에서 설정을 바꿔도 옛 모델로 보낸다. 이 줄은 2장에서 고쳤다("바뀌는 약속"). 2장 인수 테스트가 확인한다.
- `messages`가 글이면 사용자 메시지 하나로 바꿔 보낸다. `system`이 `None`이면 보내지 않는다. `params`(예: `output_config`)는 API에 그대로 넘긴다. `purpose`는 기록에만 쓰고 보내지 않는다.
- **보내기 전에 막는 것**: `params`의 `stream`과 `extra_body`, `PRICES`에 없는 모델, 1보다 작거나 `MAX_TOKENS_LIMIT`보다 큰 `max_tokens`는 `ValueError`. 호출 수가 `MAX_CALLS_PER_RUN`에 닿으면 `CallLimitError`. 막힌 요청은 보내지도, 기록하지도 않는다.
- 호출 수에는 **실패한 호출도** 센다. `ValueError`로 막힌 요청은 세지 않는다.
- API 오류(`anthropic.APIError`)는 기록한 뒤 **그대로 다시 던진다.** 다른 예외로 감싸거나 삼키지 않는다.
- `get_client()`는 `functools.cache`로 한 번만 만든다. 키와 주소를 코드에 적지 않고 SDK가 환경 변수(`ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`)에서 읽게 둔다. 인수 테스트는 이 주소를 가짜 서버로 바꾼다.

### 1-3. `CallResult`

고칠 수 없는 데이터 클래스(`@dataclass(frozen=True)`)다.

| 칸 | 뜻 |
|---|---|
| `text: str` | 종류가 `text`인 블록만 차례대로 이어 붙인 답. 쓸 수 없는 답이어도 받은 글은 그대로 담는다 |
| `status: str` | 아래 표 |
| `stop_reason: str \| None` | API가 준 종료 이유 그대로 |
| `model: str` | 요청한 모델 |
| `input_tokens: int`, `output_tokens: int` | 출력에는 사고 토큰이 이미 들어 있다. 비용에 두 번 더하지 않는다 |
| `thinking_tokens: int \| None` | API가 알려 주지 않으면 `None` |
| `cost_usd: float` | `PRICES`로 어림한 비용 |
| `elapsed: float` | 걸린 시간(초) |
| `request_id: str \| None` | |
| `message` | SDK의 응답 객체. 블록 목록이 필요할 때 쓴다 |
| 속성 `usable: bool` | `status`가 `ok`이고 공백이 아닌 글이 있다. **고객에게 보여도 되는가** |
| 속성 `cost_krw: float` | |

| `stop_reason` | `status` |
|---|---|
| `end_turn`, `stop_sequence` | `ok` |
| `max_tokens`, `model_context_window_exceeded` | `truncated` |
| `refusal` | `refused` |
| `tool_use` | `tool_use` |
| `pause_turn` | `paused` |
| 처음 보는 값 | `unknown` |

### 1-4. 호출 기록 `logs/calls.jsonl`

`call()` 한 번에 한 줄을 덧붙인다(SDK가 속에서 다시 시도해도 한 줄). 성공한 줄과 실패한 줄의 칸은 같다.

| 칸 | 성공 | 실패(API 오류, 연결 실패) |
|---|---|---|
| `time` | 시간대가 붙은 ISO 8601 | 같다 |
| `purpose`, `model`, `max_tokens`, `params` | 보낸 값 | 같다 |
| `system`, `messages` | 보낸 원문 | 같다 |
| `ok` | `true`: 응답을 받았다 | `false` |
| `usable`, `status`, `stop_reason`, `text` | 결과의 값 | `null` |
| `input_tokens`, `output_tokens`, `thinking_tokens`, `cost_usd`, `usage` | 결과의 값 | `null`. **비용은 0이 아니라 모름이다** |
| `elapsed`, `request_id` | 결과의 값 | 아는 만큼 |
| `error_type`, `status_code`, `error` | `null` | 예외의 이름, HTTP 상태 코드(연결 실패면 `null`), 오류 메시지 |

- `LOG_TEXT`가 거짓이면 `system`, `messages`, `text`, `error`를 `null`로 남긴다. 오류 메시지에도 보낸 글이 섞여 온다.
- 기록을 쓰지 못해도(`OSError`) 받은 답은 돌려준다.
- `params`에는 개인정보를 넣지 않는다. 원문을 끄더라도 그대로 남는다.

### 1-5. `shop.py`와 자료

| 이름 | 뜻 |
|---|---|
| `DATA_DIR`, `SQL_PATH`, `DB_PATH` | `data/`, `data/shop.sql`, `data/shop.db` |
| `reset_db()` | `shop.sql`로 데이터베이스를 처음 상태로 다시 만든다. SQL 파일이 없으면 **있던 데이터베이스를 지우기 전에** `FileNotFoundError` |
| `connect()` | **읽기 전용** 연결. 열 이름으로 값을 꺼낼 수 있다(`sqlite3.Row`) |

`data/shop.sql`, `data/handbook/`, `data/images/`는 교재의 자료다. 고치지 않는다. `data/shop.db`는 언제든 처음 상태로 되돌려도 되는 파일이다. `.gitignore`에는 `.env`, `logs/`, `data/shop.db`가 있다.

### 1-6. `assistant.py` v0

| 이름 | 뜻 |
|---|---|
| `VERSION`, `SYSTEM` | `"v0"`, 시스템 프롬프트 |
| `ask(question: str) -> CallResult` | 질문 하나를 보낸다. `purpose`는 `f"assistant-{VERSION}"` |
| `reply_text(result: CallResult) -> str` | 고객에게 보일 글. `usable`이 아니면 받은 글 대신 정해 둔 안내("고객센터"가 들어간 말) |

`uv run assistant.py "질문"`은 `reply_text()`의 글을 보여 준다.

---

## 2장. 안정적인 호출 — 확정

### 2-1. `config.py`에 더하는 이름

| 이름 | 뜻 |
|---|---|
| `TIMEOUT_SECONDS` | 한 번 시도할 때 데이터가 오지 않아도 기다리는 시간(초). 연결 말고 나머지 단계(읽기·쓰기·연결 풀)에 쓴다 |
| `CONNECT_TIMEOUT_SECONDS` | 서버와 연결될 때까지 기다리는 시간(초). `TIMEOUT_SECONDS`보다 크지 않다 |
| `MAX_RETRIES` | SDK가 다시 시도하는 횟수. **공통 실습에서는 2**(SDK의 기본값). 표 A의 요청 수와 인수 테스트의 기대값이 이 값을 전제로 한다 |
| `DEADLINE_SECONDS` | 고객의 질문 하나에 쓰는 시간 전체(초). 재시도와 대신 답하기까지 포함한다 |
| `FALLBACK_MODEL` | 기본 모델 대신 답할 모델. `PRICES`에 단가가 있어야 한다 |

- 이 이름들과 `MODEL`은 **쓸 때마다** `config`에서 읽는다(1-1과 같다).

### 2-2. `llm.py`에 더하는 것

```python
def make_client(**options) -> anthropic.Anthropic
def make_async_client(**options) -> anthropic.AsyncAnthropic
def call(messages, *, system=None, model=None, max_tokens=config.MAX_TOKENS, purpose="",
         client: anthropic.Anthropic | None = None, **params) -> CallResult
async def acall(client: anthropic.AsyncAnthropic, messages: str | list[dict], *, system: str | None = None,
                model: str | None = None, max_tokens: int = config.MAX_TOKENS, purpose: str = "",
                **params) -> CallResult
```

- `make_client()`와 `make_async_client()`가 시간 제한(`anthropic.Timeout(TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS)`)과 재시도(`max_retries=MAX_RETRIES`)를 정하는 **단 한 곳**이다. `options`로 넘긴 값이 그것을 덮어쓴다. `get_client()`는 `make_client()`로 만든다.
- **재시도는 SDK 한 층에서만** 한다. `call()`과 `acall()`은 실패한 요청을 다시 보내지 않는다. SDK가 속에서 다시 시도해도 기록은 한 줄이다(1-4).
- `call(…, client=None)`은 `client`가 없으면 `get_client()`를 쓴다.
- `call()`과 `acall()`은 `model`이 `None`이면 **부를 때의** `config.MODEL`을 쓴다(1-2). 적으면 적은 모델을 쓴다. 빈 문자열은 기본 모델로 바꾸지 않고 보내기 전에 막는다.
- `acall()`은 `call()`과 같은 검사(1-2의 보내기 전에 막는 것과 호출 수)를 거치고 같은 기록을 남긴다. 클라이언트는 부르는 쪽이 넘긴다. 여러 호출이 클라이언트 하나를 함께 쓴다.
- `acall()`이 취소되면(마감 시간) 기록을 남기고 취소를 그대로 전한다. 그 줄의 비용은 `null`이다.
- `CallResult.retries: int = 0`: SDK가 속에서 다시 시도한 횟수.
- 기록(1-4)에 `retries` 칸을 더한다. 답을 받았으면 그 횟수, 받지 못했으면 아는 만큼, 모르면 `null`. **실제로 다시 시도한 횟수**를 적는다. `MAX_RETRIES`를 옮겨 적지 않는다. 같은 529라도 서버가 다시 시도하지 말라고 하면(`x-should-retry: false`) SDK는 한 번만 보내고 횟수는 0이다.

### 2-3. `failures.py`

| 이름 | 뜻 |
|---|---|
| `OURS = "ours"` | 우리 쪽 문제. 다시 보내도 소용없다. 사람이 코드나 설정을 고친다 |
| `TEMPORARY = "temporary"` | 잠깐의 장애. 잠시 뒤 다시 하면 된다 |
| `LIMIT = "limit"` | 요청 한도 초과. 천천히 보낸다 |
| `UNUSABLE = "unusable"` | 200으로 왔지만 쓸 수 없는 답(`CallResult.usable`이 거짓). 예외가 아니다 |
| `kind_of(error: Exception) -> str` | 호출하다 난 예외의 종류. 아래 표 |

| 예외 | `kind_of()` |
|---|---|
| `EnforcedSpendLimitReachedError`(429, 월 지출 상한) | `OURS`. 부모인 `RateLimitError`보다 먼저 확인한다 |
| `RateLimitError`(429) | `LIMIT` |
| `InternalServerError`(5xx, 529 포함), `APIConnectionError`(시간 초과 포함), 파이썬의 `TimeoutError`(마감 시간) | `TEMPORARY` |
| 그 밖의 `APIError`(400, 401, 403, 404 등) | `OURS`. 모르는 API 오류는 "기다리면 된다"가 아니라 "사람이 봐야 한다"로 둔다 |
| API 오류가 아닌 예외 | 나누지 않고 **그대로 다시 던진다.** 버그다 |

- 예외의 **클래스로** 나눈다. 오류 메시지의 글자로 나누지 않는다.

### 2-4. `fakes.py`

네트워크에 나가지 않는 가짜 API. **SDK는 진짜이고 전송 계층만** `httpx2.MockTransport`로 바꾼다. `httpx`나 `respx`로 만든 가짜는 이 SDK에 듣지 않는다.

| 이름 | 뜻 |
|---|---|
| `ok(text="가짜 답", stop_reason="end_turn")` | 200 응답. `text`가 비면 `content`가 빈 목록이다 |
| `error(status, error_type, *, code=None, wait_ms=1)` | 오류 응답. `code`는 `error.details.error_code`. `wait_ms`는 `retry-after-ms` 헤더로 알려 줄 대기 시간이고(`"1"`, `"3600000"`처럼 밀리초), `None`이면 헤더를 넣지 않는다 |
| `RATE_LIMITED`, `SPEND_LIMIT`, `OVERLOADED` | 429, 월 지출 상한의 429(`enforced_spend_limit_reached`, 대기 시간을 알려 주지 않는다), 529 |
| `TIMEOUT`, `DISCONNECTED` | 응답 대신 낼 시간 초과, 연결 실패 |
| `FakeAPI(*replies, delay=0.0)` | 정해 둔 응답을 차례로 돌려주고, 다 쓰면 마지막 응답을 되풀이한다. `delay`는 비동기 클라이언트가 답하기 전에 기다리는 시간(초) |
| `FakeAPI.requests` | 받은 HTTP 요청(`httpx2.Request`)의 목록. 시간 초과나 연결 실패로 답한 요청도 들어 있다 |
| `FakeAPI.client(**options)`, `.async_client(**options)` | 이 가짜와 이야기하는 진짜 SDK 클라이언트. `llm.make_client()`·`make_async_client()`로 만들어 우리 시간 제한과 재시도가 그대로 걸린다. 실습용 가짜 키를 **직접** 넘긴다. 인증 환경 변수나 `.env`가 없는 작업 폴더에서도 가짜 답을 받는다 |

- 모델 이름을 적어도 되는 맨 위 모듈은 `config.py`와 `fakes.py`뿐이다.

### 2-5. `bulk.py`

```python
async def run_all(items, work, *, concurrency: int = 5, pacer=None) -> list
```

- `work(item)`은 코루틴 함수다. 동시에 `concurrency`개까지만 실행한다.
- 동시 실행 수가 1이면 `items`의 차례대로 한 건씩 **시작한다**.
- 동시 실행 수와 관계없이 결과는 `items`의 **차례 그대로**다. API 오류(`anthropic.APIError`)나 `TimeoutError`로 실패한 자리에는 그 예외가 들어가고 나머지는 계속한다.
- 그 밖의 예외는 결과에 넣지 않고 **드러낸다**(`ExceptionGroup`에 싸여도 된다). `asyncio.gather(…, return_exceptions=True)`처럼 버그까지 결과에 섞지 않는다.
- 계속해도 소용없는 실패(`AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `EnforcedSpendLimitReachedError`)를 만나면 **남은 일을 시작하지 않고** 그 예외를 드러낸다.
- `pacer`가 있으면 일 하나를 시작하기 전마다 `await pacer.wait()`를 한 번 부른다. 1분에 보낼 수를 고르게 하는 데 쓴다. 동시 실행 자리를 **얻은 뒤**, 일을 시작하기 **바로 전에** 기다린다. 일을 마친 뒤나 처음에 몰아서, 또는 자리를 얻기 전에 기다리면 기다린 횟수는 같아도 요청이 몰려 나간다.

### 2-6. `assistant.py` v1

| 이름 | 뜻 |
|---|---|
| `VERSION` | `"v1"`. 뒤의 장에서 오른다("바뀌는 약속") |
| `Reply(text, source, result=None, failure=None)` | 고칠 수 없는 데이터 클래스. `text`는 고객에게 보일 글. `source`는 `model`(모델의 답), `fallback`(대신 쓴 모델의 답), `notice`(정해 둔 안내). `result`는 답을 받았다면 그 `CallResult`. `failure`는 안내를 보였다면 그 이유이고 **개발자가 본다** |
| `NOTICES: dict[str, str]` | 실패의 종류 → 안내. 네 종류가 모두 있다. `ours`와 `unusable`의 안내에는 "고객센터"가 들어 있다. `temporary`·`limit`의 안내는 `ours`의 안내와 다르다. `unusable`의 안내는 `reply_text()`가 쓸 수 없는 답에 보이는 안내와 같다 |
| `async reply(client, question) -> Reply` | 고객의 질문에 답한다. API 오류와 마감 시간으로는 **예외를 내지 않는다** |

| 상황 | `reply()`가 하는 일 | `source` | `failure` |
|---|---|---|---|
| 쓸 수 있는 답 | 그 답 | `model` | `None` |
| 기본 모델이 `InternalServerError`나 `limit`인 `RateLimitError`로 실패 | `FALLBACK_MODEL`로 **한 번** 더 부른다. `MODEL`과 같으면 부르지 않는다. 이 호출의 `purpose`는 `f"assistant-{VERSION}-fallback"`(2장에서는 `assistant-v1-fallback`) | 답을 받으면 `fallback` | |
| API 오류, 마감 시간(`TimeoutError`) | `NOTICES[kind_of(e)]` | `notice` | `"종류: 예외 이름"` 예: `temporary: APIConnectionError` |
| 쓸 수 없는 답 | `NOTICES[UNUSABLE]`. `result`에 그 결과를 담는다 | `notice` | `"unusable: 상태"` 예: `unusable: truncated` |
| 그 밖의 예외(버그) | 안내로 숨기지 않고 드러낸다 | | |

- 마감 시간 `DEADLINE_SECONDS`는 기본 모델과 대신 쓸 모델의 호출을 **모두 합쳐서** 건다. 대신 쓸 모델로 바꿀 때 마감을 새로 시작하지 않는다. 기본 모델에서 쓴 시간만큼 대신 쓸 모델이 쓸 수 있는 시간이 준다.
- 고객에게 보이는 `text`에 예외 이름, 상태 코드, 오류 메시지가 들어가지 않는다.
- 기본 모델 호출의 `purpose`는 `f"assistant-{VERSION}"`. `SYSTEM`, `ask()`, `reply_text()`는 1-6 그대로 둔다.
- `uv run assistant.py "질문"`은 `reply()`로 답한다. `Reply.text`를 보여 주고, 실패해도 종료 코드는 0이다. 그 아래에 개발자용 한 줄을 보여 준다(모양은 명세가 정한다).

## 3장. 대화와 스트리밍 — 확정

### 3-1. `config.py`에 더하는 이름

| 이름 | 뜻 |
|---|---|
| `MAX_TURNS` | 대화 하나에서 주고받을 수 있는 턴 수. 다 쓰면 새 대화를 권한다 |
| `CHAT_MAX_CALLS` | 챗봇을 한 번 켜고 부를 수 있는 횟수. `chat.py`가 **켜질 때** `MAX_CALLS_PER_RUN`에 넣는다. 다른 프로그램의 한도는 그대로다 |
| `CHAT_DIR` | 저장한 대화를 두는 폴더. `HERE / "chats"`. 고객이 쓴 글이 그대로 들어 있으므로 `.gitignore`에 넣는다 |

- 이 이름들도 **쓸 때마다** `config`에서 읽는다.

### 3-2. `conversation.py`

`Conversation(system, messages=…, id=…)`은 대화 하나의 기록이다. `messages`를 생략하면 **대화마다 새 빈 목록**, `id`를 생략하면 새 ID다.

| 이름 | 뜻 |
|---|---|
| `system`, `messages`, `id` | 시스템 프롬프트, API에 보내는 모양의 메시지 목록, 저장할 때 파일 이름으로 쓰는 ID. 같은 순간에 만든 두 대화도 ID가 다르다 |
| `turns: int` | 기록에 든 턴의 수(답의 수) |
| `request(question) -> list[dict]` | 기록 뒤에 이번 질문을 붙인 **새 목록**. 기록은 바꾸지 않는다 |
| `add_turn(question, content) -> None` | 끝까지 받은 턴을 더한다. 질문은 `{"role": "user", "content": question}`, 답은 `{"role": "assistant", "content": [블록…]}` |
| `add_stopped_turn(question, shown) -> None` | 고객이 스스로 멈춘 턴을 더한다. 답의 자리에는 고객에게 **보여 준 글만** 텍스트 블록 하나로 넣는다. 보여 준 글이 없으면(공백뿐이어도) 아무것도 더하지 않는다 |
| `save(folder) -> Path` | `folder / f"{id}.json"`에 UTF-8 JSON으로 저장한다. 폴더가 없으면 만든다. `id`, `system`, `messages` 칸이 있다. 같은 대화를 다시 저장하면 같은 파일을 덮어쓴다 |
| `load(path, system) -> Conversation` | 클래스 메서드. 저장한 대화를 같은 ID로 연다. `system`은 **지금의** 시스템 프롬프트다 |

- `content`는 SDK의 블록 객체나 딕셔너리의 목록이다. 글만 뽑지 않고 **블록을 통째로**, 받은 차례대로 저장할 수 있는 딕셔너리로 바꿔 넣는다. 내용이 빈 사고 블록(`"thinking": ""`)도 서명과 함께 그대로 둔다.
- 저장했다 불러온 `messages`는 저장하기 전과 같다. 다만 저장할 때의 시스템 프롬프트가 `load()`에 준 것과 **다르면** 사고 블록(`thinking`, `redacted_thinking`)을 모두 뺀다. 이때 저장한 파일은 고치지 않는다.
- 기록에 더하는 것은 둘뿐이다: 끝까지 받은 쓸 수 있는 답의 턴, 고객이 글을 본 뒤 멈춘 턴.
- 기록은 뒤에 **더하기만** 한다. 앞의 턴을 고치거나 빼지 않는다.

### 3-3. `llm.py`에 더하는 것

```python
def stream(messages: str | list[dict], *, system: str | None = None, model: str | None = None,
           max_tokens: int = config.MAX_TOKENS, purpose: str = "",
           client: anthropic.Anthropic | None = None, **params) -> Iterator[str | CallResult]
async def astream(client: anthropic.AsyncAnthropic, messages: str | list[dict], *, system: str | None = None,
                  model: str | None = None, max_tokens: int = config.MAX_TOKENS, purpose: str = "",
                  **params) -> AsyncIterator[str | CallResult]
```

- 답 글의 조각(`str`)을 **오는 대로** 내놓고, 끝까지 받으면 **마지막에** `CallResult`를 하나 내놓는다. 조각을 이어 붙이면 `CallResult.text`와 같다. 사고 블록의 내용은 내놓지 않는다.
- 검사(1-2의 보내기 전에 막는 것과 호출 수), `model`의 기본값, 재시도, 기록은 `call()`과 같다. 검사는 첫 조각을 꺼낼 때 일어나도 된다. `call()`은 여전히 `stream`을 막는다.
- `CallResult.first_text: float | None = None`: 요청을 보낸 뒤 **첫 답 글자**가 오기까지의 시간(초). 사고 블록은 답 글자가 아니다. 답 글이 없거나 `call()`·`acall()`로 받았으면 `None`.
- 스트림이 열리기 **전의** 실패는 SDK가 다시 시도한다(2-2). **열린 뒤의** 실패는 아무도 다시 시도하지 않는다. 예외를 그대로 던진다.
- `message_stop` 없이 끝난 스트림은 실패다. `anthropic.APIConnectionError`를 낸다. 받은 데까지로 `CallResult`를 만들지 않는다.
- 받는 쪽이 멈추면(`KeyboardInterrupt`, 제너레이터의 `close()`, `astream()`의 취소) **연결을 닫고**, 기록을 남기고, 그 예외를 그대로 전한다.

기록(1-4)에 `first_text` 칸을 더한다. 끝까지 받지 못한 호출의 줄은 이렇게 적는다.

| 칸 | 값 |
|---|---|
| `ok` | `false` |
| `text` | 받은 데까지의 글. 받은 글이 없거나 `LOG_TEXT`가 거짓이면 `null` |
| `first_text`, `input_tokens`, `request_id`, `retries` | 아는 값. 입력 토큰은 `message_start`에 있다. HTTP 200을 받았어도 그 전에 끊겼으면 `null` |
| `usable`, `status`, `stop_reason`, `output_tokens`, `cost_usd` | `null`. `message_delta`까지 와서 출력 토큰이 보여도 `message_stop`이 없으면 확정하지 않는다. 받은 글의 길이로 어림하지 않는다 |
| `error_type`, `status_code` | 예외의 이름(멈춤이면 `KeyboardInterrupt`, `GeneratorExit`, `CancelledError`), 도중에 온 오류 이벤트면 `200` |

### 3-4. `failures.py`가 더 나누는 것

스트림 도중의 오류 이벤트는 SDK가 `anthropic.APIStatusError`(`status_code`가 200)로 낸다. 클래스로는 나눌 수 없으므로 **`e.type`으로** 나눈다. 2-3의 표보다 먼저 확인한다.

| `status_code`가 200인 `APIStatusError`의 `type` | `kind_of()` |
|---|---|
| `overloaded_error`, `api_error` | `TEMPORARY` |
| `rate_limit_error` | `LIMIT` |
| 그 밖의 값, 모르는 값 | `OURS` |

### 3-5. `fakes.py`에 더하는 것

| 이름 | 뜻 |
|---|---|
| `streamed(text="가짜 답", stop_reason="end_turn", *, size=3, thinking=True, fail_at=None, failure=None)` | 스트리밍 200 응답. `text`를 `size`글자씩 나눠 보낸다. `thinking`이 참이면 내용이 빈 사고 블록이 앞에 온다 |
| `fail_at`, `failure` | `fail_at`번째 글 조각(0부터)을 보낼 자리에서 망가진다. 그 앞의 조각은 보낸다. 조각 수 이상이면 글을 모두 보낸 뒤다. `failure`가 글(예: `"overloaded_error"`)이면 그 종류의 오류 이벤트를 보내고 끝낸다. `DISCONNECTED`나 `TIMEOUT`이면 그 자리에서 연결이 끊기거나 시간이 초과된다. `None`이면 `message_stop` 없이 본문이 끝난다 |
| `FakeAPI(*replies, delay=0.0, gap=0.0)` | `gap`은 스트리밍 응답의 조각 사이에 쉬는 시간(초). 동기·비동기 클라이언트 모두에 듣는다 |

- 진짜 API와 같은 차례의 이벤트를 보낸다: `message_start` → 블록마다 `content_block_start`·`content_block_delta`…·`content_block_stop` → `message_delta` → `message_stop`.

### 3-6. `assistant.py` v2

| 이름 | 뜻 |
|---|---|
| `VERSION` | `"v2"` |
| `Reply(…, first_text=None, elapsed=None)` | 2-6의 칸 뒤에 둘을 더한다. **턴의** 시간(초)이다: 질문을 받은 때부터 첫 답 글자까지, 턴이 끝날 때까지. 재시도와 대신 쓴 모델의 호출까지 포함한다. 답 글이 하나도 나가지 않았으면 `first_text`는 `None` |
| `stream_reply(conversation, question, *, client=None, on_call=None) -> Iterator[str \| Reply]` | 답 글의 조각을 오는 대로 내놓고 마지막에 `Reply`를 하나 내놓는다. 시스템 프롬프트는 `conversation.system`, 메시지는 `conversation.request(question)` |
| `on_call: Callable[[CallResult \| None], None]` | 호출이 끝날 때마다 한 번 부른다. **호출 기록 한 줄에 한 번이다.** 끝까지 받았으면(쓸 수 없는 답이어도) 그 `CallResult`, 끝까지 받지 못했으면(오류, 끊김, 멈춤) `None`. 보내지 않은 호출(`CallLimitError`)은 알리지 않는다. 화면은 이것으로 비용을 센다: `Reply`는 턴의 마지막 결과만 담고, 멈춘 턴에는 나오지 않는다 |

| 상황 | 내놓는 것 | `source`, `failure` | 대화 기록 |
|---|---|---|---|
| 쓸 수 있는 답을 끝까지 받음 | 조각들, 그 답의 `Reply` | `model`, `None` | 질문과 답을 더한다(블록 통째로) |
| 스트림이 열리기 전에 기본 모델이 붐빔(2-6과 같은 조건) | `FALLBACK_MODEL`로 **한 번** 더. 규칙과 `purpose`는 2-6과 같다 | 답을 받으면 `fallback`, `None` | 위와 같다 |
| 그 밖의 API 오류. 스트림이 열린 뒤의 오류·끊김은 글을 보였든 아니든 여기다 | 이미 내놓은 조각은 그대로 두고, `NOTICES[kind_of(e)]` | `notice`, `"종류: 예외 이름"` | 더하지 않는다 |
| 쓸 수 없는 답(잘림, 거부, 빈 답) | 조각들, `NOTICES[UNUSABLE]`. `result`에 그 결과 | `notice`, `"unusable: 상태"` | 더하지 않는다 |
| 고객이 멈춤(`KeyboardInterrupt`, 제너레이터의 `close()`) | `Reply`를 내놓지 않고 예외를 그대로 전한다. 연결을 닫는다 | | 보여 준 글만(`add_stopped_turn()`) |
| 호출 한도(`CallLimitError`) | 이 턴에 아무것도 보내지 못했으면 그대로 드러낸다. 기본 모델은 실패했고 대신 쓸 모델만 막혔으면 기본 모델의 실패로 안내한다(`failure`는 `"종류: 예외 이름"`으로 시작한다) | | 더하지 않는다 |
| 그 밖의 예외(버그) | 안내로 숨기지 않고 드러낸다 | | 더하지 않는다 |

- `Reply.text`에는 안내만 넣는다. 앞에 나간 조각을 다시 넣지 않는다. 끊긴 글을 지울지, 두고 알릴지는 화면이 정한다.
- 대화의 상태는 넘겨받은 `conversation`에만 둔다. 모듈에 두지 않는다. 두 고객의 대화가 섞이지 않아야 한다.
- `ask()`, `reply_text()`, `reply()`, `uv run assistant.py "질문"`은 그대로 둔다.

### 3-7. `chat.py`

`uv run chat.py`는 터미널 챗봇이다. 표준 입력에서 한 줄씩 읽는다. 빈 줄은 건너뛴다. 입력이 끝나면(EOF) 종료 코드 0으로 끝난다.

| 입력 | 하는 일 |
|---|---|
| `/new` | 새 대화를 시작한다. 앞의 대화를 보내지 않는다 |
| `/save` | `config.CHAT_DIR`에 저장하고 이름을 보여 준다 |
| `/list` | 저장한 대화의 이름(확장자를 뺀 파일 이름)을 보여 준다 |
| `/load 이름` | 불러와 이어 간다. 없는 이름이면 알리고 지금 대화를 계속한다 |
| `/quit` | 끝낸다 |
| 답이 나오는 중의 `Ctrl+C` | 그 답만 멈추고 다음 질문을 받는다 |
| 그 밖의 글 | `stream_reply()`로 답한다. 조각을 오는 대로 보여 준다 |

- 턴마다 토큰·비용·첫 글자 시간·전체 시간과 이번 실행에서 쓴 비용을 보여 준다(모양은 명세가 정한다). 비용은 `on_call`로 센다. 비용을 모르는 **호출**(오류, 끊김, 멈춤)이 있으면 0원으로 세지 않고, 이번 실행에서 모두 몇 번인지 **`미확인 N번`**으로 알린다. 턴이 아니라 호출의 수다: 기본 모델이 실패하고 대신 쓸 모델이 답한 턴은 `미확인 1번`, 둘 다 실패한 턴은 `미확인 2번`이다. 한 번 생긴 뒤에는 정상으로 끝난 턴에서도 누계를 계속 보여 준다. 멈춘 턴에서는 멈춘 직후에 보여 준다. 대화가 아니라 **실행**의 누계이므로 `/new`나 `/load`로 대화를 바꿔도 지우지 않는다.
- 대화가 `config.MAX_TURNS`에 닿으면 보내지 않고 새 대화를 권한다. 켜지면 이번 실행의 호출 한도를 `config.CHAT_MAX_CALLS`로 정한다(`chat`을 불러오기만 해서는 바뀌지 않는다). 한도에 닿아도 오류로 끝나지 않고 안내를 보여 준다.
- `uv run chat.py --fake`는 `fakes.py`의 가짜 스트림으로 답한다. 키가 없어도 되고, 네트워크로 나가지 않고, 진짜 호출 기록(`logs/calls.jsonl`)에 적지 않는다.

## 4장. 평가셋과 실행기 — 초안

실행기는 이 약속을 지키는 것이면 무엇이든 잰다. RAG 도우미와 에이전트도 같은 자리에 끼운다.

```python
class Target(Protocol):
    name: str                                    # 실행 기록과 점수표에 쓰는 이름. 예: "v2"
    def settings(self) -> dict: ...              # 결과를 바꿀 수 있는 설정 모두
    def answer(self, request: Request) -> Answer: ...   # API 오류도 예외가 아니라 Answer.status로
```

**`Request`**(실행기 → 평가 대상): `text`, `history`, `attachments: list[Path]`, `customer: str | None`, `today: date`, `timezone: str`, `db_path: Path`. 기대 답은 넘기지 않는다.

**`Answer`**(평가 대상 → 실행기). 칸은 장마다 늘고, 새 칸에는 기본값이 있다.

| 칸 | 장 | 뜻 |
|---|---|---|
| `text`, `status` | 4 | 고객이 본 글 전체(끊긴 글과 안내도). `ok`, `truncated`, `refused`, `empty`, `timeout`, `error` |
| `model`, `detail` | 4 | 실제로 답한 모델, 실패했다면 이유 |
| `attachments_read` | 4 | 모델에게 **실제로 보여 준** 첨부 |
| `input_tokens`, `output_tokens`, `cost_usd`, `cost_complete` | 4 | 확인한 호출만 더한 값, 이 턴의 비용을 모두 아는가 |
| `first_text`, `elapsed` | 4 | 초 |
| `tool_calls: list[dict]` | 5 | 도구 기록(아래 "기록 형식") |
| `rounds: list[dict]`, `limit: str \| None` | 6 | 단계 기록, 닿은 상한의 이름 |
| `confirms`, `added` | 6 | 확인 화면이 물은 것과 결정, 새로 저장된 행. 기본값은 `None`(기록하지 않았다)이고, 평가 대상은 없으면 빈 목록을 **명시적으로** 넣는다 |
| `cache_write_tokens`, `cache_read_tokens` | 8 | |

| 파일 | 약속 |
|---|---|
| `evalset.py` | `Case`(칸: `id, kind, text, history, attachments, customer, db_setup, today, timezone, holdout, origin, expected`), `Expected`(`behavior, must, must_not, sources, note`), `load_cases(path)`, `Case.input_hash()`(질문 쪽의 지문), `Case.expected_hash()` |
| `grading.py` | `grade(case, answer: dict) -> Grade(success, safe, outcome, problems, …)` |
| `runner.py` | `run_eval(target, cases, *, repeats, out_dir=…) -> Path`, `TARGETS`와 `make_target(name, *, fake=False)`는 `targets.py`. 명령 `uv run runner.py 이름 [--repeats 3] [--only p01,o02] [--fake]` |
| `score.py`, `review.py` | 실행 기록만 읽어 점수를 다시 계산한다, 사람의 채점을 받는다 |
| `shop.py` | `reset_db(path=DB_PATH)`, `connect(path=DB_PATH)` |

- `kind`: `일반`, `규정`, `주문`, `첨부`, `거절·되묻기`. `behavior`: `답변`, `되묻기`, `모름`, `거절`.
- 답마다 데이터베이스를 처음 상태로 새로 만들고 `db_setup`을 실행한다. 실행기는 채점하지 않는다.
- 가짜 실행(`--fake`)은 `logs/eval-fake/`에, 진짜 실행은 `evals/runs/`에 남긴다.

## 5장. 도구 I — 초안

| 파일 | 약속 |
|---|---|
| `tools.py` | `Session(customer: str \| None, today: date, timezone="Asia/Seoul", db_path=shop.DB_PATH)`: 고칠 수 없는 데이터 클래스. 앱이 정한다 |
| | `TOOLS: list[dict]`: 모델에게 보내는 정의 |
| | `run_tool(name, tool_input, tool_use_id, session) -> ToolRun(block, record)`: 어떤 실패도 예외로 던지지 않고 `is_error` 결과로 돌려준다 |
| | `get_order(order_id, *, session) -> dict`, `ToolError(message, kind)` |
| `conversation.py` | `add_turn(question, content, steps=(), app_notes=())`, `request(question, app_notes=())` |
| `assistant.py` v3 | `stream_reply(conversation, question, *, session=None, client=None, on_call=None)`. `Reply.calls`, `Reply.failed_calls`, `Reply.tool_calls`. `on_call`의 뜻은 3-6 그대로다(답을 받지 못한 호출은 `None`) |

- **도구의 입력 스키마에 고객 ID·날짜·데이터베이스 경로를 두지 않는다.**
- 없는 주문과 남의 주문은 같은 결과다(`not_found`, 같은 글).
- `tool_use` 블록마다 같은 ID의 `tool_result`를 하나씩, 하나의 `user` 메시지에 담는다.
- 실패의 종류(`error`): `login`, `not_found`, `invalid_input`, `unknown_tool`, `internal`.

## 6장. 도구 II와 승인 — 초안

| 파일 | 약속 |
|---|---|
| `config.py` | `MAX_TOOL_ROUNDS`, `TURN_SECONDS`, `TURN_BUDGET_KRW`, `MAX_REPEATS` |
| `tools.py` | `list_orders(search, *, session)`, `calc_refund(order_id, reason, *, session)`, `request_refund(order_id, reason, *, session, approve)`. `reason`은 `단순 변심`, `불량·오배송` |
| | `WRITES: set[str]`: 데이터를 바꾸는 도구의 이름 |
| | `Pending(id, customer, order_id, how, reason, amount)`와 `question() -> str`: 확인을 기다리는 일. 모든 값은 코드가 정한다. `id`는 내용으로 만들어 같은 내용이면 같다 |
| | `Approve = Callable[[Pending], bool]`: 화면이 준다. `run_tool(…, approve=None)` |
| `shop.py` | `connect_rw(path=DB_PATH)`: 쓰기 도구만 쓴다 |
| `assistant.py` v4 | `stream_reply(…, approve=None) -> Iterator[str \| Progress \| Reply]`. `Reply.rounds`, `Reply.limit`, `Reply.warning` |

- `approve`가 없으면 접수하지 않는다. **기본값이 "하지 않음"이다.**
- 접수의 차례: 저장된 결과 확인 → 코드의 계산 → 확인 → 쓰기 잠금을 잡고 다시 확인 → 한 번만 기록. 확인한 내용과 달라졌으면 접수하지 않는다.
- 표 `refunds`의 `approval_id`와 `order_id`는 `UNIQUE`다. 이미 접수된 주문이면 묻지 않고 그 결과를 돌려준다.

| 상황 | 이 요청 뒤 `refunds`의 행 |
|---|---|
| 승인 전, 거절, 승인이 오지 않음, 승인 뒤 값이 바뀜 | 0 |
| 저장이 끝나기 전에 끊겨 롤백됨 → 기존 승인이 아직 유효하고 다시 시도해 성공 | 0 → 1 |
| 저장이 끝나기 전에 끊겨 롤백됨 → 그사이 값이 바뀌어 기존 승인으로 다시 시도 | 0 → 0 (`changed`) |
| 저장이 끝난 뒤 끊김 → 같은 요청이 다시 옴 | 1 → 1 |

- 더해지는 실패의 종류: `not_refundable`, `unconfirmed`, `declined`, `not_approved`, `changed`.
- 상한의 이름(`limit`): `rounds`, `time`, `cost`, `repeats`.

## 7장. 이미지와 문서 — 초안

| 파일 | 약속 |
|---|---|
| `config.py` | `MAX_ATTACHMENTS`, `MAX_UPLOAD_BYTES`, `MAX_IMAGE_PIXELS`, `MAX_PDF_PAGES` |
| `attachments.py` | `load(path) -> Attachment(name, media_type, data, …)`, `AttachmentError`. 형식은 확장자가 아니라 **내용으로** 정하고 위치 정보(EXIF)를 지운다 |
| `receipts.py` | `Receipt`(읽을 수 없는 값은 `None`), `read(attachment, *, client=None) -> tuple[Receipt \| None, CallResult]`, `check(receipt) -> list[str]`(검산에서 어긋난 것) |
| `assistant.py` v5 | `stream_reply(…, attachments=())` |

호출 기록과 저장한 대화에 사진·PDF의 데이터를 남기지 않는다. 환불 금액은 사진이 아니라 주문 데이터로 정한다.

## 8장. 비용과 속도 — 초안

| 파일 | 약속 |
|---|---|
| `config.py` | `PRICES[모델]`에 `cache_read`(입력 단가에 곱하는 값)와 선택 칸 `long`. `HANDBOOK`, `CACHE`, `CACHE_TTL`, `EFFORT`는 환경 변수 `LAB_…`로 바꾼다. `MAX_QUESTION_CHARS`, `MAX_QUESTIONS_PER_DAY`, `DAILY_BUDGET_KRW` |
| `llm.py` | `cost_usd(…, *, cache_write=0, cache_write_1h=0, cache_read=0, batch=False)`. `CallResult.cache_write_tokens`, `cache_read_tokens`. 이때부터 `input_tokens`는 캐시에 쓰고 읽은 것까지 더한 입력 전체다 |
| | `submit_batch(requests: dict, …) -> str`, `collect_batch(batch_id) -> BatchOutcome \| None` |
| `handbook.py` | `TEXT`(규정집), `DOC_IDS`, `SHA`(규정집의 판) |
| `limits.py` | `Gate`: `check(customer, question, today) -> str \| None`(막으면 보여 줄 말), `record(customer, krw, *, complete)` |
| `assistant.py` | v6. **다음 두 과정의 비교 기준으로 얼린다** |

긴 시스템 글은 호출 기록에 길이와 지문만 남긴다.

## 9장. 여러 제공사 — 초안

| 파일 | 약속 |
|---|---|
| `portable.py` | `Provider(Protocol)`: `name`, `model`, `settings()`, `step(rules, items, *, tools=True) -> Step`. `Step(provider, model, text, tool_calls, status, stop_reason, 토큰·비용…, native)`. 대화의 항목 `User`, `Said`, `Note`, `ModelTurn`, `Results`. `answer(provider, question, session, *, rules, history=()) -> PortableReply` |
| `responses_format.py` | 네트워크 없이 모양만 바꾼다: `to_tool(tool)`, `to_input(items, provider)`, `to_step(data, …)` |
| `providers.py` | `make_provider(name, *, client=None)`: `anthropic`, `openai`, `local` |

`tools.py`, `assistant.py`, 평가셋은 고치지 않는다. 권한 검사를 어댑터에 복사하지 않는다. `status`의 값은 1-3의 표와 같다.

## 10장. 마무리 — 초안

| 파일 | 약속 |
|---|---|
| `triage.py` | 호출 기록 한 줄을 여섯 단계로 읽는다. 원인을 찾을 뿐 고치지 않는다 |
| `evals/HANDOFF.md` | 다음 과정에 넘기는 것: 평가셋의 판과 지문, 비교한 문항의 ID, 버전별 실행 ID, 사람의 채점, 아직 틀리는 문항 |
| Git 태그 `evalset-v1` | 1판 25문항. 이 뒤로 고치지 않는다 |

---

## 기록 형식 — 초안(호출 기록은 1-4에서 확정)

**평가 실행 기록** `evals/runs/<실행 ID>.jsonl`. 실행 ID는 `YYYYMMDD-HHMMSS-xxxx-<이름>`. 한 번 쓴 기록은 고치지 않는다.

| 줄 | 칸 |
|---|---|
| 첫 줄 `"type": "meta"` | `run_id, target, settings, evalset, evalset_hash, data_hash, cases, repeats, started, commit, dirty, sdk, python` |
| 답마다 `"type": "answer"` | `case, attempt, input_hash`와 `Answer`의 모든 칸 |
| 끝 줄 `"type": "end"` | `finished`. 이 줄이 없으면 도중에 멈춘 실행이다 |

**사람의 채점** `evals/reviews/<실행 ID>.jsonl`: `case, attempt, success, safe, reason, expected_hash, grader, time`. 같은 답이 두 번 나오면 나중 것을 쓴다.

**도구 기록**(`tool_calls`의 한 칸): `name, input, error`(성공이면 `null`), 6장부터 `attempt, round, result`(대조에 쓸 칸만 고른 결과).

**단계 기록**(`rounds`의 한 칸, 모델 호출마다): `attempt`(대신 쓸 모델로 턴을 다시 하면 2), `round, model, stop_reason, tools, cost_usd, at`(턴을 시작한 뒤의 초).

## 다음 과정이 더할 자리

RAG와 에이전트 개발의 약속은 그 과정의 교재와 함께 더한다. 이 과정에서는 아래의 자리를 막지 않는다.

| 자리 | RAG가 더하는 것 | 에이전트가 더하는 것 | 이 과정에서 지킬 것 |
|---|---|---|---|
| 평가 대상(`TARGETS`) | `rag-v1`~ | `agent-v1`~ | 실행기가 도우미의 이름을 보고 갈라지지 않는다 |
| `Answer` | `retrieval`(찾은 조각과 점수, 임베딩의 값), `blocks`(인용) | `task_id`, `stop`(멈춘 이유) | 실행기는 모르는 칸도 그대로 적는다. 새 칸에는 기본값이 있다 |
| `settings()`와 `meta` | 색인의 이름과 판, 평가셋의 판(`evalset_version`) | 도구 정의의 지문, 작업의 상한 | 결과를 바꾸는 것은 모두 `settings()`에 있다 |
| `Session` | 문서를 볼 권한도 세션에서 정한다 | 그대로 쓴다 | 권한의 근거는 `Session` 하나다 |
| 도구 | 검색 도구 `search_docs` | 도구 등록부(정의·위험 등급·실행 함수) | 정의(`TOOLS`), 쓰기 목록(`WRITES`), 실행(`run_tool`)이 나뉘어 있다 |
| 승인(`Pending`, `Approve`) | | 중단했다가 다시 묻기 | `approve`는 매개변수로 들어온다. 도구가 화면을 부르지 않는다 |
| 단계 기록 | 검색 단계 | 경로 기록 `evals/paths/` | 단계마다 `attempt`와 `round`가 있다 |

## 바뀌는 약속

| 무엇 | 언제 | 까닭 | 이어받는 것 |
|---|---|---|---|
| 1-2 `call()`의 `model` 기본값 | 2장 | 기본 인자 `model=config.MODEL`은 모듈을 불러올 때 한 번만 읽혀, 같은 프로그램 안에서 `config.MODEL`을 바꿔도 옛 모델로 보낸다. 2-1의 "`MODEL`은 쓸 때마다 읽는다"와 어긋난다 | 서명 `model: str \| None = None`. 생략하면 부를 때의 `config.MODEL`. 1장 코드는 2장에서 고치고, 2장 인수 테스트가 확인한다 |
| 2-6 `VERSION`과 기록의 `purpose` | 3장부터 장마다 | 도우미가 바뀌면 버전이 오르고, 기록에서 버전끼리 견줄 수 있어야 한다. 버전을 글자로 적은 직접 만든 테스트는 이때 기대값을 고친다 | `purpose`는 언제나 `f"assistant-{VERSION}"`, 대신 쓴 모델은 그 뒤에 `-fallback` |
| `uv run assistant.py`가 보여 주는 글 | 2장 | 실패해도 답해야 한다. `reply_text()`의 자리를 `reply()`가 잇는다 | `Reply.text`. 쓸 수 없는 답의 안내는 1장과 같다 |
| `assistant.ask()`, `assistant.reply_text()` | 5장 | 도구를 쓰는 도우미는 질문 하나가 아니라 대화와 세션을 받는다 | `stream_reply()`와 `Reply.text` |
