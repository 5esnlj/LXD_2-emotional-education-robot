# 프런트와 백엔드의 API 계약

> 이 문서는 v0.2 기준입니다. 학생 화면의 변경 사항과 추가 테스트는 [v0.3 대화 규칙](solar.md)을 참고하세요.

기본 주소는 http://127.0.0.1:8000/api/v1 이다. JSON 필드 이름은 camelCase다. 시연용으로 같은 기기에서 실행한다. 별명은 인증 수단이 아니며 공개 인터넷에 노출하는 구성이 아니다.

| 메서드 | 경로 | 호출 시점 | 성공 |
|---|---|---|---|
| GET | /health | 실행 확인 | 200, status=ok |
| POST | /sessions | 01에서 별명 선택 또는 기본값 ‘친구’ | 201, 02 화면과 revision 0 |
| GET | /sessions/{sessionId} | 새로 고침, 충돌 복구 | 200, 최신 View |
| POST | /sessions/{sessionId}/events | 확정 입력·제어 한 건 | 200, 새 View 또는 종료 204 |
| POST | /sessions/{sessionId}/activity | 화면 내 실제 조작, 녹음 중 음성 활동 | 204, 본문 없음 |
| DELETE | /sessions/{sessionId} | 중도 종료, 이미 닫힌 세션 포함 | 204, 본문 없음 |

## 첫 요청과 응답

아래 ID와 시각은 예시다. 응답에서 받은 sessionId를 다음 URL에 넣는다.

```http
POST /api/v1/sessions HTTP/1.1
Content-Type: application/json

{"nickname":"별이"}
```

```json
{
  "sessionId":"990be31c-84de-4f29-9301-e41d7fffc949",
  "revision":0,"stateId":"02","phase":"main","mode":"none",
  "caption":"별이, 어떤 활동을 해 볼까?","face":"미소",
  "choices":[{"id":"journey","label":"마음 여정"},{"id":"regulate","label":"마음 조절 놀이"},{"id":"guide","label":"사용 방법"},{"id":"finish","label":"마치기"}],
  "acceptsText":false,"controls":["pause","help","idle"],
  "waitSec":7,"saveStatus":"none","expiresAt":"2026-12-30T01:02:00Z"
}
```

다음 세 요청은 동일한 /events 주소에 순서대로 보낸다. 각 줄은 독립된 JSON이다.

```jsonl
{"eventId":"63247775-0781-4992-8426-c00e75c11960","revision":0,"type":"choice","value":"journey"}
{"eventId":"63247775-0781-4992-8426-c00e75c11961","revision":1,"type":"choice","value":"next"}
{"eventId":"63247775-0781-4992-8426-c00e75c11962","revision":2,"type":"text","value":"학교에서 짝꿍이 내 지우개를 안 돌려줬어."}
```

기대 화면은 03A, 03B, 03C다. 03B의 STT 결과를 아이가 확인한 뒤에만 text로 보낸다. 화면에서 ‘다시 말할래’를 누르는 동안 서버 호출은 없다. 보기 이름을 말한 경우 기기가 현재 보기와 일치하는지 확인해 choice로 보낸다. 녹음 파일, 중간 전사, 화면 ID, 다음 상태는 보내지 않는다.

## View를 그리는 법

- stateId는 항상 문자열이다. 01은 세션 밖의 시작 화면이며 HTTP 204 또는 세션 만료 후 기기가 표시한다. phase는 같은 화면의 세부 질문이다. mode는 04~11 자기 탐색에서 self, 13~15와 재사용 카드 화면에서 other, 나머지는 none이다. 조절·멈춤 복귀 시 원래 탐색 모드를 복원한다.
- caption과 face를 그대로 사용한다. choices는 표시 순서대로 그리며 label은 한국어, id는 요청 값이다. acceptsText가 true일 때만 자유 발화한다. controls는 현재 허용한 공통 동작이다. 프런트가 inputs.json의 모든 후보를 동시에 노출하지 않는다.
- waitSec이 0보다 크면 입력 대기 중 해당 간격마다 control/idle을 보낸다. 녹음·처리·활동 중에는 중지한다. 실제 사용자가 화면을 조작하거나 말하는 동안에만 activity를 보낸다. 최대 10초에 한 번이면 충분하다. GET, 자동 idle, 단순 페이지 열림은 만료를 연장하지 않는다. activity는 revision을 변경하지 않는다.
- 만료 시각은 UTC다. activity 성공 시 기기는 현재 시점부터 120초로 다시 계산한다. 30에서는 마이크를 끈다. 19~20의 애니메이션 진행 위치는 기기가 메모리에 보관한다. 재로드로 사라졌으면 해당 활동의 처음부터 재생한다.
- 29의 saveStatus는 saved, skipped, failed 중 하나다. 그 외는 none이다. failed일 때 저장 완료를 표시하지 않는다. 응답은 Cache-Control: no-store로 제공한다.

## 중복과 오류

eventId는 동작마다 새 UUID를 만든다. 네트워크 재시도는 같은 본문을 쓴다. 서버는 세션별로 가장 최근 성공 이벤트의 ID와 본문 지문, 반영 후 버전만 메모리에 둔다. 직전 이벤트와 동일하면 버전 검사보다 먼저 현재 View를 반환한다. 같은 ID로 내용이 달라지면 409 REUSED_ID다. 더 오래된 요청은 409 STALE이다. 종료 후 재시도는 404가 될 수 있다. 새 세션 생성은 자동 재시도하지 않는다.

| 상태 | code | 기기 동작 |
|---|---|---|
| 404 | SESSION_GONE | 로컬 발화와 ID를 지우고 01 |
| 409 | STALE / REUSED_ID | GET으로 동기화하고 임의 재전송 금지 |
| 422 | INVALID_BODY / INVALID_EVENT | 공백, 초과 길이, 허용되지 않은 값·단계. 현재 화면 유지 |
| 503 | BUSY / STORE_UNAVAILABLE | 진행 중 요청이 끝난 뒤 재조회 또는 시작 재시도 |

오류 형식은 {"code":"INVALID_EVENT","message":"지금 화면의 보기에서 골라 줘."} 이다. 프레임워크의 기본 오류도 같은 형식으로 변환하고 원문을 되돌려 주지 않는다. 400 계열 오류는 상태와 버전을 바꾸지 않는다.
