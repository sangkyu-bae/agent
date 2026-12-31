# idt_desktop — 직원 PC 자동화

저장된 절차를 읽어 다른 Windows 프로그램의 화면을 조작한다. .NET 10, C#, FlaUI(UIA3), xUnit.
설계: `docs/archive/2026-12/windows-desktop-agent/windows-desktop-agent.design.md`

실행 방법: `README.md`

## 구성

| 폴더 | 내용 | 참조 금지 |
|---|---|---|
| `src/Desktop.Core` | 절차·값·PC 정책 검사, 실행기 | WPF, FlaUI, HTTP, 외부 패키지 |
| `src/Desktop.Uia` | 화면 읽기와 조작 (`FlaUiDriver`) | WPF, HTTP |
| `src/Desktop.App` | WPF 화면, 백엔드 연결, 토큰·실행 기록 저장, 중지 신호 | LLM SDK |
| `tools/Measure` | 60회 측정. 확인창 자동 승인 코드는 여기에만 둔다 | |
| `samples/PracticeApp` | 연습용 고객 관리 프로그램 (WinForms) | |
| `tests` | `Desktop.Core.Tests`, `Desktop.Uia.Tests`, `Desktop.App.Tests`, `Measure.Tests` | |

백엔드와 함께 쓰는 예시 파일은 `idt/tests/fixtures/desktop_contract/`에 있다. 검사 규칙을 바꾸면 이 파일을 먼저 고친다.

## 명령

```bash
dotnet test tests/Desktop.Core.Tests          # 화면 없이 실행
dotnet test tests/Desktop.App.Tests           # 연결·저장·중지·창. 앱이 실행 중이면 단축키 시험이 실패한다
dotnet test tests/Measure.Tests               # 측정 판정 규칙과 요청문 60개
dotnet test tests/Desktop.Uia.Tests           # 화면 시험. PC가 절전 상태가 아니어야 한다
dotnet build -p:ExternalLlmTest=true          # 개발자 PC에서 외부 LLM을 쓰는 1단계 테스트 빌드
```

앱은 실행 파일 옆의 `policy.json`이 있어야 시작한다. `src/Desktop.App/policy.example.json`을 같은 폴더에 `policy.json`으로 복사해 고치면 빌드할 때 함께 복사된다(git 제외).

화면 시험은 연습용 프로그램을 하나씩 띄우므로 동시에 두 번 실행하지 않는다. 연습용 프로그램을 직접 띄워 둔 상태에서도 실행하지 않는다.

## 규칙

- 테스트를 먼저 쓴다. 경고는 오류로 처리한다.
- LLM SDK를 참조하지 않는다. LLM은 백엔드만 호출한다.
- 화면을 바꾸는 호출은 `ActionGate`를 거친다. 중지 뒤에 새 동작이 시작되지 않게 한다.
- 되돌리기 어려운 버튼을 누른 뒤에는 실패 원인과 관계없이 `ResultUnknown`이고 다시 시도하지 않는다.
- 화면이 잠기면 중지하고, 풀려도 자동으로 이어서 실행하지 않는다.
- 확인창을 자동으로 승인하는 코드를 앱에 넣지 않는다. 측정 도구에만 둔다.
- 측정 결과를 보고 `tools/Measure/requests.json`을 고치지 않는다. 고치면 이전 결과와 비교할 수 없다.
- 서버로 보내는 결과와 로그에 입력값·화면 값을 넣지 않는다. 조회한 값은 화면과 암호화한 로컬 기록에만 남긴다. 예외는 종류만 남긴다.
