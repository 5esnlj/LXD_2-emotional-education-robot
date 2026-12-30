# LXD 2팀 · 마음숲

초등 1~2학년 학생이 인형 친구 두리와 경험을 돌아보고, 마음과 바라는 점을 말해 보는 **학생용 로컬 대화 서버**입니다. Python 3.11 이상과 FastAPI, Pydantic 2를 사용합니다. 외부 AI 키, 데이터베이스, 카드 장치 없이 실행됩니다.

학생 화면은 **v0.3**으로 시작합니다. 별도 설정 없이 로컬로 시연할 수 있습니다. 서버에서 Upstage 연동을 켜려면 [설정](#4-설정과-초기화)과 [Solar Pro 4 대화 설계 및 검증](docs/solar.md)을 확인하세요.

## 1. 설치와 실행

저장소 최상위 폴더에서 실행합니다. macOS와 Linux의 예입니다.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m app
```

Windows PowerShell에서는 가상환경을 활성화하지 않아도 됩니다.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m app
```

- 같은 컴퓨터의 브라우저에서 [학생용 인형 화면](http://127.0.0.1:8000/)을 엽니다. `demo/index.html`을 파일로 직접 열면 API에 연결되지 않습니다.
- [서버 상태](http://127.0.0.1:8000/api/v1/health)는 `{"status":"ok"}`를 반환합니다. [API 문서](http://127.0.0.1:8000/docs)와 [JSON 명세](http://127.0.0.1:8000/openapi.json)도 제공합니다. Swagger UI의 화면 자원은 CDN이 필요할 수 있습니다. 학생 예제는 로컬 자원만 사용합니다.
- 8000번이 사용 중이거나 클라우드에서 예약된 경우 `python -m app --port 8100`으로 실행하고 주소의 포트도 변경합니다. 종료는 Ctrl+C입니다.
- 서버는 루프백에서 **프로세스 1개**로 실행합니다. `python -m app`은 세션 경로가 담기는 접근 로그를 끕니다. 별명은 인증 수단이 아니므로 공개 배포하지 마세요.

## 2. 직접 시연

로그인과 별명 입력을 건너뛰고 ‘친구’로 활동 선택 화면을 엽니다. 가상 인물과 가상의 상황을 사용하세요. 대화를 마치면 ‘다시 시작하기’로 새 대화를 열 수 있습니다.

두리의 표정은 기본, 듣는 중, 격려, 중립, 차분, 걱정 여섯 가지입니다. 가로 화면에서는 눈 사이에 큰 버튼을 표시합니다. 글을 쓰거나 보기가 많을 때는 표정 아래에 입력란과 버튼을 모읍니다. 두리의 말은 화면 하단 가운데에 표시합니다.

1. ‘마음 여정’ → ‘다음’을 누릅니다.
2. “학교에서 짝꿍이 내 지우개를 안 돌려줬어.”라고 쓰고 ‘말 다 했어’ → ‘맞아’를 누릅니다.
3. “얼굴이 뜨거웠어.”를 입력하고 다음 화면에서 “지우개를 돌려주길 바랐어.”를 입력합니다. ‘예시 보기’로 몸의 반응을 떠올릴 수도 있습니다.
4. ‘서운해’ → ‘다음’ → ‘맞아’ → ‘그대로 쓸래’ → ‘이 마음이면 돼’를 고릅니다.
5. “내 건데 돌려주지 않아서.” → ‘내 마음을 전할래’ → ‘보통이에요’를 선택합니다.
6. “지우개를 안 돌려줬을 때 서운했어. 다음엔 쓰고 돌려줘.” → ‘그대로 쓸래’ → ‘마칠래’로 연습을 완료합니다. 29에서 한 줄 기록 여부를 확인하고 ‘마치기’를 누릅니다.

첫 화면에서 **마음말 게임**을 눌러 ‘마음말 짝 찾기’와 ‘마음말 대결’도 해 볼 수 있습니다. 각 게임에 시연 문항이 두 개씩 있습니다. 첫 오답에는 힌트, 두 번째 오답에는 해설이 나옵니다. 정답을 고르면 단서가 무엇이었는지 묻습니다. 게임 점수나 답은 저장하지 않습니다.

‘마음 조절 놀이’로 숨 고르기, 숫자·색 세기, 자기 격려를 선택할 수 있습니다. 대화 도중 시작했다면 놀이 후 미완료 질문으로 돌아갑니다. “친구가 나를 때렸어”와 같은 신체 피해 단서가 있으면 상대 마음 추측·사과·친구 역할을 생략합니다. **도움에 동의해도 교사에게 전송하거나 신고하지 않습니다.** 학생이 교사에게 보여 줄 문구만 표시합니다. 이 도구는 위험 감지나 상담을 대신할 수 없습니다.

## 3. 테스트와 HTTP 재생

가상환경을 활성화한 저장소 루트에서 실행합니다. 단위·통합 테스트에는 별도로 서버를 띄울 필요가 없습니다.

```bash
python -m pip check
python -m pytest -q
```

기존 클라이언트와의 호환성을 확인하는 v0.2 시나리오를 `AI_MODE=local` 서버에 재생하려면 같은 가상환경을 사용하는 두 번째 터미널에서 아래 명령을 실행합니다.

```bash
python -m scripts.replay
# 서버를 8100으로 실행한 경우
python -m scripts.replay --port 8100
```

기본 모드의 기대 결과는 `02 → 29 → 204, saveStatus = saved`입니다. **실제 재생은 완료 기록 1건을 추가**합니다. pytest는 임시 폴더를 사용하며 외부 AI 호출은 HTTPX 모의 전송으로 대체합니다.

| 단계 | 검사 내용 | 대표 테스트 파일 |
|---|---|---|
| M1 | health, 35개 화면 ID와 입력 정의 | test_foundation.py |
| M2 | 지우개 사례의 19개 이벤트, revision, 종료 | test_journey.py |
| M3 | 모든 화면, 감정 최대 3개씩, 관찰·안전·사과, 조절과 복귀 | test_screens.py, test_branches.py, test_play.py |
| M4 | 만료, 취소, 원문 제거, 중복·동시 요청, 손상 파일과 교체 실패 | test_lifetime.py, test_persistence.py, test_store.py |
| M5 | 로컬 한국어 단서, 원격 결과 검증과 시간 초과, 식별정보 차단 | test_local.py, test_language.py |
| M6 | OpenAPI 3.1의 6개 작업과 각 상태 코드, 실제 요청·응답 형식 | test_contract.py |
| v0.3 | 13개 프롬프트와 JSON 스키마, 별칭, 도움 우선 처리, 안전 확인, 표현 연습, 저장, 게임 | test_solar.py, test_guided.py, test_solar_turn.py |

### 선택 사항 · v0.3 학생 화면 자동 검사

Playwright로 Chromium에서 자동 시작, 표정 전환, 자막과 버튼 위치, 대화 완료, 재시작, 멈춤과 도움 요청, 감정 카드, 조절 놀이와 마음말 대결을 확인합니다. 화면 크기마다 완료 기록이 추가되므로 별도의 임시 저장 파일을 사용하세요. macOS와 Linux에서 첫 번째 터미널에 다음을 실행합니다.

```bash
AI_MODE=local STORE_PATH="$(mktemp -d)/store.json" python -m app --port 8100
```

두 번째 터미널에서 같은 가상환경을 활성화한 뒤 실행합니다. 설치된 Chromium을 사용하려면 브라우저 설치를 생략하고 마지막 명령에 `--chromium /usr/bin/chromium`처럼 실행 파일 경로를 지정합니다.

```bash
python -m pip install playwright
python -m playwright install chromium
python scripts/check_demo.py --port 8100
```

## 4. 설정과 초기화

`.env`를 생략하면 기본값으로 시작합니다. 프로세스 환경 변수가 우선합니다. 변경 후 서버를 다시 시작하세요.

| 변수 | 기본값 | 용도 |
|---|---|---|
| STORE_PATH | data/store.json | 완료한 활동을 저장하는 UTF-8 JSON 파일 |
| SESSION_TTL_SECONDS | 120 | 마지막 사용자 활동 후 메모리 세션을 지우기까지의 초 |
| AI_MODE | local | local은 오프라인, solar는 v0.3 Upstage 연동, remote는 기존 v0.2 호환 서비스 |
| AI_TIMEOUT_SECONDS | 8 | 원격 응답 제한 시간, 0보다 크고 최대 8초 |
| UPSTAGE_API_KEY | 빈 값 | solar 전용 서버 키. 비어 있으면 v0.3 로컬 처리 |
| UPSTAGE_REASONING_EFFORT | none | low로 바꾸면 event와 route에만 적용 |
| AI_BASE_URL | 빈 값 | 호환 서비스의 HTTPS 기본 주소. 필요한 경우 끝에 /v1 포함 |
| AI_MODEL | 빈 값 | 공급자의 모델 ID |
| AI_API_KEY | 빈 값 | 서버에서만 사용할 키. 저장소나 브라우저에 넣지 않음 |

**Solar Pro 4를 사용하는 경우** 서버의 `.env`에 `AI_MODE=solar`와 `UPSTAGE_API_KEY`를 설정하고 서버를 다시 시작합니다. 키를 웹 페이지나 Git에 넣지 마세요. 모델과 주소는 `solar-pro-4`, `https://api.upstage.ai/v1/chat/completions`로 고정했습니다. JSON 스키마를 엄격하게 검사하며 확인된 텍스트 한 건의 전체 처리에 최대 8초를 사용합니다. 버튼과 대기 타이머는 외부 호출을 시작하지 않습니다.

로컬 모드는 한국어 단서와 단계별 질문을 사용합니다. 사전에 없는 발화, 인용, 부정, 맥락을 오해할 수 있으니 실제 수업 전 교사 검토가 필요합니다. v0.3은 ‘미안해’를 포함한 감정 단어 7개와 감정군을 사용합니다. 사전과 게임 문항은 수업 전 검토가 필요한 시연용 초안입니다.

기존 v0.2 원격 모드는 `AI_MODE=remote`와 주소·모델·키가 모두 있어야 사용됩니다. `/chat/completions`를 기본 주소 뒤에 붙입니다. 제한된 시연 어휘와 익명 별칭만 통과시키며, 낯선 단어·숫자·이름 등 비식별 여부가 불확실한 문장은 로컬에서 처리합니다. 완료 요약에는 수행한 활동 코드와 검수된 칭찬 후보만 전달합니다. 오류 시 확인 질문·보충 질문·고정 대사로 진행하며 유효한 요약이 없으면 기록을 생략합니다. 27B는 고정 자막입니다. 실제 공급자와 아동의 발화로 검증하지 않았습니다. 원격 테스트에는 합성 문장만 사용하세요.

세션과 대화 원문은 메모리에만 둡니다. 29 진입 시 사건 원문을 지우고, 종료·만료·재시작 시 세션을 버립니다. 파일에는 사건 UUID, UTC 완료 시각, 검수된 활동 문구 한 개만 남습니다. `saved`는 저장 성공, `skipped`는 유효한 요약 없음, `failed`는 쓰기 실패입니다. 시작 시 파일이 손상돼 있으면 health는 정상이더라도 새 세션은 503입니다. 기존 파일을 보존한 뒤 경로, 권한, 스키마를 확인하세요.

**초기화는 서버를 중지한 뒤 담당자가 실행**합니다. 아래 명령은 현재 설정된 저장 파일을 삭제합니다. 필요한 기록은 미리 안전하게 보관하세요. 다시 시작하면 빈 파일이 생성됩니다.

```bash
python -c "from app.config import Settings; Settings().store_path.unlink(missing_ok=True)"
python -m app
```

## 5. 프런트 연결

[실행 예제](demo/client.js)는 같은 출처에서 요청합니다. 아래 코드는 예제 페이지의 브라우저 콘솔에서 새 세션으로 첫 선택을 보내는 최소 예입니다.

```js
const base = "/api/v1/sessions";
const post = (url, body) => fetch(url, {
  method: "POST", headers: {"Content-Type": "application/json"},
  body: JSON.stringify(body)
});
const first = await (await post(base, {nickname:"별이", dialogueVersion:"0.3"})).json();
const url = base + "/" + first.sessionId;
const event = {eventId:crypto.randomUUID(), revision:first.revision,
               type:"choice", value:"journey"};
const response = await post(url + "/events", event);
if (response.status === 200) console.log((await response.json()).stateId); // 03A
await fetch(url, {method:"DELETE"});
```

- 명세의 01은 기기의 별명 화면입니다. 학생용 예제는 01을 생략하고 `{"nickname":"친구","dialogueVersion":"0.3"}`로 세션을 생성합니다. 02부터 서버의 `caption`, `face`, `choices`, `controls`, `acceptsText`를 사용합니다. 같은 화면이라도 `phase`와 허용 입력이 바뀝니다. `emphasizeHelp`가 참이면 도움 버튼을 강조합니다. 로컬 서버에서 `dialogueVersion`을 생략하면 v0.2로 시작합니다. 자막은 일반 텍스트로 그립니다.
- 선택은 `choice`, 확인된 발화는 `text`, 공통 동작은 `control`입니다. 네트워크 재시도에만 같은 이벤트 본문을 다시 사용합니다. 409는 GET으로 동기화하고 204 종료 또는 404에서는 기기의 발화와 세션 ID를 지웁니다. 활동 갱신의 204는 종료가 아닙니다.
- 실제 조작 중에만 `POST /sessions/{sessionId}/activity`를 보냅니다. 대기 중에는 `waitSec`마다 허용된 `idle`을 보냅니다. 녹음·처리 중에는 안내 타이머를 멈춥니다. 기본 120초가 지나면 멈춤 상태에서도 세션이 사라집니다.
- 이 예제는 키보드·터치로 검증하며 새로고침 시 새로 시작합니다. 실제 기기의 녹음, STT, 전사 확인과 원음 폐기, 실명 별칭표는 기기 측 책임입니다. TTS, NFC, 교사 시스템에는 연결하지 않습니다.

[v0.3 대화 규칙](docs/solar.md) · [13개 프롬프트](contracts/LXD2_Solar_Prompts.json) · [API 계약](contracts/openapi.yaml) · [화면](contracts/states.json) · [입력](contracts/inputs.json) · [대화 설계](docs/dialogue.md) · [엔진](docs/engine.md) · [연동 규칙](docs/api.md) · [저장](docs/storage.md) · [인수 사례](docs/qa.md)
