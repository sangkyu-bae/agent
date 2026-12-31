# 직원 PC 업무 자동화(Windows 프로그램): 방향과 LLM 사용 범위

> 작성 2026-12-29 · 기준 코드 master `c6ac3c3f`
> 상태: 방향 문서. 구현 코드는 아직 없다. 이후 `/pdca plan`의 입력으로 사용한다.
> "제안"으로 표시한 설정·모듈 이름은 코드에 없다. 코드 경로(`src/…`)는 `idt/`, 문서 경로는 저장소 루트 기준이다.

---

## 1. 결정과 권고

| 항목 | 내용 | 상태 |
|---|---|---|
| 개발 방식 | WPF로 Windows 프로그램을 만들고 기존 백엔드(`idt/`)를 사용한다 | **결정** |
| 테스트 | 개발자 PC에서 먼저 한다. 이때는 외부 LLM을 사용한다 | **결정** (2026-12-29) |
| 테스트 성공 후 | 내부 LLM만 사용한다 | **결정** (2026-12-29) |
| 이후 외부 LLM | 설계에서 안전지대(§6.5)를 확인한 뒤 사용자가 연다 | **결정** (2026-12-29) |
| 테스트 데이터 | 개발자 PC 테스트에서는 고객정보와 업무 시스템 화면을 사용하지 않는다 | 권고 |
| 업무 PC 확인 | 개발자 PC 테스트와 같은 시기에, LLM 없이 조작 가능 여부만 확인한다(§9) | 권고 |
| 역할 분담 | PC 프로그램은 화면 읽기·조작·안전장치를, 백엔드는 판단을 맡는다 | 권고 |
| 조작 수단 | Office COM, UIA, 화면 캡처 순으로 사용한다 | 권고 |
| 실행 방식 | 직원이 보고 있을 때만 실행한다 | 권고, 미확정 |
| 첫 대상 업무 | 정해지지 않음 | 미정 |

용어는 다음 뜻으로 사용한다.

- **외부 LLM**: 회사 밖 서버에서 실행되는 모델(OpenAI, Anthropic 등)
- **내부 LLM**: 회사가 관리하는 서버에서 실행하는 모델(vLLM 등). 화면 내용이 회사 밖으로 나가지 않는다
- **개발자 PC**: 이 프로그램을 개발하고 테스트하는 PC
- **업무 PC**: 보안 프로그램과 업무 프로그램이 설치된 직원 PC
- **UIA(UI Automation)**: 다른 프로그램의 버튼과 입력칸을 이름으로 찾아 읽고 누르는 Windows API
- **Office COM**: Excel·Outlook을 코드로 조작하는 인터페이스

---

## 2. 타당성 판단

방향은 타당하고, 개발자 PC에서 먼저 테스트하는 순서도 가능하다. 다만 이 테스트가 성공해도 아래 두 가지는 확인되지 않는다.

**테스트만으로 확인되지 않는 것**

- **내부 LLM으로도 되는가.** 컴퓨터 조작 벤치마크 OSWorld 2.0의 부분 점수는 지금 등록된 Claude Opus 5.5가 81.8%다. 회사 업무에 쓸 수 있는 라이선스의 공개 모델 중 확인한 것은 48.0%(Qwen3.8-27B)와 30.9%(Holo4-35B-A3B)다. 외부 LLM으로 통과한 절차가 내부 LLM에서 실패할 수 있으므로, 내부 후보 모델도 1단계 시험에 함께 넣는다(§3.2, §6.6).
- **업무 PC에서도 되는가.** 대상 업무 프로그램이 UIA로 보이는지, 보안 프로그램이 입력을 막는지는 업무 PC에서 확인해야 한다(§9).

**타당한 점**

- UIA, Win32, Office COM을 .NET에서 바로 사용할 수 있다.
- 모델 등록, 부서·사용자별 도구 권한, 실행 기록이 백엔드에 이미 있다. PC 프로그램에 다시 만들지 않아도 된다.
- 테스트에 사용할 외부 LLM이 이미 등록되어 있어 바로 시작할 수 있다.

**먼저 정할 것**

- 승인된 시나리오(`docs/USER-SCENARIOS.md` S1~S5)와 로드맵(`idt/docs/architecture/growing-agent-vision.md`)에 PC 조작 업무가 없다. 대상 업무를 정하고 시나리오에 추가할지 결정해야 한다.
- LLM 없이 절차만 실행하는 기능은 Power Automate Desktop과 겹친다. 자체 개발의 차이는 권한, 실행 기록, 에이전트 연결을 Agent Builder에서 함께 관리하는 점이다. 첫 업무로 두 방법을 비교한다.

---

## 3. 진행 단계

### 3.1 단계

| 단계 | 장소 | LLM | 할 일 | 다음 단계로 가는 조건 |
|---|---|---|---|---|
| 1. 테스트 | 개발자 PC. 백엔드도 같은 PC에서 실행 | **외부 LLM** | 읽기·쓰기·비전 기능을 만들고 연습용 프로그램으로 시험 | 성공 기준(§3.3) 통과 |
| 2. 내부 전환 | 내부 모델 서버에 접속되는 PC | **내부 LLM만** | 모델과 설정을 바꾸고 1단계 시험을 다시 실행(§3.4) | 같은 기준 통과, 외부 연결 0건 |
| 3. 업무 PC 시험 | 업무 PC 1대 | **내부 LLM만** | 보안 프로그램을 켠 채 실제 대상 프로그램으로 시험 | 대상 절차 통과 |
| 4. 배포 | 직원 PC | **내부 LLM만** | 서명한 설치 파일로 부서 1곳부터 배포 | — |

단계가 바뀌어도 C# 소스와 백엔드 코드는 그대로 사용하고 모델 등록, 설정, 실행 환경만 바꾼다. 이렇게 하려면 외부 LLM 차단 검사(§6.2 B)를 1단계에서 함께 만들고, 개발자 PC만 예외로 등록해야 한다.

### 3.2 1단계에서 지킬 조건

외부 LLM에서만 동작하는 코드를 만들면 2단계에서 다시 만들어야 한다. 이를 막기 위한 조건이다.

1. **LLM은 백엔드가 호출한다.** 1단계에서도 C#에서 직접 호출하지 않는다.
2. **특정 회사 모델의 전용 기능을 사용하지 않는다.** Claude의 컴퓨터 사용 도구를 쓰지 않고, §4의 명령을 JSON으로 출력하게 한다.
3. **좌표는 모델별로 변환한다.** Claude는 스크린샷의 픽셀 좌표를, Holo는 0~1000 비율 좌표를 반환한다.
4. **출력 형식은 JSON 스키마, JSON, 텍스트 순으로 대체한다.** 엄격한 JSON 스키마를 지원하지 않는 모델 서버가 있다. 같은 방식의 코드가 이미 있다(`src/infrastructure/multimodal/vision/base_vision_adapter.py:43`, `src/infrastructure/multimodal/vision/openai_compatible_vision_adapter.py:18`).
5. **내부 후보 모델도 같은 시험에 넣는다.** 공개 모델을 외부 호스팅 API로 호출하면 GPU를 준비하기 전에 결과를 확인할 수 있다. 제공사 계정과 API 키가 필요하다. OpenAI 호환 방식이라 모델을 등록할 때 `base_url`을 지정하면 되며(`src/infrastructure/llm/llm_factory.py:74`), 실제 호출은 확인이 필요하다.
6. **테스트 데이터만 사용한다.** 허용한 프로그램의 창만 읽고 캡처하며, 전체 화면 캡처는 만들지 않는다. 개발자 PC에 열려 있는 메신저·메일 화면이 외부로 나가는 것을 막기 위해서다. LangSmith API 키가 있으면 같은 내용이 LangSmith에도 전송된다(§6.3).

시험 대상은 다음과 같다.

| 대상 | 확인할 것 |
|---|---|
| 연습용 WinForms 프로그램(새로 만듦) | 조회, 입력·저장, 화면 이동. 저장된 값을 코드로 비교해 성공 여부를 판정한다 |
| 같은 프로그램, UIA 사용 안 함 | 화면 캡처와 비전 LLM만으로 같은 절차를 완료하는 비율 |
| Excel | Office COM으로 값 읽기와 쓰기 |

저장된 절차를 실행하는 방식과 LLM이 조작 순서를 정하는 방식은 나눠서 측정한다. 저장된 절차를 사용하면 LLM은 절차 선택과 입력값 결정만 하므로, 모델을 바꿔도 결과가 달라질 여지가 작다.

지금 등록된 모델 중 이미지 입력이 켜진 것은 Claude 3종과 gpt-4o, gpt-4o-mini다. 기본 모델 gpt-5.1은 꺼져 있으므로 비전 시험에는 다른 모델을 지정한다(2026-12-29 로컬 DB 조회).

### 3.3 성공 기준(초안)

절차 3개를 각 20회, 모두 60회 실행한다. 기준값은 초안이며 1단계를 시작하기 전에 확정한다.

| 항목 | 기준 |
|---|---|
| 잘못된 칸·버튼 조작, 잘못된 값 저장 | 0건 |
| 실패한 작업을 완료로 보고 | 0건 |
| 저장된 값이 기대값과 일치 | 57회 이상(95%) |
| 중지 단축키를 누른 뒤의 추가 동작 | 0건 |
| 허용 목록에 없는 프로그램의 조작·캡처 | 0건 |
| 화면 캡처와 비전 LLM만 사용한 시험 | 비율만 기록하고, 기준은 첫 측정 후 결정 |

60회 중 0건이어도 실제 오류율은 5%에 가까울 수 있다(95% 신뢰수준). 더 낮은 오류율이 필요한 업무는 횟수를 늘린다.

### 3.4 내부 LLM으로 전환(2단계)

1. 내부 모델 서버를 준비하고 `base_url`과 함께 모델을 등록한다. 기본 모델로는 지정하지 않는다. 기본 모델은 기존 웹 서비스와 함께 사용하는 DB 설정이라, 바꾸면 웹 서비스의 모델도 바뀐다.
2. PC 작업 전용 백엔드 인스턴스를 만들고(§6.2 C) §6.3 표의 "전환할 때 할 일"을 적용한다.
3. 외부 LLM 예외 목록을 비우고 내부 모델 서버를 허용 목록에 넣는다. PC 정책은 배포용으로 바꾼다(§6.4).
4. 1단계 시험을 같은 절차와 횟수로 다시 실행한다.
5. 실행하는 동안 외부로 나간 연결이 0건인지 방화벽 기록으로 확인한다.

모두 통과하면 이후 모든 PC 작업은 내부 LLM만 사용한다. 통과하지 못한 절차는 직원이 절차와 값을 직접 선택하는 방식(LLM 사용 안 함)으로 제공하거나 배포에서 제외하는 것을 권고한다. 외부 LLM으로 되돌리지 않는다.

---

## 4. 구조

```text
직원 PC (C# / .NET 10, 로그인한 사용자 세션에서 실행. 1단계에서는 개발자 PC)
  ├─ WPF 화면  : 트레이, 절차 선택, 실행 전 확인창, 진행 표시, 즉시 중지
  ├─ 로컬 정책 : 허용 프로그램 목록, 쓰기 동작 확인, 외부 LLM 허용 여부
  └─ 실행기    : ① Office COM  ② UIA  ③ 화면 캡처 + 좌표 클릭
        │
        │  WebSocket. PC가 백엔드로 먼저 접속
        ▼
백엔드 (기존 코드. 1단계는 개발 서버, 2단계부터는 PC 작업 전용 인스턴스)
  ├─ [신규]   장치 게이트웨이   : 장치 인증, 명령과 응답 연결
  ├─ [신규]   실행 전 검사      : 허용하지 않은 모델이면 실행 거부
  ├─ [신규]   desktop_task 노드 : 화면 읽기, 판단, 명령, 결과 확인 반복
  └─ [재사용] 모델 등록, 도구 권한, 실행 기록, 에이전트 빌더
        │
        ├─ 1단계      ─▶ 외부 LLM (예외로 등록한 개발자 PC만)
        └─ 2단계부터  ─▶ 내부 LLM·비전 LLM만 (vLLM 등, 외부 통신 차단)
```

PC 프로그램은 기존 도구처럼 MCP 서버로 만들지 않는다. 지금은 백엔드가 MCP 서버로 접속하는 방식이라, 직원 PC마다 들어오는 포트를 열어야 한다.

PC와 백엔드가 주고받는 메시지의 예(제안):

```jsonc
// 백엔드 → PC: 작업 시작. dataBoundary 는 이번 실행이 사용할 LLM의 위치다(internal | external)
// external 인데 PC 정책이 허용하지 않으면 PC가 거부하고 화면을 보내지 않는다
{ "type": "task.start", "taskId": "t-1", "procedure": "<절차 ID>", "dataBoundary": "external" }

// 백엔드 → PC: 동작 1건. ref 는 직전 화면 읽기에서 PC가 매긴 번호다
{ "type": "action", "id": "a-7", "op": "set_value", "snapshot": "s-12", "ref": "e14",
  "value": "2026-12-29", "expect": { "ref": "e14", "valueEquals": "2026-12-29" } }

// PC → 백엔드: 결과
{ "type": "action.result", "id": "a-7", "status": "done", "verified": true, "snapshot": "s-13" }
```

`status`는 `done`, `denied_by_user`, `blocked_by_policy`, `blocked_by_privilege`, `stale_ref`, `timeout` 중 하나다. 화면이 바뀌어 번호가 맞지 않으면 PC가 `stale_ref`로 거부한다. 브라우저 MCP가 사용하는 번호 방식(`[ref=eNN]`)과 같다.

---

## 5. C#으로 만들 기능

| 묶음 | 기능 | LLM의 역할 | 필요한 시점 |
|---|---|---|---|
| 읽기 | 트레이 상주 앱, 장치 등록·로그인, 서버 연결·재접속, 허용 프로그램 목록, 창 목록과 UIA 화면 읽기, 중지 단축키, 로컬 기록 | 없음 | 1단계 |
| 쓰기 | 버튼 누르기·값 입력(UIA 우선, 안 되면 SendInput), 실행 전 확인창, 실행 후 결과 확인, 저장된 절차 실행, Excel·Outlook COM | 절차와 입력값 선택 | 1단계 |
| 비전 | 창 단위 캡처, PC 안에서 고객정보 가리기, 스크린샷 좌표를 실제 화면 좌표로 변환 | 화면을 보고 위치 판단 | 1단계. 고객정보 가리기는 3단계 전 |
| 배포 | 코드 서명, MSI 설치 파일, 자동 업데이트, 외부 통신 차단 규칙 | 없음 | 3단계 전 |

- **WPF는 화면만 맡는다.** 조작은 UIA·Win32·COM이 하므로, 개발 분량은 대부분 실행기와 안전장치에 있다.
- **본체는 Windows 서비스로 만들지 않는다.** 서비스는 별도 세션에서 실행되어 사용자 화면을 조작할 수 없다.
- **.NET 10을 사용한다.** .NET 8과 9는 2026-11-10에 지원이 끝났다.
- **비전보다 UIA를 먼저 사용한다.** UIA는 확인창에 "등록 버튼을 누릅니다"라고 표시할 수 있다. 좌표 클릭은 무엇을 누르는지 프로그램이 알 수 없고, 실제 마우스를 사용하므로 그동안 직원이 PC를 쓰기 어렵다.
- **클릭마다 LLM에 맡기지 않는다.** 화면 순서가 정해진 업무는 절차를 백엔드에 데이터로 저장하고, C#이 그대로 실행한다. 특정 업무를 코어에 하드코딩하지 않는다는 원칙(`docs/USER-SCENARIOS.md` §1)과 같다.

**C#에 넣지 않는 것:** LLM 호출(내부 모델 포함), API 키, 프롬프트, 에이전트 반복, 권한 원본, 업무 규칙. 변경할 때마다 모든 PC에 다시 배포해야 하고, 키가 PC에 남는다.

---

## 6. LLM 사용 범위와 외부 차단

### 6.1 적용 범위

적용 대상은 PC 프로그램에서 시작한 실행 전체다. 기존 웹 서비스의 모델 설정은 바꾸지 않는다.

- **1단계:** 예외 목록에 등록한 개발자 PC만 외부 LLM을 사용한다. 다른 장치에서는 차단한다.
- **2단계부터:** 예외가 없다. 화면 내용(UIA로 읽은 글자, 스크린샷, 입력값), 처리 결과, 직원이 입력한 요청문을 외부 LLM과 외부 서비스로 보내지 않는다.

PC 프로그램은 LLM을 직접 호출하지 않는다. 실제 호출은 백엔드에서 일어나므로 차단도 백엔드까지 적용해야 한다.

### 6.2 차단 방법

| 방법 | 1단계 | 2단계부터 |
|---|---|---|
| A. PC 프로그램에 LLM 코드와 키를 두지 않음 | 적용 | 적용 |
| B. 실행 전 모델 호스트 검사 | 적용. 개발자 PC만 예외 | 적용. 예외 없음 |
| C. 전용 인스턴스와 외부 통신 차단 | 적용하지 않음 | 적용 |
| D. 화면 내용 격리 | 적용 | 적용 |

**A. PC 프로그램.** 통신 상대를 백엔드와 내부 업데이트 서버로 제한하고, 같은 내용의 Windows 방화벽 규칙을 설치 파일이나 그룹 정책으로 배포한다. 백엔드가 외부 LLM을 사용하겠다고 알려도 PC 정책이 허용하지 않으면 화면을 보내지 않는다.

**B. 백엔드의 실행 전 검사.** 실행에 사용하는 모든 모델의 호스트가 내부 목록에 있는지 검사하고, 하나라도 없으면 실행하지 않는다. 모델 정보에는 내부·외부 구분이 없다(`src/domain/llm_model/entity.py`). 외부 호스팅 API도 `base_url`로 등록하므로, `base_url`이 있는지로 판정하지 않고 호스트를 확인한다. `base_url`이 없는 모델은 제공사 기본 주소로 판정한다.

```python
def check_llm_hosts(device_id: str, model_hosts: set[str], cfg: DesktopAgentConfig) -> None:
    """실행에 사용할 모든 모델의 호스트를 검사한다. LLM을 쓰지 않으면 빈 집합이라 통과한다."""
    outside = model_hosts - cfg.internal_llm_hosts
    if outside and device_id not in cfg.external_llm_test_devices:
        raise ExternalLlmBlockedError(sorted(outside))
```

2단계로 전환할 때 이 코드는 바꾸지 않고 `external_llm_test_devices`만 비운다.

**C. 전용 인스턴스.** 2단계부터 PC 작업은 외부 API 키가 없고 외부 통신이 네트워크에서 차단된 백엔드 인스턴스에서 실행한다. 코드에서 빠뜨린 경로가 있어도 밖으로 나가지 않으므로 가장 확실한 방법이다. 적용 전에 기동 확인이 필요하다. `OPENAI_API_KEY`가 없으면 임베딩 객체를 만들 때 오류가 발생한다(2026-12-29 시험). 더미 값을 넣고 네트워크로 차단하거나 내부 임베딩으로 교체해야 한다.

**D. 화면 내용 격리.** 화면 내용은 `desktop_task` 노드 안에서만 사용한다. 대화 기록·메모리·분석 스냅샷·실행 기록에는 결과 코드, 건수, 화면 이름만 남기고, 고객정보가 담긴 결과는 직원 화면에 직접 표시한다. 인스턴스를 나눠도 DB는 함께 사용하므로, 원문을 저장하면 일반 인스턴스가 다음 질문 때 외부 모델에 보낼 수 있다. 확인용 원문은 PC의 로컬 기록이나, LLM 입력으로 사용하지 않는 별도 저장소에 둔다.

차단이 지켜지는지는 다음 시험으로 확인한다.

- PC 프로그램이 LLM SDK 패키지를 참조하면 빌드가 실패한다.
- 예외 목록이 비어 있으면 외부 모델을 사용하는 실행이 거부된다.
- 배포용 PC 프로그램이 외부 LLM을 허용하는 정책 파일을 거부한다.
- 2단계 인스턴스에서 외부로 나간 연결이 0건이다. LangSmith 전송도 포함한다.

### 6.3 외부로 나가는 경로와 전환할 때 할 일

에이전트 모델만 내부 모델로 바꾸면 아래의 나머지 경로가 남는다. 설정은 전용 인스턴스의 `.env`에서만 바꾼다.

| 경로 | 지금 동작 | 코드 | 전환할 때 할 일 |
|---|---|---|---|
| 에이전트·하위 에이전트 모델 | 각자 등록된 모델을 사용한다 | `src/application/agent_builder/workflow_compiler.py:845`, `src/application/agent_builder/workflow_compiler.py:1613` | PC 작업 에이전트와 하위 에이전트의 모델을 내부 모델로 지정 |
| 대체 모델 | 주 모델에 오류가 나면 등록된 다른 모델로 바꾼다 | `src/application/middleware/middleware_provider.py:122` | 해제하거나 내부 모델로 지정 |
| 입력 검사·대화 요약·메모리 추출·엑셀 분석 | 보조 모델을 사용한다. 요약과 추출은 보조 모델을 찾지 못하면 OpenAI를 직접 호출한다 | `src/config.py:44`, `src/api/main.py:1161`, `src/infrastructure/conversation/langchain_summarizer.py:42`, `src/infrastructure/memory/extractor.py:93` | `UTILITY_LLM_MODEL_NAME`에 내부 모델 이름 지정. 이름이 틀리면 관리자 기본 모델을 사용하므로 기동 로그 확인 |
| 근거 판정 | 기본값은 `gpt-4o`다. 판정 모델을 찾지 못하면 OpenAI를 직접 호출한다 | `src/config.py:180`, `src/infrastructure/hallucination/adapter.py:144` | `GROUNDING_JUDGE_MODEL`을 빈 값으로 지정(보조 모델을 사용) |
| 검색 파이프라인 | 기본값은 `gpt-4o-mini`다. `JUDGMENT_BACKEND=jev`면 외부 판정 서비스를 호출한다(기본 off) | `src/config.py:225`, `src/application/agent_builder/workflow_compiler.py:2379`, `src/config.py:490` | `SEARCH_PIPELINE_MODEL_NAME`을 빈 값으로 지정(에이전트 모델을 사용) |
| 문서 검색 임베딩 | OpenAI 임베딩만 지원한다 | `src/infrastructure/embeddings/embedding_factory.py:24` | PC 작업에 문서 검색을 연결하지 않거나 내부 임베딩 추가 |
| LangSmith 추적 | API 키가 있으면 `LANGSMITH_TRACING=false`여도 실행 내용을 전송한다(2026-12-29 시험) | `src/infrastructure/langsmith/langsmith.py:27`, `src/application/agent_builder/run_agent_use_case.py:1326` | `LANGCHAIN_API_KEY`와 `LANGSMITH_API_KEY` 제거 |
| 웹 검색·이미지 생성·외부 발송 도구 | 도구 인자로 화면 내용이 나갈 수 있다 | `src/domain/agent_builder/tool_registry.py:117`, 외부로 연결되는 MCP 서버 | PC 작업과 같은 에이전트에 연결하지 않음. MCP 서버는 따로 실행되므로 C만으로는 막히지 않음 |
| 다음 질문 | 이전 결과를 다음 실행의 모델 입력에 다시 넣는다 | `src/application/agent_builder/run_agent_use_case.py:1909` | D 적용 |

### 6.4 설정(제안)

백엔드 `.env`:

| 설정 | 기본값 | 1단계 | 2단계부터 |
|---|---|---|---|
| `DESKTOP_AGENT_ENABLED` | `false` | `true` | `true` |
| `DESKTOP_AGENT_EXTERNAL_LLM_TEST_DEVICES` | 빈 값(모두 차단) | 개발자 PC의 장치 ID | **빈 값** |
| `DESKTOP_AGENT_INTERNAL_LLM_HOSTS` | 빈 값 | 빈 값 | 내부 모델 서버 호스트 |

1단계 PC 정책 파일 `desktop-policy.json`:

```json
{
  "backend": "ws://localhost:8000/ws/desktop",
  "dataBoundary": "external-test",
  "allowedProcesses": ["PracticeApp", "EXCEL"],
  "captureEnabled": true
}
```

2단계부터 사용하는 배포용 PC 정책 파일:

```json
{
  "backend": "wss://<내부 백엔드 주소>/ws/desktop",
  "dataBoundary": "internal",
  "allowedProcesses": [],
  "captureEnabled": false
}
```

배포용 프로그램에는 `external-test`를 읽는 코드를 넣지 않는다. 정책 파일을 고쳐도 외부 LLM이 열리지 않게 하기 위해서다.

```csharp
enum DataBoundary { Internal, ExternalTest }

static DataBoundary ReadBoundary(string value) => value switch
{
    "internal" => DataBoundary.Internal,
#if EXTERNAL_LLM_TEST   // 1단계 테스트 빌드에서만 정의한다
    "external-test" => DataBoundary.ExternalTest,
#endif
    _ => throw new InvalidDataException($"허용하지 않는 dataBoundary: {value}"),
};
```

- 외부 LLM을 켜고 끄는 값 하나로 만들지 않고 장치 목록으로 만든다. 값 하나로 만들면 모든 PC에서 함께 열린다.
- 백엔드 목록과 PC 정책이 모두 허용해야 외부 LLM을 사용한다. 한쪽만 바꾸면 열리지 않는다.
- 배포용 정책 파일은 서명하고, 백엔드를 거치지 않고 설치 파일이나 그룹 정책으로 배포한다.

### 6.5 안전지대: 전환 후 외부 LLM을 여는 조건(초안)

안전지대는 외부 LLM에 보내도 된다고 확인한 절차·화면·항목의 목록이다. 2단계 이후에 외부 LLM을 다시 사용하려면 아래 조건을 모두 확인해야 한다. 조건은 초안이며 설계 단계에서 확정한다. 1단계의 예외는 개발자 PC와 테스트 데이터에만 해당하며, 업무 화면을 외부로 보내는 근거로 사용하지 않는다.

1. 준법감시 부서가 외부 생성형 AI를 사용할 근거와 보낼 수 있는 정보의 범위를 문서로 확인했다.
2. 절차마다 외부로 보내는 항목이 정해져 있고, 고객정보가 표시되는 화면은 들어 있지 않다.
3. 시험 실행에서 외부로 나간 요청 본문을 모두 기록했고, 정해진 항목 밖의 내용이 없다.
4. 외부로 보낸 내용과 시각을 사내에서 조회할 수 있다.
5. 허용 목록을 비우면 차단 상태로 돌아가는 것을 시험했다.

설계 문서에 다섯 조건의 확인 결과를 적고 사용자가 승인하면 §1의 결정을 갱신한다. 이때 절차 단위의 허용 목록을 추가한다. 처음에는 스크린샷을 제외하고 UIA로 읽은 글자만, 절차 1개부터 여는 것을 권고한다.

PII 마스킹은 2번 조건을 대신하지 못한다.

- 기본값은 검출만 하고 가리지 않는 `shadow`다(`src/config.py:358`).
- 대상은 주민등록번호·전화번호·이메일·카드·계좌다(`src/config.py:360`). 이름·주소·대출 내용은 대상이 아니다.
- 이미지는 검사하지 않고 그대로 전달한다(`src/application/pii_masking/message_masker.py:40`).

### 6.6 내부 모델 후보

지금 등록된 모델 8개는 모두 OpenAI·Anthropic 모델이다(2026-12-29 로컬 DB 조회). 2단계 전에 내부 모델 서버와 모델을 정해야 한다.

| 모델 | 라이선스 | OSWorld 2.0 부분 점수 | 완전 성공 | FP8 가중치 | 1단계에서 시험하는 방법 |
|---|---|---|---|---|---|
| Qwen3.8-27B | Apache 2.0 | 48.0% | 19.4% | 30.9GB | OpenRouter API |
| Holo4-35B-A3B | Apache 2.0 | 30.9% | 12.3% | 37.6GB | H Company API |
| Holo4-27B | CC BY-NC 4.0(비상업) | 61.7% | 41.5% | 35.9GB | 제외. 회사 업무에 사용하려면 별도 계약 필요 |
| Claude Opus 5.5(비교용) | 외부 모델 | 81.8% | 48.7% | — | 이미 등록됨 |

- 점수는 각 제작사가 발표한 값이고 실행 조건이 서로 다르다. OSWorld 2.0은 여러 프로그램을 오가는 긴 작업 108개로 구성되어, 화면 순서가 정해진 짧은 업무와 차이가 있다. 한국어 업무 프로그램의 결과는 직접 측정해야 한다.
- GPU 메모리는 표의 가중치 크기보다 더 필요하다. 이미지 처리와 긴 입력에 추가로 사용한다.

---

## 7. 백엔드: 재사용과 신규

**재사용:** 모델 등록과 내부 모델 연결, 부서·사용자별 도구 권한, 실행 기록(`ai_run`·`ai_tool_call`), 에이전트 빌더.

신규 기능은 방화벽 관리(`src/api/firewall_admin_di.py`)처럼 기본으로 꺼진 독립 모듈로 만든다. 아래 항목은 새로 만들거나 고쳐야 하며, 모두 1단계에 필요하다.

| 지금 상태 | PC 조작에 그대로 쓰면 | 코드 |
|---|---|---|
| WebSocket에 명령을 보내고 응답을 기다리는 기능이 없다. 동시 연결은 100개다 | PC에 일을 시키고 결과를 받을 수 없다 | `src/infrastructure/websocket/connection_manager.py:13`, `src/api/main.py:7171` |
| 접속 토큰을 URL에 싣고, 수명이 15분이다 | 로그에 남을 수 있고 상주 앱에 맞지 않는다 | `src/infrastructure/websocket/auth.py:16`, `src/infrastructure/config/auth_config.py:8` |
| 도구가 준 이미지를 문자열로 바꾼다 | 스크린샷이 base64 글자로 LLM에 들어간다 | `src/infrastructure/mcp/tool_adapter.py:189` |
| 도구 호출이 워커 실행당 기본 2회, 최대 20회다 | 조작이 중간에 끊긴다. 전용 노드가 필요하다 | `src/domain/agent_builder/policies.py:293` |
| 승인은 에이전트 소유자만 하고, 승인 대기 시 실행이 끝난다 | PC 앞 직원이 확인할 수 없고, 재개할 때 화면이 바뀌어 있다 | `src/domain/approval/policies.py:83`, `src/application/agent_builder/supervisor_nodes.py:842` |
| 지시문 검사는 사용자 채팅만 대상이다 | 화면 속 악성 지시문이 통과한다 | `src/domain/prompt_guard/schemas.py:23` |

---

## 8. 위험

| 위험 | 내용 | 대응 |
|---|---|---|
| 내부 전환 실패 | 외부 LLM으로 통과한 절차가 내부 LLM에서 실패할 수 있다. 공개 벤치마크의 점수 차이가 크다(§6.6) | 1단계에서 내부 후보 모델도 시험하고, 저장된 절차 실행을 기본으로 한다 |
| 테스트 중 외부 전송 | 개발자 PC에 열려 있는 다른 창이나 실제 업무 자료가 외부 LLM으로 나갈 수 있다 | 허용한 프로그램의 창만 읽고 캡처, 테스트 데이터만 사용 |
| 보안 프로그램 충돌 | 키보드보안·문서보안이 입력이나 캡처를 막는지 공개 자료에서 찾지 못했다. 관리자 권한 창에서는 SendInput이 막혀도 오류가 나지 않는다 | 업무 PC 확인(§9)을 1단계와 같은 시기에 진행 |
| 전 직원 PC의 원격 조작 통로 | 백엔드가 침해되면 연결된 모든 PC가 대상이 된다 | 허용 목록·확인·중지를 PC에서 강제하고, 목록은 백엔드를 거치지 않고 배포 |
| 화면 속 지시문 | 화면에 적힌 문장을 모델이 명령으로 받아들일 수 있다 | 화면 글자를 데이터로 구분해 전달하고, 쓰기 동작은 직원이 확인 |
| 규제 | 금융회사가 내부망에서 외부 생성형 AI를 사용하려면 혁신금융서비스 지정이 필요하다. 망분리 완화 방안은 2027년 1분기 예정이다 | 1단계는 업무 시스템과 분리해 진행하고, 2단계부터 외부 LLM 차단 |
| 노무 | 화면을 캡처하는 프로그램은 감시 목적이 아니어도 '근로자 감시 설비'로 볼 수 있다는 해설이 있다. 해당하면 노사협의회 협의 사항이다 | 3단계 전에 인사·법무 확인 |

규제는 기사와 업체 자료로, 노무는 검색 요약으로만 확인했다. 법령 원문은 확인하지 못했다.

---

## 9. 조작 가능 여부 확인 프로그램

LLM, WPF, 백엔드 없이 콘솔 프로그램으로 확인한다. 개발자 PC에서 먼저 실행해 보고, 업무 PC에서는 보안 프로그램을 켠 채 대상 프로그램 1개를 확인한다. LLM을 사용하지 않으므로 업무 PC에서도 1단계와 같은 시기에 진행할 수 있다.

1. **읽기:** 업무에 필요한 버튼과 입력칸이 이름이나 ID로 보이는가
2. **입력:** 값을 넣고 눌렀을 때 프로그램이 실제로 받아들이는가
3. **캡처:** 창을 찍었을 때 검은 화면이 아닌가

업무 PC의 결과에 따라 1단계에서 먼저 만들 기능이 달라진다.

| 업무 PC 결과 | 다음 |
|---|---|
| 1·2 통과 | UIA 기능부터 개발. 비전은 보조로 사용 |
| 1만 통과 | 읽기 전용으로 한정하거나 보안 부서와 예외 협의 |
| 1 실패, 3 통과 | 비전 기능과 내부 비전 모델 확보가 먼저 |
| 1·3 실패 | PC 조작을 중단하고 DB·API 연동으로 전환 |

1번 확인용 코드다. .NET SDK 10.0.405로 빌드해 개발자 PC의 연습용 WinForms 창에서 동작을 확인했다(2026-12-29).

준비:

```powershell
winget install --id Microsoft.DotNet.SDK.10
# 패키지를 찾지 못하는 오류(NU1100)가 나면 패키지 저장소를 등록한다
dotnet nuget add source https://api.nuget.org/v3/index.json -n nuget.org
```

```csharp
// TargetFramework: net10.0-windows
// dotnet add package FlaUI.UIA3 --version 5.0.0
// 실행: probe.exe <프로세스 이름, .exe 제외>
using System.Diagnostics;
using FlaUI.Core.Definitions;
using FlaUI.UIA3;

Console.OutputEncoding = System.Text.Encoding.UTF8;

var hwnd = Process.GetProcessesByName(args[0])
    .First(p => p.MainWindowHandle != IntPtr.Zero).MainWindowHandle;

using var automation = new UIA3Automation();
int total = 0, usable = 0;

// 제목 표시줄의 최소화·닫기 버튼은 모든 창에 있으므로 제외한다
var elements = automation.FromHandle(hwnd).FindAllChildren()
    .Where(c => c.Properties.ControlType.ValueOrDefault != ControlType.TitleBar)
    .SelectMany(c => c.FindAllDescendants().Prepend(c));

foreach (var e in elements)
{
    total++;
    bool canInvoke = e.Patterns.Invoke.IsSupported;
    bool canSetValue = e.Patterns.Value.IsSupported
        && !e.Patterns.Value.Pattern.IsReadOnly.ValueOrDefault;
    if (!canInvoke && !canSetValue) continue;

    usable++;
    Console.WriteLine($"[e{usable}] {e.Properties.ControlType.ValueOrDefault} " +
        $"name='{e.Properties.Name.ValueOrDefault}' id='{e.Properties.AutomationId.ValueOrDefault}' " +
        $"invoke={canInvoke} value={canSetValue}");
}
Console.WriteLine($"전체 {total}개 중 조작 가능 {usable}개");
```

- 조작 가능 0개면 UIA로 조작할 수 없는 창이다. 업무에 필요한 버튼과 입력칸이 목록에 모두 있는지도 확인한다.
- 출력에 화면 글자가 섞이므로 테스트 데이터로 실행한다.
- WinForms 프로그램은 UIA3에 일부 버그가 있어 `FlaUI.UIA2`로도 시험한다.

---

## 10. 남은 결정

| 번호 | 질문 | 권고 | 필요한 시점 |
|---|---|---|---|
| 1 | 1단계 성공 기준(§3.3)을 이대로 쓰는가 | 초안대로 시작 | 1단계 전 |
| 2 | 첫 업무와 대상 프로그램은 무엇인가 | API나 DB로 연결할 수 없는 프로그램에서, 화면 순서가 고정된 조회 업무 하나. 대상이 웹이면 브라우저 MCP에 입력 기능을 추가하는 방법을 먼저 검토(현재는 클릭·추출만 지원) | 업무 PC 확인 전 |
| 3 | 내부 모델과 모델 서버를 무엇으로 하는가 | 1단계에서 후보 모델을 외부 API로 시험한 결과로 결정 | 2단계 전 |
| 4 | PC 작업 전용 백엔드 인스턴스를 두는가(§6.2 C) | 둔다 | 2단계 전 |
| 5 | 무인 실행이 필요한가 | 직원이 보고 있을 때만 실행 | 3단계 전 |
| 6 | `docs/USER-SCENARIOS.md`에 PC 작업 시나리오를 추가하는가 | 첫 업무가 정해진 뒤 추가 | 3단계 전 |

---

## 11. 근거 자료 (2026-12-29 확인)

**Windows·.NET**

- [.NET 8·9 지원 종료](https://devblogs.microsoft.com/dotnet/dotnet-8-9-end-of-support/)
- [서비스와 사용자 세션](https://learn.microsoft.com/en-us/archive/blogs/winsdk/launching-an-interactive-process-from-windows-service-in-windows-vista-and-later)
- [SendInput의 권한 제한](https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendinput)
- [화면 캡처 차단 창](https://learn.microsoft.com/en-us/windows/win32/api/winuser/nf-winuser-setwindowdisplayaffinity)
- [FlaUI](https://github.com/FlaUI/FlaUI) (MIT, 5.0.0)
- [Power Automate 라이선스](https://learn.microsoft.com/power-platform/admin/power-automate-licensing/types): 로컬 수동 실행은 무료이고 절차 공유는 안 된다. 외부 통신이 제한된 PC에서 쓸 수 있는지는 확인하지 못했다

**모델과 정확도**

- [Holo4 발표](https://hcompany.ai/holo4): §6.6 표의 점수. Holo4와 비교 모델의 OSWorld 2.0 부분 점수와 완전 성공률
- [OSWorld 2.0 순위표](https://leaderboard.steel.dev/leaderboards/osworld-2.md): 지표 설명과 실행 조건별 결과
- [Holo4-35B-A3B](https://huggingface.co/Hcompany/Holo4-35B-A3B), [Holo4-27B](https://huggingface.co/Hcompany/Holo4-27B), [Qwen3.8-27B](https://huggingface.co/Qwen/Qwen3.8-27B): 라이선스
- [Holo 로컬 실행](https://hub.hcompany.ai/models-api/local-inference.md): vLLM 실행 방법과 가중치 크기
- [Holo 좌표 형식](https://hub.hcompany.ai/models-api/element-localization.md): 0~1000 비율 좌표
- [Qwen3.8-27B 호스팅(OpenRouter)](https://openrouter.ai/qwen/qwen3.8-27b), [H Company API](https://hub.hcompany.ai/api-reference.md): OpenAI 호환 API
- [Claude 컴퓨터 사용 도구](https://platform.claude.com/docs/en/agents-and-tools/tool-use/computer-use-tool): 픽셀 좌표. 정밀도나 민감정보가 필요한 작업은 사람 감독 없이 사용하지 말라고 안내한다

**규제·노무**

- [생성형 AI 혁신금융서비스 지정](https://www.etnews.com/20260701000590)
- [망분리 SaaS 예외 범위](https://www.rsupport.com/blog/ai-security-network-separation-finance/)
- [망분리 완화 계획](https://zdnet.co.kr/view/?no=20261105102554)
- [근로자 감시 설비 판례(대법원 2018도1917)](https://law.go.kr/LSW/precInfoP.do?precSeq=238999)

---

## 변경 기록

| 날짜 | 내용 |
|---|---|
| 2026-12-29 | 최초 작성. 외부 LLM 차단 결정과 안전지대 조건 초안 기록 |
| 2026-12-29 | 결정 변경: 개발자 PC 테스트에서는 외부 LLM을 사용하고, 테스트에 성공하면 내부 LLM만 사용한다. 단계, 성공 기준, 전환 절차, 내부 모델 후보를 추가 |
