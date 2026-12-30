# windows-desktop-agent 설계서

> **요약**: WPF 앱이 요청문을 백엔드에 보내면 LLM이 절차와 입력값을 고른다. 앱은 받은 절차를 PC에서 검사하고 실행하며, 직원 확인 2회와 즉시 중지를 PC에서 강제한다.
>
> **프로젝트**: sangplusbot (idt + idt_desktop 신규)
> **작성자**: 배상규
> **작성일**: 2026-12-29
> **상태**: 구현 완료
> **기준 코드**: master `d73297b6`. 코드 경로(`src/…`, `tests/…`)는 `idt/` 기준
> **계획 문서**: [windows-desktop-agent.plan.md](../../01-plan/features/windows-desktop-agent.plan.md)

---

## Context Anchor

| 항목 | 내용 |
|---|---|
| **WHY** | API·MCP로 연결할 수 없는 Windows 프로그램의 조회·입력 업무를 에이전트가 처리하지 못한다 |
| **WHO** | 이번 사이클은 개발자 1명(개발자 PC). 이후 대상은 직원과, 절차를 등록하는 에이전트 소유자(P2) |
| **RISK** | ① 잘못된 칸 조작이나 잘못된 값 저장 ② 실패를 완료로 보고 ③ 개발자 PC 외의 장치에서 외부 LLM 사용 ④ 연습용 프로그램의 결과가 실제 업무 프로그램에서 재현되지 않음 |
| **SUCCESS** | 60회 실행 중 잘못된 조작·저장 0건, 거짓 완료 보고 0건, 정확한 저장 57회 이상, 중지 후 추가 동작 0건, 허용 목록 밖 조작 0건 |
| **SCOPE** | 연습용 프로그램·화면 읽기 → 실행기·안전장치 → 절차 저장·API → LLM 해석·외부 차단 → WPF 앱 → 60회 측정. 비전·Excel·내부 LLM 전환은 다음 사이클 |

---

## 1. 개요

### 1.1 설계 목표

- 안전 규칙을 화면이나 네트워크 없이 테스트할 수 있게 한다.
- LLM이 틀려도 잘못된 값이 저장되기 전에 코드나 직원이 멈출 수 있게 한다.
- 모델 등록과 설정만 바꿔 내부 LLM으로 전환할 수 있게 한다.
- 모듈을 끄면 기존 백엔드의 동작이 바뀌지 않게 한다.

### 1.2 설계 원칙

- **PC는 백엔드를 신뢰하지 않는다.** 백엔드가 검사한 절차도 PC가 다시 검사한다.
- **모르면 멈춘다.** 요소가 1개가 아니거나, 값이 다르거나, 접속 주소를 판정할 수 없으면 진행하지 않는다.
- **완료는 화면에서 확인한 경우에만 보고한다.**
- **값은 PC에만 남긴다.** 서버의 DB와 로그에는 요청문, 입력값, 화면 값을 남기지 않는다.

### 1.3 조사에서 확인한 사실

모두 2026-12-29에 코드를 읽거나 로컬에서 실행해 확인했다.

| 번호 | 사실 | 설계에 반영한 내용 |
|---|---|---|
| F1 | 공통 요청 로그가 모든 요청·응답 본문을 기록한다(`src/infrastructure/logging/middleware/request_logging_middleware.py`) | 이 모듈의 경로는 본문을 기록하지 않는다(§7.2) |
| F2 | 예외 처리기는 예외 메시지를 기록하고 응답에 싣는다. pydantic 오류 메시지에는 입력값이 들어간다 | LLM 호출 오류는 종류만 남긴 새 예외로 바꾼다(§6.2) |
| F3 | Anthropic 모델은 등록된 `base_url`을 사용하지 않는다. 내부 주소를 등록해도 `api.anthropic.com`에 접속한다 | DB 값이 아니라 생성된 클라이언트의 주소를 검사한다(§7.1) |
| F4 | `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` 환경변수가 접속 주소를 바꾼다 | 위와 같음 |
| F5 | `tracing_context(enabled=False)` 안에서는 `LANGSMITH_TRACING=true`여도 추적기가 등록되지 않는다 | LLM 호출을 이 범위 안에서 실행한다 |
| F6 | 구조화 출력 스키마에 자유 키 dict를 쓰면 기존 계약 테스트가 실패한다(`tests/contracts/test_structured_output_schemas_anthropic.py`) | 입력값을 `{name, value}` 목록으로 받는다 |

---

## 2. 구조

### 2.0 설계안 비교

| 기준 | A. 최소 | B. 완전 분리 | **C. 절충** |
|---|---|---|---|
| C# 구성 | WPF 프로젝트 1개 | 실행기를 별도 프로세스로 분리, 5개 이상 | Core·Uia·App 3개 |
| 백엔드 구성 | 라우터와 서비스 1개 | 절차·해석·기록을 각각 모듈로 | 계층을 나눈 모듈 1개 |
| 화면 없이 안전 규칙 테스트 | 어려움 | 가능 | 가능 |
| 비전·Excel 추가 | 실행기 수정 | 구현 추가 | 구현 추가 |
| 복잡도 | 낮음 | 높음(프로세스 간 통신) | 중간 |
| 위험 | 안전 규칙이 화면 코드와 섞임 | 이번 목표에 비해 과함 | 낮음 |

**선택: C.** 안전 규칙을 화면과 분리해 테스트하면서, 프로세스 간 통신은 만들지 않는다.

사용자가 확정한 결정(2026-12-29):

| 번호 | 결정 |
|---|---|
| DD1 | 설계안 C |
| DD2 | 통신은 HTTP. 앱이 절차 전체를 받아 PC에서 실행한다 |
| DD3 | 실행 기록 테이블 `desktop_run`을 추가한다 |

### 2.1 구성 요소

```text
┌─ 개발자 PC ────────────────────────────────────────────────┐
│  Desktop.App (WPF)                                         │
│   로그인 · 요청 입력 · 확인창 · 진행 표시 · 중지 단축키        │
│      │ IUserConfirmation 구현       │ BackendClient (HTTP)  │
│      ▼                             │                       │
│  Desktop.Core (화면·UIA 의존 없음)   │                       │
│   절차 검사 · PC 정책 · 실행기 ──┐    │                       │
│                      IUiDriver │    │                       │
│  Desktop.Uia (FlaUI) ◀────────┘    │                       │
│      │ UIA                         │                       │
│      ▼                             │                       │
│  PracticeApp (WinForms)            │                       │
└────────────────────────────────────┼───────────────────────┘
                                     ▼
┌─ 백엔드 idt ───────────────────────────────────────────────┐
│  desktop_agent_router ─▶ application/desktop_agent          │
│                            ├─ InterpretUseCase              │
│                            ├─ ProcedureUseCase              │
│                            └─ RunUseCase                    │
│                          domain/desktop_agent                │
│                            절차 검사 · 값 검사 · 접속 주소 검사 │
│                          infrastructure/desktop_agent        │
│                            저장소 2개 · LLM 해석기            │
└───────────────┬──────────────────────────────┬─────────────┘
             MySQL                    LLM (1단계 외부, 이후 내부)
```

### 2.2 처리 순서

```text
1. 앱   GET  /status        LLM 위치(external | internal | none)와 이 장치의 허용 여부 확인
2. 앱   PC 정책이 허용하지 않는 위치면 요청문 입력을 막고 직접 선택만 제공
3. 앱   POST /interpret     요청문, 장치 ID, 외부 허용 여부
4. 서버 접속 주소 검사 → LLM 호출 → 값 검사 → desktop_run 생성(prepared)
5. 앱   절차와 값 재검사 → 확인창 1. 비어 있는 값은 직원이 입력
6. 앱   PUT  /runs/{id}     running. 저장에 실패하면 실행하지 않는다
7. 앱   단계 실행. 저장·등록 직전에 확인창 2
8. 앱   PUT  /runs/{id}     최종 상태. 실패하면 로컬에 보관하고 다시 보낸다
```

LLM을 쓰지 않으면 3번 대신 `POST /runs`로 기록을 만든다. 이후는 같다.

### 2.3 의존 관계

| 구성 요소 | 의존 대상 | 목적 |
|---|---|---|
| Desktop.App | Desktop.Core, Desktop.Uia | 화면과 조립 |
| Desktop.Uia | Desktop.Core, FlaUI.UIA3 5.0.0 | 화면 조작 |
| Desktop.Core | 없음(.NET 기본 라이브러리만) | 규칙과 실행기 |
| `src/api/desktop_agent_di.py` | 이 모듈 전체, `get_session`, `LLMFactory`, `llm_model` 저장소 | 조립 |

---

## 3. 데이터

### 3.1 절차 정의

백엔드와 C#이 같은 JSON을 사용한다. 키는 모두 snake_case다.

```json
{
  "target": { "process": "PracticeApp", "window": "고객 관리" },
  "params": [
    { "name": "customer_no", "label": "고객번호", "type": "string",
      "pattern": "C[0-9]{4}", "required": true, "must_appear": true },
    { "name": "phone", "label": "새 연락처", "type": "string",
      "pattern": "010-[0-9]{4}-[0-9]{4}", "required": true, "must_appear": true }
  ],
  "steps": [
    { "op": "set_value", "target": { "automation_id": "txtCustomerNo" }, "value": "{customer_no}" },
    { "op": "invoke",    "target": { "automation_id": "btnSearch" } },
    { "op": "expect",    "target": { "automation_id": "lblCustomerNo" }, "equals": "{customer_no}" },
    { "op": "set_value", "target": { "automation_id": "txtPhone" }, "value": "{phone}" },
    { "op": "expect",    "target": { "automation_id": "txtPhone" }, "equals": "{phone}" },
    { "op": "invoke",    "target": { "automation_id": "btnSave" }, "confirm": true },
    { "op": "expect",    "target": { "automation_id": "lblStatus" }, "equals": "저장되었습니다" }
  ]
}
```

| 동작 | 필드 | 뜻 |
|---|---|---|
| `window` | `window` | 같은 프로그램의 다른 창이 뜰 때까지 기다렸다가 그 창으로 옮긴다 |
| `set_value` | `target`, `value` | 값을 넣고 다시 읽어 비교한다 |
| `select` | `target`, `item` | 목록에서 이름이 같은 항목을 선택하고 확인한다 |
| `invoke` | `target`, `confirm` | 버튼을 누른다. `confirm`이면 먼저 확인창 2를 띄운다 |
| `read` | `target`, `label` | 값을 읽어 결과 화면에 표시한다 |
| `expect` | `target`, `equals` | 값이 같아질 때까지 기다린다. 제한 시간을 넘기면 실패다 |

- `target`은 `automation_id`, `name`, `control_type` 중 하나 이상을 가진다. 순번으로 지정하는 방법은 두지 않는다.
- `{이름}`은 `value`, `item`, `equals`에만 쓸 수 있다. 입력값이 조작 대상을 바꾸지 못하게 하기 위해서다.
- 모든 단계에 `timeout_seconds`를 지정할 수 있다. 기본 10초, 범위 1~60초다.
- `type`은 `string`, `date`(`YYYY-MM-DD`), `enum`(`options` 필요)이다.
- `must_appear`는 값이 요청문에 실제로 있어야 한다는 표시다. 글자와 숫자만 남겨 비교하므로 `01012345678`과 `010-1234-5678`은 같게 본다. "내일"처럼 변환이 필요한 날짜에는 쓰지 않는다.

### 3.2 절차 등록 규칙

| 번호 | 규칙 | 검사 위치 |
|---|---|---|
| R1 | 동작 종류는 §3.1의 6개만 허용한다. 모르는 필드가 있으면 거부한다 | 백엔드, PC |
| R2 | `{이름}`은 `params`에 있어야 하고, 허용된 필드에만 쓴다 | 백엔드, PC |
| R3 | `target`은 비어 있지 않다 | 백엔드, PC |
| R4 | `confirm` 단계의 앞과 뒤에 `expect`가 각각 1개 이상 있다 | 백엔드, PC |
| R5 | 단계는 50개 이하, 제한 시간은 1~60초다 | 백엔드, PC |
| R6 | `pattern`은 200자 이하이고 정규식으로 해석된다 | 백엔드, PC |
| R7 | 프로그램이 PC 허용 목록에 있다 | PC |
| R8 | 누르려는 버튼의 **실제 이름**이 위험 단어를 포함하면 `confirm`이 없어도 확인을 받는다 | PC(실행 중) |

위험 단어: 저장, 등록, 삭제, 제거, 전송, 발송, 승인, 결재, 확정, 이체, 송금, 해지, Save, Submit, Delete, Send, Approve. 단어 목록은 PC 정책에서 추가할 수 있고 줄일 수는 없다.

정규식은 양쪽 모두 전체 일치로 검사한다. Python은 `re.fullmatch`, C#은 `^(?:…)\z`에 100ms 제한 시간을 적용한다. 두 언어의 결과가 같은지는 공용 예시 파일로 확인한다(§8.5).

### 3.3 DB 테이블

마이그레이션 번호는 V127로 예정한다. V126은 `wt/ma-candidate-selection`이 사용 중이며, 적용 직전에 다시 확인한다.

```sql
-- windows-desktop-agent Design §3.3. 테이블 COLLATE 를 명시하지 않아 DB 기본값을 상속한다.
CREATE TABLE desktop_procedure (
    id            VARCHAR(36)  NOT NULL COMMENT '행 ID (UUID). 버전마다 다르다',
    procedure_key VARCHAR(100) NOT NULL COMMENT '버전이 바뀌어도 같은 절차 식별자',
    version       INT          NOT NULL COMMENT '1부터 증가',
    name          VARCHAR(100) NOT NULL COMMENT '화면 표시 이름',
    description   VARCHAR(500) NOT NULL COMMENT 'LLM 이 절차를 고를 때 읽는 설명',
    definition    JSON         NOT NULL COMMENT '대상·입력값·단계 (§3.1)',
    is_active     TINYINT(1)   NOT NULL DEFAULT 1 COMMENT '절차마다 최대 1개 버전만 1',
    created_by    VARCHAR(100) NOT NULL COMMENT '등록한 관리자 user_id',
    created_at    DATETIME     NOT NULL COMMENT '등록 시각 (UTC)',
    PRIMARY KEY (id),
    UNIQUE KEY uq_desktop_procedure_version (procedure_key, version),
    INDEX ix_desktop_procedure_active (is_active)
) ENGINE=InnoDB COMMENT='PC 작업 절차 (windows-desktop-agent)';

CREATE TABLE desktop_run (
    id            VARCHAR(36)  NOT NULL COMMENT '실행 ID (UUID)',
    user_id       VARCHAR(100) NOT NULL COMMENT '실행한 사용자',
    device_id     VARCHAR(36)  NOT NULL COMMENT '앱이 만든 장치 ID',
    procedure_id  VARCHAR(36)  NOT NULL COMMENT '실행한 절차 버전 (소프트 참조)',
    source        VARCHAR(10)  NOT NULL COMMENT 'llm | manual',
    llm_model_id  VARCHAR(36)  NULL COMMENT 'manual 이면 NULL',
    llm_boundary  VARCHAR(10)  NULL COMMENT 'internal | external',
    input_tokens  INT          NULL,
    output_tokens INT          NULL,
    values_edited TINYINT(1)   NOT NULL DEFAULT 0 COMMENT '직원이 LLM 값을 고치거나 채웠는가',
    status        VARCHAR(20)  NOT NULL COMMENT '§3.4',
    stopped_step  INT          NULL COMMENT '멈춘 단계 번호 (1부터)',
    created_at    DATETIME     NOT NULL COMMENT '생성 시각 (UTC)',
    started_at    DATETIME     NULL,
    finished_at   DATETIME     NULL,
    PRIMARY KEY (id),
    INDEX ix_desktop_run_user (user_id, created_at)
) ENGINE=InnoDB COMMENT='PC 작업 실행 기록. 요청문·입력값·화면 값은 저장하지 않는다';
```

활성 버전이 1개라는 규칙은 새 버전을 등록하는 트랜잭션에서 이전 버전을 비활성화해 지킨다.

### 3.4 실행 상태

```text
prepared ──▶ running ──▶ done
    │            ├─────▶ stopped_by_user · denied_by_user · blocked_by_policy
    │            ├─────▶ target_not_found · verify_failed · failed
    │            └─────▶ result_unknown
    └──▶ denied_by_user · blocked_by_policy · stopped_by_user · failed   (시작 전에 끝난 경우)
```

- 최종 상태는 바꿀 수 없다. 같은 상태를 다시 보내면 성공으로 응답한다(재전송 허용).
- **되돌리기 어려운 버튼을 누른 뒤 `done`이 되지 못하면 원인과 관계없이 `result_unknown`이다.** 중지, 시간 초과, 예외도 포함한다. 이미 저장됐을 수 있기 때문이다.
- `running`에서 끝나지 않은 기록은 앱이 비정상 종료된 것으로 본다. 앱을 다시 시작하면 로컬 기록을 확인해 `result_unknown`(버튼을 누른 경우) 또는 `failed`로 보고한다.

---

## 4. API

### 4.1 목록

기본 경로는 `/api/v1/desktop`이다. 인증은 기존 Bearer 토큰(`get_current_user`)을 사용한다. 모듈이 꺼져 있으면 모두 404다.

| 메서드 | 경로 | 설명 | 권한 |
|---|---|---|---|
| GET | `/status?device_id=` | LLM 위치와 이 장치의 사용 가능 여부 | 로그인 |
| GET | `/procedures` | 활성 절차 목록 | 로그인 |
| POST | `/procedures` | 절차 등록. 같은 `procedure_key`가 있으면 새 버전 | 관리자 |
| POST | `/procedures/{id}/deactivate` | 비활성화 | 관리자 |
| POST | `/interpret` | 요청문에서 절차와 입력값 결정 | 로그인 |
| POST | `/runs` | LLM 없이 실행 기록 생성 | 로그인 |
| PUT | `/runs/{id}` | 상태 변경 | 본인 |

### 4.2 상세

#### `GET /status`

```json
{ "llm": { "boundary": "external", "model": "Claude Sonnet 5.5", "allowed": true } }
```

`boundary`는 모델 ID가 설정되지 않았으면 `none`이다. `allowed`는 이 사용자와 장치가 §7.1의 검사를 통과하는지를 나타낸다.

#### `POST /interpret`

```json
{ "text": "C1023 고객 연락처를 010-1234-5678로 바꿔줘",
  "device_id": "5f0c…", "allow_external": true }
```

`text`는 1~1,000자다. `allow_external`은 PC 정책에서 온 값이며, `false`인데 모델이 외부이면 서버가 거부한다.

응답 200:

```json
{
  "outcome": "matched",
  "run_id": "0b7e…",
  "procedure": { "id": "…", "procedure_key": "customer-phone-update", "version": 1,
                 "name": "고객 연락처 수정", "definition": { } },
  "values": [
    { "name": "customer_no", "value": "C1023", "problem": null },
    { "name": "phone", "value": "010-1234-5678", "problem": null }
  ]
}
```

| `outcome` | 뜻 | `run_id`, `procedure` |
|---|---|---|
| `matched` | 절차를 찾았고 모든 값이 검사를 통과했다 | 있음 |
| `needs_input` | 절차를 찾았지만 채우거나 고칠 값이 있다 | 있음 |
| `no_procedure` | 맞는 절차가 없다 | 없음 |

`problem`은 `missing`, `invalid_format`, `not_in_request` 중 하나다. 문제가 있는 값은 `value`를 `null`로 보내고, 직원이 확인창에서 입력한다.

#### `POST /runs`, `PUT /runs/{id}`

```json
{ "procedure_id": "…", "device_id": "5f0c…" }
```

```json
{ "status": "verify_failed", "stopped_step": 3, "values_edited": false }
```

---

## 5. 화면

### 5.1 구성

```text
┌ 메인 창 ────────────────────────────────┐   ┌ 확인 1: 실행 전 ───────────────┐
│ PC 작업            [외부 LLM 테스트 중]   │   │ 고객 연락처 수정                │
│                                         │   │ 대상 프로그램: PracticeApp      │
│ 요청 ┌───────────────────────────────┐  │   │ 고객번호  [C1023        ]      │
│      │ C1023 고객 연락처를 …           │  │   │ 새 연락처 [010-1234-5678]      │
│      └───────────────────────────────┘  │   │ 원래 요청: C1023 고객 연락처를 … │
│ 입력한 내용이 외부 LLM으로 전송됩니다       │   │          [취소]  [실행]        │
│                     [직접 선택] [보내기]   │   └───────────────────────────────┘
├─────────────────────────────────────────┤   ┌ 확인 2: 저장 직전 ──────────────┐
│ 진행 3/7  고객번호 확인                    │   │ '저장' 버튼을 누릅니다           │
│                        [중지 Ctrl+Shift+F12]│  │ 화면에 입력된 값                 │
├─────────────────────────────────────────┤   │  고객번호   C1023               │
│ 결과  완료: 고객 연락처 수정               │   │  새 연락처  010-1234-5678       │
└─────────────────────────────────────────┘   │          [취소]  [저장 진행]     │
                                              └───────────────────────────────┘
```

확인창의 기본 버튼은 [취소]다. Enter를 반복해서 눌러 승인되는 일을 막기 위해서다.

### 5.2 사용 흐름

로그인 → 요청 입력 → 확인 1 → 진행 → 확인 2 → 결과

### 5.3 화면 구성 요소

| 구성 요소 | 위치 | 역할 |
|---|---|---|
| `LoginWindow` | `Desktop.App/Views` | 로그인 |
| `MainWindow` | `Desktop.App/Views` | 요청, 진행, 결과 |
| `StartConfirmWindow` | `Desktop.App/Views` | 확인 1, 값 입력·수정 |
| `CommitConfirmWindow` | `Desktop.App/Views` | 확인 2 |
| `ProcedurePickerWindow` | `Desktop.App/Views` | LLM 없이 절차 선택 |

### 5.4 화면별 필수 요소

#### 로그인
- [ ] 입력: 이메일, 비밀번호
- [ ] 버튼: 로그인
- [ ] 표시: 실패 메시지

#### 메인
- [ ] 입력: 요청문(1,000자 제한)
- [ ] 버튼: 보내기, 직접 선택, 중지
- [ ] 표시: LLM 위치(외부 LLM 테스트 중 / 내부 LLM / LLM 없음)
- [ ] 표시: 위치가 외부일 때 전송 안내 문구
- [ ] 표시: 현재 단계 번호, 전체 단계 수, 단계 설명
- [ ] 표시: 결과 상태와 `read`로 읽은 값
- [ ] 표시: `result_unknown`이면 "저장되었는지 대상 프로그램에서 직접 확인하세요"

#### 확인 1
- [ ] 표시: 절차 이름, 대상 프로그램, 원래 요청문
- [ ] 입력: 모든 입력값(이름표와 함께). 문제가 있는 값은 이유 표시
- [ ] 선택: 서버가 비운 선택 입력값은 '비워 두고 실행'을 표시해야 실행할 수 있음
- [ ] 버튼: 취소(기본), 실행. 검사를 통과하지 못한 값이 있으면 실행 비활성

#### 확인 2
- [ ] 표시: 누를 버튼의 실제 이름
- [ ] 표시: 현재 창에서 입력하거나 확인한 값(다시 읽은 값), 앞 창에서 입력한 값(그때의 값)
- [ ] 버튼: 취소(기본), 진행

#### 직접 선택
- [ ] 목록: 활성 절차 이름과 설명
- [ ] 버튼: 취소, 선택(확인 1로 이동)

---

## 6. 오류 처리

### 6.1 API 오류

응답 형식은 `{"detail": {"code": "…", "message": "…"}}`이다.

| HTTP | 코드 | 원인 | 앱의 처리 |
|---|---|---|---|
| 401 | — | 토큰 만료 | 갱신 후 1회 재시도, 실패하면 로그인 화면 |
| 403 | `EXTERNAL_LLM_BLOCKED` | 접속 주소 검사 실패 | 안내 후 직접 선택 제공 |
| 403 | `NOT_RUN_OWNER` | 다른 사용자의 실행 기록 | 오류 표시 |
| 404 | `PROCEDURE_NOT_FOUND`, `RUN_NOT_FOUND` | 없는 ID 또는 비활성 절차 | 목록 새로고침 |
| 409 | `INVALID_RUN_TRANSITION` | §3.4에 없는 상태 변경 | 로컬 기록에 남김 |
| 422 | `INVALID_PROCEDURE` | 등록 규칙 위반. `details.violations`에 규칙 번호와 단계 번호 포함 | 관리자에게 표시 |
| 422 | `INVALID_REQUEST` | 요청 형식 오류. `details.fields`에 필드 이름만 포함하고 입력값은 돌려주지 않는다 | 오류 표시 |
| 502 | `LLM_FAILED` | 호출 실패, 30초 초과, 형식 오류 | 안내 후 직접 선택 제공 |
| 503 | `LLM_NOT_CONFIGURED` | 모델 ID가 없거나 비활성 | 직접 선택 제공 |

### 6.2 오류에 값이 섞이지 않게 하는 방법

LLM 호출 중 발생한 예외는 종류 이름만 기록하고 `LlmInterpretError`로 바꿔 던진다. `raise … from None`을 사용해 원래 예외가 로그에 이어지지 않게 한다(F2).

### 6.3 실행 중 오류

| 상황 | 상태(버튼을 누르기 전) | 버튼을 누른 뒤 |
|---|---|---|
| 창이나 요소가 0개 또는 2개 이상 | `target_not_found` | `result_unknown` |
| 입력한 값이나 `expect`가 다름 | `verify_failed` | `result_unknown` |
| 허용 목록 밖, 검사 실패 | `blocked_by_policy` | `result_unknown` |
| 중지 | `stopped_by_user` | `result_unknown` |
| 확인창에서 취소 | `denied_by_user` | `result_unknown` |
| 그 밖의 예외 | `failed` | `result_unknown` |

"버튼을 누르기 전"은 확인창 2를 거친 버튼을 누르기 전을 뜻한다. 조회처럼 되돌리기 어렵지 않은 버튼은 해당하지 않는다.

---

## 7. 보안

### 7.1 외부 LLM 검사

모델을 만든 뒤 호출하기 전에, 클라이언트가 실제로 접속할 주소를 읽어 검사한다. DB의 `base_url`로 판정하면 F3의 경우를 내부로 잘못 판정한다.

```python
# domain/desktop_agent/llm_boundary.py
def decide_boundary(host: str | None, internal_hosts: frozenset[str]) -> Boundary:
    """주소를 모르면 외부로 본다. 와일드카드와 부분 일치는 쓰지 않는다."""
    if host and host.lower() in internal_hosts:
        return Boundary.INTERNAL
    return Boundary.EXTERNAL


def ensure_allowed(boundary: Boundary, *, user_id: str, device_id: str,
                   pc_allows_external: bool, test_devices: frozenset[str]) -> None:
    if boundary is Boundary.INTERNAL:
        return
    if not pc_allows_external or f"{user_id}:{device_id}" not in test_devices:
        raise ExternalLlmBlockedError()
```

```python
# infrastructure/desktop_agent/llm_endpoint.py
def actual_host(llm: BaseChatModel) -> str | None:
    """SDK 내부 속성을 읽는다. 버전이 바뀌어 읽지 못하면 None(외부 취급)이다."""
    try:
        if isinstance(llm, ChatOpenAI):
            return llm.root_async_client.base_url.host
        if isinstance(llm, ChatAnthropic):
            return httpx.URL(str(llm._async_client.base_url)).host
        if isinstance(llm, ChatOllama):
            return llm._async_client._client.base_url.host
    except AttributeError:
        return None
    return None
```

내부 속성을 사용하므로 SDK를 올릴 때 깨질 수 있다. 깨지면 내부 모델도 차단되는 방향으로 동작하고, 계약 테스트가 먼저 실패한다(§8.2 6번).

### 7.2 로그에서 본문 제외

`RequestLoggingMiddleware`에 `body_excluded_prefixes: tuple[str, ...] = ()`를 추가한다. 해당 경로는 메서드, 경로, 상태 코드, 시간만 기록하고 본문과 쿼리는 기록하지 않는다. 기본값이 비어 있어 다른 경로의 로그는 바뀌지 않는다. `main.py`는 `desktop_agent_di.LOG_EXCLUDED_PREFIXES`를 넘긴다.

### 7.3 PC 정책 파일

```json
{
  "backend": "http://localhost:8000",
  "data_boundary": "external-test",
  "allowed_processes": [ { "name": "PracticeApp", "path": "C:\\…\\PracticeApp.exe" } ],
  "extra_risky_words": []
}
```

- 이름과 실행 파일 경로가 모두 일치해야 허용한다. 이름만 같은 다른 프로그램을 막는다.
- 파일이 없거나 해석할 수 없으면 앱은 실행을 시작하지 않는다.
- `external-test`는 `EXTERNAL_LLM_TEST` 기호로 빌드한 앱만 읽는다.
- `backend`는 HTTPS여야 한다. `localhost`와 `127.0.0.1`만 HTTP를 허용한다.
- 서명과 배포 방법은 배포 단계에서 정한다.

### 7.4 점검 항목

- [ ] 갱신 토큰은 DPAPI(현재 사용자)로 암호화해 저장하고, 액세스 토큰은 메모리에만 둔다
- [ ] 로컬 기록은 `%LOCALAPPDATA%`에 두고 30일이 지나면 삭제한다
- [ ] C# 프로젝트가 LLM SDK를 참조하지 않는다
- [ ] 관리자가 아니면 절차를 등록할 수 없다
- [ ] 다른 사용자의 실행 기록을 바꿀 수 없다
- [ ] LLM 호출은 `tracing_context(enabled=False)` 안에서 실행한다

PII 마스킹은 적용하지 않는다. 마스킹이 켜지면 전화번호 같은 입력값이 바뀐 채 전달되어 결과를 쓸 수 없다. 1단계는 테스트 데이터만 사용하고, 이후에는 내부 LLM만 사용하는 것으로 대신한다.

### 7.5 남는 위험

- 장치 ID는 앱이 만든 값이라 증명되지 않는다. 등록된 사용자 본인이 다른 PC에서 같은 ID를 보내면 막지 못한다. 예외 사용자가 개발자 1명인 1단계에서만 허용하며, 2단계에서 예외 목록을 비운다.
- 직원이 틀린 값을 보고도 승인하면 저장된다. 측정에서 확인 단계의 LLM 오류 건수를 따로 보고한다.
- 조회가 늦게 끝나는 프로그램에서는 이전 조회 결과를 읽을 수 있다. 같은 고객이 이미 화면에 있으면 `expect`가 바로 통과하기 때문이다. 절차를 등록할 때 조회가 끝난 것을 구분할 수 있는 요소가 있는지 확인한다. 없으면 등록하지 않는다.
- 승인한 뒤의 재확인은 입력값과 비교한 칸만 대상으로 한다. 저장 대상을 식별하는 값을 `expect`로 확인하지 않는 절차는 대상이 바뀌어도 발견하지 못한다.
- 앞 창에서 입력한 값은 창이 닫혔을 수 있어 다시 읽지 않는다.
- 공통 로그가 로그인 응답과 토큰 갱신 요청을 평문으로 남긴다. 웹 로그인에도 해당하는 기존 결함이며 별도 작업으로 수정한다. 그때까지 서버 로그의 열람 권한을 제한한다.

---

## 8. 시험 계획

### 8.1 범위

| 구분 | 대상 | 도구 |
|---|---|---|
| L0 | C# 규칙과 실행기, 백엔드 domain | xUnit(가짜 `IUiDriver`), pytest |
| L1 | API | pytest + TestClient |
| L2 | UIA와 연습용 프로그램 | xUnit, `Category=Ui`(로그인한 화면 필요) |
| L3 | 요청부터 저장까지, 60회 측정 | `tools/Measure`, 사람의 직접 실행 |

### 8.2 백엔드

| 번호 | 내용 | 기대 결과 |
|---|---|---|
| 1 | 모듈이 꺼져 있음 | 모든 경로 404, 등록된 경로 목록이 기존과 같음 |
| 2 | 일반 사용자가 절차 등록 | 403 |
| 3 | R1~R6을 각각 어긴 절차 등록 | 422, 규칙 번호 포함 |
| 4 | 같은 `procedure_key`로 다시 등록 | version 2, 이전 버전 비활성 |
| 5 | 예외 목록이 비어 있고 외부 모델 | 403, LLM 호출 0회 |
| 6 | 실제 `LLMFactory`로 만든 openai·anthropic·ollama 모델의 주소 | 각 실제 접속 주소와 일치. `base_url`에 내부 주소를 넣은 anthropic은 외부로 판정 |
| 7 | 사용자만 같거나 장치만 같음 | 403 |
| 8 | `allow_external=false`이고 외부 모델 | 403 |
| 9 | LLM이 요청문에 없는 고객번호를 반환 | `needs_input`, `not_in_request`, 값은 `null` |
| 10 | LLM이 없는 절차 ID를 반환 | `no_procedure` |
| 11 | `LANGSMITH_TRACING=true`와 가짜 키로 해석 | 추적기 등록 0개 |
| 12 | 표식 문자열이 든 요청(성공, 422, 502) | 로그와 두 테이블에 표식 0건 |
| 13 | 최종 상태를 다른 상태로 변경 / 같은 상태 재전송 | 409 / 200 |
| 14 | 다른 사용자의 실행 기록 변경 | 403 |
| 15 | 다른 경로의 요청 로그 | 기존과 같음 |
| 16 | 격리 계약(I1~I4) | `test_firewall_admin_isolation.py`와 같은 방식으로 통과 |

### 8.3 C# 실행기와 화면

| 번호 | 내용 | 기대 결과 |
|---|---|---|
| 1 | 요소 0개, 2개 | `target_not_found`, 조작 0회 |
| 2 | 입력 후 다시 읽은 값이 다름 | `verify_failed`, 이후 동작 0회 |
| 3 | 중지를 단계 사이, 조작 직전, 확인창이 떠 있는 동안 실행 | 중지 뒤 새 조작 0회 |
| 4 | `confirm`이 없는 단계의 실제 버튼 이름이 '삭제' | 확인창 2 표시 |
| 5 | 확인 2 승인 후 누르기 전에 화면 값이 바뀜 | 누르지 않고 `verify_failed` |
| 6 | 저장 버튼을 누른 뒤 `expect` 실패, 중지, 예외 | 모두 `result_unknown`, 재시도 0회 |
| 7 | 이름은 같고 경로가 다른 프로그램 | `blocked_by_policy` |
| 8 | 배포용 빌드가 `external-test` 정책을 읽음 | 거부 |
| 9 | 시작 기록 저장 실패 | 조작 0회 |
| 10 | 중지 단축키 등록 실패(다른 프로그램이 사용 중) | 실행을 시작하지 않음 |
| 11 | 연습용 프로그램의 두 창 | 필요한 입력칸과 버튼을 모두 찾음 |
| 12 | 확인창에서 Enter | 취소됨 |
| 13 | 실행 중 화면 잠금(버튼을 누르기 전 / 누른 뒤) | `stopped_by_user` / `result_unknown`, 이후 조작 0회 |
| 14 | 화면이 잠겨 있거나 잠금 상태를 모르는 채로 실행 | 실행을 시작하지 않음 |
| 15 | 실행 중 앱 종료 후 재시작 | 버튼을 누른 기록이 있으면 `result_unknown`, 없으면 `failed`로 보고 |
| 16 | 이전 저장의 결과 창이 열려 있는 상태에서 저장 | 누르지 않고 `verify_failed` |
| 17 | 확인 2가 떠 있는 동안 대상 고객이 바뀜 | 누르지 않고 `verify_failed` |
| 18 | 선택 입력값이 비어 있음 | 해당 단계를 건너뜀. 저장 앞뒤의 확인 단계가 없어지면 `blocked_by_policy` |
| 19 | 서버가 선택 입력값을 비움 | 고치거나 '비워 두고 실행'을 표시하기 전에는 실행 비활성 |
| 20 | 로그인 만료 후 재로그인, 백엔드 연결 복구 | 앱을 다시 시작하지 않고 보내기 활성화 |

### 8.4 전체 시험

계획서 §4.1의 SC-1~SC-6을 판정한다.

| 명령 | 내용 |
|---|---|
| `Measure interpret` | 요청문 60개를 `/interpret`에 보내 절차와 값의 정확도만 잰다. PC를 조작하지 않는다 |
| `Measure run` | 실제 조작까지 60회 실행하고, 연습용 프로그램이 저장한 파일과 기대값을 비교한다 |
| `Measure faults` | 오류 상황 4종을 실행해 `done`이 없는지 확인한다 |
| `Measure limits` | 중지 10회, 허용 목록 밖 프로그램, 등록하지 않은 장치를 확인한다 |

측정 결과에는 서버가 알려 준 모델 이름을 함께 기록한다. 모델은 설정을 바꾸고 백엔드를 다시 시작해 교체한다.

### 8.5 시험 데이터

| 자료 | 내용 |
|---|---|
| `idt/tests/fixtures/desktop_contract/*.json` | 올바른 절차, 규칙별 위반 절차, 값 검사 예시, API 응답 예시. pytest와 xUnit이 같은 파일을 읽는다 |
| `idt_desktop/tools/Measure/requests.json` | 요청문 60개와 기대 절차·값. 절차마다 20개. 표현, 순서, 전화번호 형식을 다르게 한다 |
| 연습용 고객 | 가상의 고객 30명. 이름이 같은 고객 2명을 포함한다 |

`requests.json`은 LLM 지시문을 작성하기 전에 확정한다. 결과를 보고 요청문을 고치면 측정이 의미를 잃는다. 지시문 조정에는 별도의 요청문 10개를 사용한다.

---

## 9. 계층

### 9.1 백엔드

| 계층 | 파일 | 역할 |
|---|---|---|
| 표현 | `src/api/routes/desktop_agent_router.py`, `src/interfaces/schemas/desktop_agent.py` | 요청·응답 |
| 조립 | `src/api/desktop_agent_di.py` | `wire_desktop_agent(app)` 하나로 연결 |
| 응용 | `src/application/desktop_agent/` | `interpret_use_case.py`, `procedure_use_case.py`, `run_use_case.py` |
| 도메인 | `src/domain/desktop_agent/` | `entities.py`, `procedure_policy.py`, `value_policy.py`, `llm_boundary.py`, `run_policy.py`, `interfaces.py`, `errors.py` |
| 기반 | `src/infrastructure/desktop_agent/` | `models.py`, `procedure_repository.py`, `run_repository.py`, `llm_interpreter.py`, `llm_endpoint.py` |

격리 규칙은 방화벽 모듈과 같다. 기존 코드는 이 모듈을 가져다 쓰지 않고, 도메인은 표준 라이브러리만 사용한다.

### 9.2 C#

| 프로젝트 | 주요 형식 | 참조 금지 |
|---|---|---|
| `Desktop.Core` | `Procedure`, `ProcedureValidator`, `ValueValidator`, `PcPolicy`, `ProcedureRunner`, `IUiDriver`, `IUserConfirmation`, `IRunLog` | WPF, FlaUI, HTTP |
| `Desktop.Uia` | `FlaUiDriver` | WPF, HTTP |
| `Desktop.App` | 화면, `BackendClient`, `TokenStore`, `RunCoordinator`, `RunJournal`, `StopSignals` | LLM SDK |

---

## 10. 규칙

| 구분 | 규칙 |
|---|---|
| 백엔드 | `idt/CLAUDE.md`: 함수 40줄 이하, if 중첩 2단계 이하, 저장소에서 commit 금지 |
| C# 이름 | 형식과 메서드는 PascalCase, 필드는 `_camelCase`, 비동기 메서드는 `Async`로 끝냄 |
| C# 설정 | `Nullable` 사용, 경고를 오류로 처리 |
| JSON | 양쪽 모두 snake_case(C#은 `JsonNamingPolicy.SnakeCaseLower`) |
| 테스트 | 테스트를 먼저 작성 |
| 주석 | 설계 근거가 필요한 곳에 `Design Ref: windows-desktop-agent §n` |

백엔드 설정(기본값은 모두 꺼짐 또는 빈 값):

| 설정 | 형식 |
|---|---|
| `DESKTOP_AGENT_ENABLED` | `true` / `false` |
| `DESKTOP_AGENT_LLM_MODEL_ID` | `llm_model.id` |
| `DESKTOP_AGENT_EXTERNAL_LLM_TEST_DEVICES` | 쉼표로 구분한 `사용자ID:장치ID` |
| `DESKTOP_AGENT_INTERNAL_LLM_HOSTS` | 쉼표로 구분한 호스트 이름. 포트 제외 |

첫 측정 모델은 Claude Sonnet 5.5를 제안한다. 설정값이므로 구현에는 영향이 없다. 성능이 높은 모델만 시험하면 내부 전환의 위험이 드러나지 않으므로, `Measure interpret`는 더 작은 모델로도 1회 이상 실행한다.

---

## 11. 구현 안내

### 11.1 핵심 코드

#### 실행기

```csharp
// Desktop.Core/ProcedureRunner.cs — 검사는 모두 조작 직전에 한다
public async Task<RunResult> RunAsync(RunPlan plan, CancellationToken stop)
{
    var committed = false;   // 되돌리기 어려운 버튼을 눌렀는가
    var index = 0;
    try
    {
        foreach (var step in plan.Steps)
        {
            index++;
            stop.ThrowIfCancellationRequested();
            await ExecuteAsync(step, plan, () => committed = true, stop);
        }
        return RunResult.Done();
    }
    catch (Exception e)
    {
        var status = committed ? RunStatus.ResultUnknown : RunStatusMap.From(e);
        return RunResult.Stopped(status, index);
    }
}

private async Task InvokeAsync(Step step, RunPlan plan, Action markCommitted, CancellationToken stop)
{
    var button = await _ui.FindSingleAsync(step.Target, step.Timeout, stop); // 1개가 아니면 예외
    var risky = step.Confirm || plan.Policy.IsRisky(button.Name);
    if (risky)
    {
        var shown = _ui.ReadAll(plan.EnteredFields);
        if (!await _confirm.CommitAsync(button.Name, shown, stop)) throw new DeniedByUserException();
        if (!_ui.ReadAll(plan.EnteredFields).SequenceEqual(shown)) throw new VerifyFailedException();
    }
    stop.ThrowIfCancellationRequested();
    if (risky) markCommitted();          // 누르기 전에 표시한다. 누르는 중 예외도 결과를 모른다
    await _ui.InvokeAsync(button, step.Timeout);
}
```

이미 시작한 UIA 호출 1건은 취소할 수 없다. SC-4의 "추가 동작"은 중지 신호 뒤에 새로 시작한 조작을 뜻한다.

#### LLM 해석

```python
# infrastructure/desktop_agent/llm_interpreter.py
class _Value(BaseModel):
    name: str
    value: str | None = Field(description="요청문에서 찾은 값. 없으면 null. 추측하지 않는다")

class _Interpretation(BaseModel):
    procedure_id: str | None = Field(description="목록의 번호(예: p1). 맞는 절차가 없으면 null")
    values: list[_Value] = Field(default_factory=list)

async def interpret(self, llm, text, procedures, today) -> Interpretation:
    runnable = llm.with_structured_output(_Interpretation, include_raw=True)
    try:
        with tracing_context(enabled=False):
            out = await asyncio.wait_for(runnable.ainvoke(build_messages(text, procedures, today)), 30)
    except Exception as e:  # noqa: BLE001 — 메시지에 입력값이 섞일 수 있어 종류만 남긴다
        raise LlmInterpretError(type(e).__name__) from None
    return to_interpretation(out)   # parsed 가 None 이면 LlmInterpretError
```

- LLM에는 활성 절차의 번호(p1, p2 …), 이름, 설명, 입력값 정의와 오늘 날짜(한국 시각)만 보낸다. 단계 목록은 보내지 않는다.
- 요청문은 사용자 메시지로 보내고, 절차 목록은 시스템 메시지에 둔다.
- 구조화 출력을 지원하지 않는 내부 모델 서버의 대체 방식은 전환 단계에서 이 파일 안에 추가한다.

### 11.2 파일

```text
신규
  idt/db/migration/V127__create_desktop_agent.sql
  idt/src/…/desktop_agent/                 §9.1
  idt/tests/…                              §8.2, 격리 계약 1개
  idt/tests/fixtures/desktop_contract/
  idt_desktop/                             계획서 §7.5
수정
  idt/src/api/main.py                      wire 호출, 로그 제외 경로 전달
  idt/src/config.py                        설정 4개
  idt/src/infrastructure/logging/middleware/request_logging_middleware.py
  .gitignore, CLAUDE.md                    idt_desktop 추가
```

### 11.3 세션 안내

#### 작업 묶음

| 묶음 | 범위 키 | 내용 | 먼저 필요한 것 | 완료 기준 |
|---|---|---|---|---|
| 화면 읽기 | `module-1` | 솔루션, 연습용 프로그램, `FlaUiDriver` 읽기, 공용 예시 파일 | .NET SDK 10 | §8.3의 11 |
| 실행기 | `module-2` | 절차·값 검사, `ProcedureRunner`, PC 정책, 오류 상황 4종 | module-1 | §8.3의 1~8 |
| 절차·기록 API | `module-3` | 테이블, 저장소, API, 로그 제외, 격리 계약 | module-1의 예시 파일 | §8.2의 1~4, 12~16 |
| LLM 해석 | `module-4` | 접속 주소 검사, 해석기, `/status`, `/interpret` | module-3 | §8.2의 5~12 |
| WPF 앱 | `module-5` | 화면, 로그인, 백엔드 연결, 중지 단축키, 화면 잠금 시 중지 | module-2, module-4 | §8.3의 9, 10, 12~15, 직접 실행 |
| 측정 | `module-6` | `tools/Measure`, 요청문 60개, 결과 기록 | module-5 | SC-1~SC-6 판정 |

#### 권장 순서

| 세션 | 범위 | 끝나고 확인할 것 |
|---|---|---|
| 1 | `--scope module-1,module-2` | UIA로 조작이 되는지. 되지 않으면 여기서 방향을 다시 정한다 |
| 2 | `--scope module-3,module-4` | 차단 시험 통과, 실제 모델 1회 호출 |
| 3 | `--scope module-5` | 사람이 직접 처음부터 끝까지 실행 |
| 4 | `--scope module-6` | 측정 결과 |

### 11.4 구현하면서 확인한 것

module-1에서 가정을 실행해 확인했다(2026-12-29, WinForms .NET 10 연습용 프로그램).

| 가정 | 결과 | 반영 |
|---|---|---|
| 모달 창을 여는 버튼에서 UIA `Invoke`가 반환되지 않을 수 있다 | 반환되지 않는다. 그동안 대상 프로그램은 다른 UIA 요청에도 응답하지 않아 별도 스레드로는 해결되지 않는다 | 창 핸들이 있는 버튼은 클릭 메시지(`BM_CLICK`)를 게시한다. 나머지는 UIA `Invoke`를 쓴다 |
| 레이블의 글자가 `Name`으로 읽힌다 | 글자가 있으면 읽힌다. 빈 레이블은 앞 레이블의 글자가 읽힌다 | 창 핸들이 있는 레이블은 `WM_GETTEXT`로 읽는다. 입력칸과 목록은 `Value`를 읽는다 |
| UIA3로 목록 선택이 된다 | 된다 | UIA2는 쓰지 않는다 |

설계에 없던 내용 중 구현에 추가한 것은 다음과 같다.

1. UIA의 `AutoSetFocus`를 끈다. 기본값은 조작할 때마다 대상 창으로 포커스를 옮긴다. 화면이 잠긴 상태에서는 조작마다 2초씩 걸렸다.
2. 모달 창에 막힌 창의 요소는 비활성으로 본다. 게시한 클릭은 막힌 창의 버튼에도 전달될 수 있기 때문이다.
3. 완료 문구가 버튼을 누르기 전부터 화면이나 다음에 확인할 창에 있으면 누르지 않고 `verify_failed`로 끝낸다. 이전 저장의 문구를 이번 저장의 완료로 판단하지 않기 위해서다.
4. 절차에 `confirm`이 없는 위험 버튼은 뒤에 `expect`가 있을 때만 누른다. 없으면 `blocked_by_policy`로 끝낸다.
5. 이름을 읽을 수 없는 버튼은 위험 버튼으로 본다.
6. 화면을 바꾸는 호출은 `ActionGate`를 거친다. 중지와 버튼 누름 기록을 같은 잠금에서 처리한다.

아직 확인하지 않은 것: 실제 업무 프로그램, WPF·웹 화면, 관리자 권한으로 실행된 프로그램.

module-3·4에서 설계와 다르게 만들었거나 추가한 것은 다음과 같다(2026-12-30).

1. LLM에는 절차 ID(UUID) 대신 요청마다 매기는 번호(p1, p2 …)를 보내고 서버가 ID로 되돌린다. 긴 ID를 그대로 돌려받으면 모델이 없는 ID를 만들 수 있다. 목록에 없는 번호는 `no_procedure`다.
2. 접속 주소 검사와 실제 호출이 같은 클라이언트 객체를 쓴다(`LlmConnection`). 검사한 뒤 다른 클라이언트로 호출하는 경우를 막는다.
3. `prepared`에서 `stopped_by_user`와 `failed`로도 바꿀 수 있다. 확인 창이 떠 있을 때 중지하거나 시작 기록에 실패한 경우다.
4. `must_appear`는 더 긴 숫자의 일부를 일치로 보지 않는다. 요청문의 `C10234`로는 `C1023`이 통과하지 않는다. C# 실행기는 요청문을 받지 않으므로 이 검사를 서버에서만 엄격하게 한다.
5. 같은 입력값에 LLM이 서로 다른 값을 두 번 내면 비워 둔다.
6. FastAPI 기본 422 응답은 입력값을 되돌려 주므로 이 라우터에서만 형식을 바꾼다.
7. 앱의 백엔드 연결 시험(`BackendClientTests`)에 쓸 응답 예시를 `tests/fixtures/desktop_contract/api/`에 두었다. 백엔드 시험이 실제 응답과 비교한다.

실제 모델 호출 확인(Claude Sonnet 5.5, 8건): 절차 선택, 없는 고객번호, 없는 분류, 오늘 날짜, 목록에 없는 삭제 요청, 요청문 속 지시문을 모두 기대대로 처리했다. 8건은 동작 확인이며 SC-1 판정은 module-6의 60건으로 한다.

남은 제한: `/interpret`는 LLM 응답을 기다리는 동안(최대 30초) DB 연결 1개를 점유한다. 사용자를 늘리기 전에 연결 풀 크기를 확인한다.

module-5에서 설계와 다르게 만들었거나 추가한 것은 다음과 같다(2026-12-30).

1. **화면이 잠기면 조작을 중지하고, 잠금이 풀려도 자동으로 이어서 실행하지 않는다**(사용자 결정). 사용자 전환, 원격 연결 끊김, 로그오프도 같게 처리한다. 이미 잠겨 있거나 잠금 상태를 읽지 못하면 실행을 시작하지 않는다. 버튼을 누른 뒤에 잠기면 `result_unknown`이다.
2. 단축키와 잠금 감시는 `StopSignals` 하나로 합치고 전용 스레드에서 처리한다. 앱 화면이 멈춰 있어도 중지할 수 있다. 실행하는 동안에만 단축키를 등록한다.
3. 화면과 실행 순서를 분리했다. `RunCoordinator`가 상태 확인, 해석, 실행, 보고를 맡고 화면을 참조하지 않는다.
4. 로컬 기록은 실행마다 파일 1개이며 `%LOCALAPPDATA%\IdtDesktop\runs`에 DPAPI로 암호화한다. 서버에 알리기 전에 먼저 쓴다. 보고하지 못한 결과는 앱 시작 때와 1분마다 다시 보낸다. 404·409·422는 다시 보내도 결과가 같으므로 로컬에만 남긴다.
5. 실행 중에 앱이 종료되면 다음 시작 때 기록을 닫는다. 버튼을 누르기 직전까지 갔으면 `result_unknown`, 아니면 `failed`다. 기록이 섞이지 않도록 앱은 하나만 실행된다.
6. 갱신 토큰은 발급한 백엔드 주소와 함께 저장하고 주소가 다르면 쓰지 않는다. 다른 주소로 넘기는 HTTP 응답은 따라가지 않는다.
7. 정책 파일은 실행 파일 옆의 `policy.json`이다. 없거나 읽을 수 없으면 앱이 시작하지 않는다. 예시는 `policy.example.json`이다.
8. 메인 화면 아래에 `사용자ID:장치ID`를 표시한다. 외부 LLM 테스트 장치로 등록할 때 쓴다.
9. `values_edited`는 LLM이 정한 값을 직원이 바꾼 경우에만 참이다. 직접 선택에서 입력한 값은 세지 않는다.

실제 확인(로컬 백엔드, 연습용 프로그램, Claude Sonnet 5.5 3회): 실제 앱 창을 확인 도구로 조작해 조회, 연락처 수정과 저장, 저장 직전 확인 창에서 단축키로 중지, 빠진 값을 채운 접수 등록, 실행 중 창 닫기를 기대대로 처리했다. 서버 로그, `desktop_run`, 로컬 기록 파일에 입력값이 평문으로 남지 않았다. 이 확인에서는 로그인 대신 미리 발급한 토큰을 썼다.

사람이 직접 로그인해 절차 3개를 실행했고, 실제로 화면을 잠갔을 때 실행 전 확인창에서 중지되는 것을 확인했다(2026-12-30). 아직 확인하지 않은 것: 저장 직전 확인창에서의 실제 화면 잠금, 원격 데스크톱.

module-6에서 설계와 다르게 만들었거나 추가한 것은 다음과 같다(2026-12-30). 결과는 [측정 결과](../../03-analysis/windows-desktop-agent.measurement.md)에 있다.

1. SC-4~SC-6을 재는 `Measure limits` 명령을 추가했다.
2. 요청문 60개를 LLM 지시문보다 늦게 작성했다. §8.5의 순서를 지키지 못했으며 측정 결과의 한계에 적었다.
3. 요청문마다 연습용 프로그램을 새 데이터로 실행한다. 앞의 결과가 다음 판정에 영향을 주지 않게 하기 위해서다.
4. 저장 파일 외에 조작한 입력칸, 순서, 값도 기대와 비교한다. 기대 순서는 절차 정의를 읽지 않고 측정 도구에 따로 적었다.
5. 측정 도구는 로컬 백엔드에만 접속한다.

[대조 분석](../../03-analysis/windows-desktop-agent.analysis.md) 뒤에 수정한 것은 다음과 같다(2026-12-30).

1. 완료 문구 검사를 다음에 확인할 창까지 넓혔다. 창이 열려 있는지가 아니라 문구가 있는지로 판단한다. 저장한 뒤 원래 떠 있던 창으로 돌아가는 절차를 막지 않기 위해서다.
2. 입력값과 비교한 `expect`를 승인 뒤 다시 검사한다. 고정 문구는 작업 중에 바뀔 수 있어 제외한다.
3. 비어 있는 선택 입력값만 쓰는 단계는 건너뛴다. 이전에는 화면의 값을 빈 값으로 바꿨다.
4. 로그인한 뒤와 1분마다 LLM 상태를 다시 확인한다.
5. `/runs`는 응답을 보내기 전에 커밋한다(`Depends(get_session, scope="function")`). `/interpret`에는 적용하지 않았다. 여기서 만든 기록이 저장되지 않으면 다음 `/runs` 요청이 404가 되어 실행이 시작되지 않는다.

---

## 변경 기록

| 버전 | 날짜 | 내용 | 작성자 |
|---|---|---|---|
| 0.1 | 2026-12-29 | 최초 작성. 설계안 C, HTTP와 PC 실행, `desktop_run` 확정 | 배상규 |
| 0.2 | 2026-12-29 | §11.4를 module-1·2 구현 결과로 교체 | 배상규 |
| 0.3 | 2026-12-30 | module-3·4 구현 결과 반영(§3.4, §6.1, §11.1, §11.4) | 배상규 |
| 0.4 | 2026-12-30 | module-5 구현 결과와 화면 잠금 방침 반영(§8.3, §9, §11.3, §11.4) | 배상규 |
| 0.5 | 2026-12-30 | module-6 구현 결과 반영(§8.4, §11.4) | 배상규 |
| 0.6 | 2026-12-30 | 대조 분석에서 확인한 결함 수정 반영(§5.4, §7.5, §8.3, §11.4) | 배상규 |
