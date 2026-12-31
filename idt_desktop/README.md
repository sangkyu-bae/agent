# PC 작업 앱 실행 방법

자연어 요청을 받아 다른 Windows 프로그램의 화면을 대신 조작하는 앱이다. 이 문서는 개발자 PC에서 **가상 데이터만 있는 연습용 프로그램**으로 앱을 실행하는 순서를 설명한다.

> 이 문서의 설정은 요청문을 외부 LLM으로 보낸다. 실제 고객정보를 입력하지 않는다.

```text
PC 작업 앱  ──요청문──▶  백엔드(8031)  ──▶  LLM: 절차와 입력값 결정
    │      ◀──절차·값──
    └── 확인 2회 후 조작 ──▶  연습용 프로그램
```

## 1. 준비물

| 항목 | 확인 방법 |
|---|---|
| Windows, .NET SDK 10 | `dotnet --version`이 `10.`으로 시작 |
| 로컬 MySQL | Docker Desktop을 켜고 DB 컨테이너가 실행 중인지 확인. `V127` 마이그레이션과 연습용 절차 3개가 들어 있어야 한다 |
| 백엔드 `.env`와 가상환경 | 메인 체크아웃의 `idt/.env`, `idt/.venv`를 사용한다 |
| 로그인 계정 | 승인된 사용자 계정 |

아래 명령은 모두 PowerShell에서 실행하고, 시작 위치는 이 작업 폴더의 최상위(`wt\windows-desktop-agent`)다.

## 2. 처음 한 번만 할 일

### 2.1 빌드

```powershell
cd idt_desktop
dotnet build IdtDesktop.slnx -p:ExternalLlmTest=true
```

`-p:ExternalLlmTest=true`가 없으면 외부 LLM을 쓰는 정책 파일을 거부하고 앱이 시작하지 않는다.

### 2.2 정책 파일

앱이 접속할 백엔드와 조작해도 되는 프로그램을 정한다. `src\Desktop.App\policy.json`이 이미 있으면 건너뛴다. 없으면 `idt_desktop` 폴더에서 다음을 실행한다.

```powershell
$policy = Get-Content src\Desktop.App\policy.example.json -Raw | ConvertFrom-Json
$policy.backend = "http://localhost:8031"
$policy.data_boundary = "external-test"
$policy.allowed_processes[0].path = "$PWD\samples\PracticeApp\bin\Debug\net10.0-windows\PracticeApp.exe"
$policy | ConvertTo-Json -Depth 5 | Set-Content src\Desktop.App\policy.json -Encoding utf8
```

이 파일은 git에 올라가지 않는다.

### 2.3 장치 ID

앱을 한 번 실행하면 장치 ID가 생긴다. 다음 명령에서 값이 나오면 건너뛴다.

```powershell
Get-Content $env:LOCALAPPDATA\IdtDesktop\device
```

값이 없으면 `dotnet run --project src\Desktop.App -p:ExternalLlmTest=true`로 앱을 켰다가 로그인 창에서 닫는다.

## 3. 실행

PowerShell 창을 2개 사용한다.

### 3.1 창 1: 백엔드

`7`은 로그인할 계정의 사용자 ID다. 다른 계정을 쓰면 바꾼다.

```powershell
cd idt
$device = Get-Content $env:LOCALAPPDATA\IdtDesktop\device
$env:PYTHONUTF8 = "1"
$env:DESKTOP_AGENT_ENABLED = "true"
$env:DESKTOP_AGENT_LLM_MODEL_ID = "01a4c23b-ea23-11f1-a233-faa788cf91de"
$env:DESKTOP_AGENT_EXTERNAL_LLM_TEST_DEVICES = "7:$device"
$main = "..\..\..\agent\idt"
$opt = @("--port", "8031", "--lifespan", "off")
$opt += @("--env-file", "$main\.env")
& "$main\.venv\Scripts\python.exe" -m uvicorn src.api.main:app @opt
```

`Uvicorn running on http://127.0.0.1:8031`이 나올 때까지 기다린다. 1분 정도 걸릴 수 있다. 모델 ID는 로컬 DB `llm_model` 테이블의 Claude Sonnet 5.5다. `--lifespan off`는 예약 작업이 함께 실행되지 않게 한다.

### 3.2 창 2: 연습용 프로그램과 앱

```powershell
cd idt_desktop
Start-Process samples\PracticeApp\bin\Debug\net10.0-windows\PracticeApp.exe
dotnet run --project src\Desktop.App -p:ExternalLlmTest=true
```

연습용 프로그램은 하나만 켠다. 로그인하면 메인 화면 오른쪽 위에 `외부 LLM 테스트 중 · Claude Sonnet 5.5`가 표시된다. 다음부터는 로그인 없이 열린다(최대 7일).

## 4. 사용해 보기

고객번호는 `C1001`~`C1030`이다. 바꾼 값은 연습용 프로그램 옆의 `practice-data` 폴더에 저장된다. 처음 상태로 되돌리려면 연습용 프로그램을 닫고 이 폴더를 지운다.

| 순서 | 할 일 | 기대 결과 |
|---|---|---|
| 1 | `C1023 고객 정보 좀 보여줘`를 보내고 [실행] | 이름과 연락처가 표시된다 |
| 2 | `C1023 고객 연락처를 010-1234-5678로 바꿔줘`를 보내고 [실행], 저장 직전 확인에서 [진행] | `완료`. 연습용 프로그램의 연락처가 바뀐다 |
| 3 | 2번을 다른 번호로 다시 보내고 저장 직전 확인에서 `Ctrl+Shift+F12` | `중지했습니다`. 저장되지 않는다 |
| 4 | 2번을 다른 번호로 다시 보내고 저장 직전 확인에서 `Win+L`, 다시 잠금 해제 | `화면이 잠겨 조작을 멈췄습니다`. 저장되지 않고 이어서 실행하지도 않는다 |
| 5 | `C1023 고객 접수 등록해줘` | 접수 종류와 접수일이 비어 있고, 채우기 전에는 [실행]을 누를 수 없다. 등록한 뒤에는 연습용 프로그램의 `접수 입력` 창을 닫는다 |
| 6 | [직접 선택]에서 `고객 조회` 선택 | LLM 없이 값을 직접 입력해 실행한다 |

확인창에서 Enter를 누르면 취소된다. `결과 확인 필요`가 나오면 저장 버튼을 누른 뒤에 멈춘 것이므로 대상 프로그램에서 저장 여부를 직접 확인한다.

## 5. 종료

앱과 연습용 프로그램의 창을 닫고, 창 1에서 `Ctrl+C`를 누른다. 창 1에서 설정한 환경변수는 그 창을 닫으면 없어진다.

## 6. 문제 해결

| 증상 | 원인과 조치 |
|---|---|
| `정책 파일을 읽지 못해 시작하지 않습니다` | `policy.json`이 없거나, `-p:ExternalLlmTest=true` 없이 빌드했다. 2.1과 2.2를 확인한다 |
| `이미 실행 중입니다` | 앱은 하나만 실행된다. 열려 있는 창을 사용한다 |
| `백엔드에 연결하지 못했습니다` | 창 1의 백엔드가 준비되지 않았다. 주소가 `policy.json`의 `backend`와 같은지 확인한다 |
| `백엔드에서 PC 작업 기능이 꺼져 있습니다` | `DESKTOP_AGENT_ENABLED`를 설정하지 않았거나 다른 백엔드에 접속했다 |
| `이 PC에서는 외부 LLM을 사용할 수 없음` | 앱 아래쪽의 `사용자:장치` 값이 `DESKTOP_AGENT_EXTERNAL_LLM_TEST_DEVICES`와 다르다. 값을 맞추고 백엔드를 다시 시작한다 |
| `허용 목록에 없는 프로그램입니다` | `policy.json`의 `path`가 실행 중인 연습용 프로그램의 경로와 다르다 |
| `창이 없습니다` / `같은 창이 2개 이상입니다` | 연습용 프로그램을 하나만 켠다 |
| `이전 작업의 결과 문구가 남아 있습니다` | 대상 프로그램에서 이전 결과 창을 닫거나 화면을 새로 조회한다 |
| `입력칸이나 버튼을 사용할 수 없는 상태입니다` | 연습용 프로그램의 `접수 입력` 창이 열려 있으면 닫는다 |
| `중지 단축키를 다른 프로그램이 사용하고 있습니다` | `Ctrl+Shift+F12`를 쓰는 프로그램을 종료한다 |
| 빌드할 때 파일이 사용 중이라는 오류 | 앱과 연습용 프로그램을 닫고 다시 빌드한다 |

## 7. 저장되는 정보

앱은 `%LOCALAPPDATA%\IdtDesktop`에 다음을 저장한다.

| 파일 | 내용 |
|---|---|
| `device` | 장치 ID |
| `token` | 갱신 토큰(현재 Windows 사용자만 풀 수 있게 암호화) |
| `runs\` | 실행 기록(같은 방식으로 암호화, 앱을 시작할 때 30일이 지난 기록을 삭제) |

현재 백엔드는 로그인 토큰을 서버 로그에 평문으로 남긴다. 로그를 다른 사람에게 전달하지 않는다. 직원에게 배포하기 전에 수정해야 한다.

## 8. 측정

`tools\Measure`는 요청문 60개로 정확도와 안전 기준을 잰다. 3.1의 백엔드를 켜고, 앱과 연습용 프로그램은 닫은 상태에서 실행한다.

```powershell
cd idt_desktop
$c = Get-Credential   # 이메일과 비밀번호
$login = @{ email = $c.UserName; password = $c.GetNetworkCredential().Password } | ConvertTo-Json
$env:MEASURE_TOKEN = (Invoke-RestMethod http://localhost:8031/api/v1/auth/login -Method Post -ContentType "application/json" -Body $login).access_token
$device = Get-Content $env:LOCALAPPDATA\IdtDesktop\device
dotnet run --project tools\Measure -- run --device $device --out tools\Measure\results
```

| 명령 | 내용 | 외부 LLM 호출 | 시간 |
|---|---|---|---|
| `interpret` | 절차와 값의 정확도만 잰다. 모델을 비교할 때 쓴다 | 60회 | 1~2분 |
| `run` | 실제 조작과 저장까지 잰다 | 60회 | 약 4분 |
| `faults` | 오류 상황 4종 | 없음 | 약 1분 |
| `limits` | 중지 10회, 허용 목록, 등록하지 않은 장치 | 없음 | 약 1분 |

- 모델을 바꾸려면 `DESKTOP_AGENT_LLM_MODEL_ID`를 바꾸고 백엔드를 다시 시작한다.
- `run`과 `limits`를 실행하는 동안 화면을 잠그거나 `Ctrl+Shift+F12`를 누르지 않는다.
- 토큰은 15분 뒤 만료된다. 만료되면 다시 발급한다.
- 실행 기록이 `desktop_run` 테이블에 남는다.

결과와 한계는 `docs/03-analysis/windows-desktop-agent.measurement.md`에 있다.

설계와 검증 결과는 `docs/02-design/features/windows-desktop-agent.design.md`에 있다.
