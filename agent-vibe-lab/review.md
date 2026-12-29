# 11장 「멀티 에이전트」 재검토

> 처리 결과는 [문서 끝](#처리-결과)에 있다.

[지난 검토 7건의 처리 결과](https://github.com/eomcs/eomcs-ai/blob/cca5a291fc5922f520a5aba27fbadee7e018ff97/agent-vibe-lab/review.md#처리-결과)를 확인했다. 수정된 참조 구현에서 11장 인수 테스트 33개와 자체 테스트 12개, 팀 테스트 15개가 통과했다. 넘겨주기만 등록했을 때도 10개가 통과하고 5개를 건너뛰었다.

추가로 **비교 테스트가 기본 호출 한도에 걸리는 경우 1건**과 **약속을 지킨 구현도 테스트가 실패로 판정하는 경우 3건**을 재현했다. 아래 수정안은 모두 임시 사본에서 확인했다.

## 1. 8-3절의 비교 테스트는 문의 12건으로도 호출 한도 30회를 넘는다

[8-3절 마지막 줄](ch11.md#L1119)대로 `Mailroom`을 써서 같은 테스트 안에서 12건을 즉시 처리하고 배치로도 처리했다. 참조 구현의 비교 테스트에서 호출 한도를 올리는 줄만 빼면 `inbox.submit()`에서 다음 오류가 난다.

```text
llm.CallLimitError: 이번 실행의 호출 한도 30번을 다 썼다
```

즉시 처리에 24회를 쓴 뒤 배치에서도 분류 12건과 초안 12건을 각각 센다. 합계는 48회다. [8-4절](ch11.md#L1144)의 명령은 각각 새 프로세스에서 돌기 때문에 이 문제를 발견하기 어렵다. [11-2절](ch11.md#L1367)처럼 인수 테스트와 함께 실행하면 앞선 호출도 누적돼 자체 테스트의 첫 단계부터 실패했다.

**수정 제안** — 8-3절 요청문에 다음 한 줄을 더한다. [13절의 오류 안내](ch11.md#L1534)에도 테스트에서 발생한 경우를 구분해 적는다.

> 두 방식을 비교하는 가짜 테스트 안에서만 `monkeypatch.setattr(config, "MAX_CALLS_PER_RUN", 5000)`을 써. 가짜 호출도 한도에 들어가. `config.py`의 기본값은 그대로 둬.

## 2. 4-5절에서 감독자 보고를 기본 JSON 형식으로 보내면 보고를 찾지 못한다

[4-3절의 보고](ch11.md#L565)를 `json.dumps(report)`로 보내면 팀 테스트 15개 중 [감독자가 실제로 된 일을 확인하는 테스트](ch11/agent11/test_team.py#L128)만 `StopIteration`으로 실패했다. 기본 직렬화에서는 한글이 `\uXXXX`로 표기된다. 테스트는 JSON을 풀기 전에 원문에서 `"된 일"`을 찾으므로 보고를 건너뛴다.

**수정 제안** — 128행에서 도구 결과를 먼저 JSON으로 풀고 키를 찾는다. 기존 129행의 검증은 그대로 둔다. 이 변경으로 15개가 모두 통과했다.

```python
results = (
    json.loads(b["content"])
    for m in talk.sent()[-1]["messages"]
    if m["role"] == "user" and isinstance(m["content"], list)
    for b in m["content"] if b.get("type") == "tool_result"
)
report = next(r for r in results if isinstance(r, dict) and "된 일" in r)
```

## 3. 8-4절에서 명령마다 클라이언트를 닫으면 다음 명령이 닫힌 객체를 받는다

`submit`과 `next`가 각각 `with llm.make_client() as client:`로 클라이언트를 열고 닫게 했다. [명령줄 테스트](../lab-kit/acceptance/agent11/test_agent11_batch.py#L96)는 두 명령에 같은 객체를 돌려준다. `submit`이 닫은 객체로 첫 `next`를 실행하면서 아래 오류가 났다. 나머지 32개는 통과했다.

```text
RuntimeError: Cannot send a request, as the client has been closed.
```

**수정 제안** — 배치 기록을 가진 `room`은 유지하고, 명령마다 클라이언트를 새로 만든다. 96~98행을 아래 함수로 바꾸고 이 테스트의 `command(monkeypatch, capsys, ...)`를 `cli(...)`로 바꾸면 33개가 통과한다.

```python
def cli(*args):
    one, many = room.api.client(), room.api.async_client()
    with monkeypatch.context() as patch:
        for name, made in {"get_client": one, "make_client": one, "make_async_client": many}.items():
            patch.setattr(llm, name, lambda made=made, **_: made)
        return command(patch, capsys, *args)
```

## 4. 9-3절에서 문의를 JSON으로 보내면 화면 테스트의 불만 분류가 사라진다

분류 요청의 본문만 `json.dumps({"문의": letter.text}, ensure_ascii=False)`로 바꿨다. [화면 테스트의 c1](../lab-kit/acceptance/agent11/test_agent11_page.py#L9)에는 `onerror="alert(2)"`가 들어 있다. JSON 안에서는 큰따옴표 앞에 역슬래시가 붙어 [가짜 서버](../lab-kit/acceptance/agent11/agent11_help.py#L41)가 원문과 일치하는 문의를 찾지 못한다. 그 결과 분류가 실패해 [화면에서 불만 표시를 확인하는 줄](../lab-kit/acceptance/agent11/test_agent11_page.py#L23)에서만 실패했다.

**수정 제안** — `Room.made()`에서 원문과 JSON 문자열로 변환한 글을 함께 확인한다. 화면 코드는 그대로 두고 33개가 통과했다.

```python
id = next(
    id for said, id in self.words.items()
    if said in text or json.dumps(said, ensure_ascii=False)[1:-1] in text
)
```

검증에는 Python 3.12와 가짜 모델을 사용했다. 유료 API 호출과 전 과정의 `check agent11`은 실행하지 않았다.

## 처리 결과

의견 네 건을 모두 재현하고 반영했다. 위 검토 의견은 그대로 두었다. 위 의견의 줄 번호는 고치기 전 판(`cca5a29`)의 것이고, 아래 링크는 고친 판의 것이다.

2번과 4번은 원인이 같다. 테스트가 **보낸 글을 풀지 않고 글자 그대로** 견주었다. 이 원인으로 틀리는 곳을 더 찾아보니, 맞는 구현을 떨어뜨리는 것보다 나쁜 것이 있었다. **다른 고객의 글이 섞이는 결함을 놓쳤다.**

| 의견 | 재현 | 처리 |
|---|---|---|
| 1. 비교 테스트가 호출 한도에 걸린다 | 한도를 올리는 줄을 빼면 단독으로 돌려도 멈춘다. 인수 테스트와 함께 돌리면 Mailroom을 쓰는 내 테스트 둘이 모두 멈춘다 | [8-3절](ch11.md#8-3-맡기기-)의 요청문에 한 줄을 더하고 까닭을 적었다. [13절](ch11.md#13-문제가-생겼을-때)은 명령에서 난 것과 테스트에서 난 것을 나누었다 |
| 2. 감독자 보고를 `\uXXXX`로 보낸다 | 팀 테스트 15개 가운데 하나가 `StopIteration`이다 | [`test_team.py`](ch11/agent11/test_team.py)가 제안대로 JSON을 먼저 풀고 키를 찾는다 |
| 3. 명령마다 클라이언트를 닫는다 | `with llm.make_client()`를 쓴 구현이 `test_the_commands`에서 떨어진다 | [`test_agent11_batch.py`](../lab-kit/acceptance/agent11/test_agent11_batch.py)가 제안대로 명령마다 새 클라이언트를 준다. 맡긴 배치는 `room`에 남는다 |
| 4. 문의를 JSON으로 보낸다 | `test_the_page` 하나가 떨어진다 | [`agent11_help.py`](../lab-kit/acceptance/agent11/agent11_help.py)에 감싼 글을 푸는 `plain()`을 두고, 보낸 글을 보는 곳은 모두 이것을 지난다 |

### 더 찾은 것

구현을 열한 가지로 바꾸어 돌려 보았다. 표의 수는 실패한 테스트다.

| 바꾼 구현 | 맞는 구현인가 | 고치기 전 | 고친 뒤 |
|---|---|---|---|
| 문의를 `json.dumps()`의 기본값(`\uXXXX`)으로 보낸다 | 맞다 | 인수 21개. `agent11.mail`도 멈춘다 | 0 |
| 문의를 `html.escape()`로 바꾸어 보낸다 | 맞다 | 인수 1개 | 0 |
| 작업 명세(`brief`)를 `\uXXXX`로 적는다 | 맞다 | 팀 1개. `agent11.lost`가 0이어야 할 `brief`에서 7개가 빠졌다고 센다 | 0. 빠진 것도 0이다 |
| **다른 고객의 상품 이름을 `\uXXXX`로 흘린다** | **결함** | **0. 33개가 모두 통과한다** | **인수 2개** |

나머지 일곱은 의견 2~4의 구현 셋, 확인한 것을 `\uXXXX`로 적은 것, 화면을 JSON으로 그린 것, 고객 ID까지 흘린 결함, 화면에서 고객의 글을 뺀 결함이다. 화면의 둘은 고친 뒤에만 돌렸다. 고친 뒤에 맞는 구현은 모두 통과하고 결함은 셋 다 떨어진다.

- 교재 도구의 [`mail.py`](ch11/agent11/mail.py), [`lost.py`](ch11/agent11/lost.py), `test_team.py`도 같은 `plain()`을 쓴다. [`agent11/__init__.py`](ch11/agent11/__init__.py)에 있다.
- `test_the_page`는 `&lt;script&gt;`라는 표기를 찾았다. 이제 고객의 글이 **글자로 남아 있는지**를 본다. 문의를 JSON에 담아 그리는 화면도 통과하고, 글을 빼 버린 화면은 떨어진다.
- [약속 32-4](../lab-kit/contracts.md)에 "고객의 글은 줄이거나 고치지 않고 두 요청의 `messages`에 모두 넣는다. 감싸는 방법은 정하지 않는다"를 적었다. 테스트는 이미 그것을 바라고 있었는데 약속에는 없었다.

### 제안과 다르게 한 것

- **1번은 비교 테스트 하나가 아니라 그 파일 전체에 건다.** 한도는 프로그램 하나가 도는 동안 쌓여서, 비교 테스트에서만 올리면 11-2절처럼 함께 돌릴 때 앞의 테스트가 걸린다. 같은 fixture에서 `LOG_PATH`와 `INBOX_DIR`도 임시 폴더로 바꾼다. 그러지 않으면 테스트를 돌릴 때마다 `logs/inbox/`에 가짜 실행이 쌓인다.
- **4번은 두 표기를 나란히 견주지 않고 풀어서 견준다.** 제안대로 하면 의견의 사례는 풀리지만 `\uXXXX`와 `&lt;`는 남고, 놓치던 결함도 그대로다.

### 바뀐 숫자

6-2절의 지운 줄이 661에서 664가 되었다. 테스트의 수(인수 33개, 팀 15개)와 11-2절의 결함 표는 그대로다. 결함 13개를 다시 넣어 확인했다.

**11장을 이미 시작했다면** 확인 도구를 새로 받아 `add agent11`을 다시 하고, `ch11/agent11/`을 다시 복사한다. 6절을 마쳤다면 `__init__.py`와 `mail.py`만 복사한다. 내가 만든 코드는 고칠 것이 없다. 다만 `test_one_letter_never_reads_another`가 새로 실패하면 한 문의의 요청에 다른 문의의 글이 섞이는 것이니 고친다.

### 확인한 범위

- macOS, Python 3.12에서 확인했다. Windows와 PowerShell 명령은 실행하지 않았다.
- `lab.py check agent11`을 처음부터 끝까지 돌려 인수 테스트 2101개와 저장소의 테스트 414개가 통과했다. 11-3절의 출력은 이번 실행의 것이다.
- 팀 테스트 15개와 `agent11.lost`, `agent11.mail`(지금 처리와 `--batch`)을 다시 돌렸다. 본문의 표와 같다.
- 유료 API와 `live run`은 실행하지 않았다.
