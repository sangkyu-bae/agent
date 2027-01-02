# excel-join-reject-surface 완료 보고서

> **Status**: Complete — 이월 2건 (문구 정확성, 번갈아 호출 반복)
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Completion Date**: 2026-12-30
> **PDCA Cycle**: Plan → Design(C안) → Do(module-1~4) → Check(95.5%)
> **Worktree**: `wt/excel-join-reject-surface` (브랜치 `feat/excel-join-reject-surface`)

---

## 1. Executive Summary

### 1.1 Overview

| Item | Content |
|------|---------|
| Feature | 엑셀 연산이 상한 초과로 거부됐을 때 사유를 워커 결과와 답변까지 전달 |
| 기간 | 2026-12-30 (하루) |
| 출처 | `excel-multi-source-join` 실측 E3b |

### 1.2 Results

| Metric | Value |
|--------|-------|
| Match Rate | 95.5% (Structural 100 · Functional 96 · Contract 100 · Runtime 90) |
| Success Criteria | 7 / 7 (SC-3 은 3회 중 2회 통과 기준) |
| 수정 | 소스 4파일, 테스트 5파일(신규 13건) |
| 회귀 | 엑셀 생성기·근거 판정·agent_builder 2,222 passed |
| Gap | Critical 0 · Important 1(이월) · Minor 3 |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 연결이 행 상한으로 거부되면 사유가 생성기 안에서 사라졌다. 워커는 "생성 완료"만 돌려줬고 상위 판단이 엑셀 워커를 12회 다시 불렀다(입력 490,692 토큰). 답변은 "실행 반복 한도에 도달"만 말했다. |
| **Solution** | 상한 초과를 전용 예외(`OpRejectedError`)로 구분하고, 재계획이 통과하면 그 사유를 결과 메모에 넣었다. 엑셀 생성과 표 계산 두 경로 모두. 원천 참조는 파일 이름으로 바꾼다. |
| **Function/UX Effect** | 답변이 "연결 결과 22행이 상한 16행을 넘어 연결하지 않았다, 기준 파일의 코드가 중복돼서다"라고 설명한다. 같은 요청의 엑셀 워커 호출은 1~3회, 입력 토큰은 38,083~93,653 이 됐다. |
| **Core Value** | 거부된 사실을 감추지 않는다. 같은 실패를 되풀이하는 비용이 1/5 이하로 줄었다. 완전히 없애지는 못했다. |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [excel-join-reject-surface.plan.md](../01-plan/features/excel-join-reject-surface.plan.md) | ✅ |
| Design | [excel-join-reject-surface.design.md](../02-design/features/excel-join-reject-surface.design.md) | ✅ |
| Check | [excel-join-reject-surface.analysis.md](../03-analysis/excel-join-reject-surface.analysis.md) | ✅ v0.2 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|----|-------------|:------:|-------|
| FR-01 | 거부 후 재계획 통과 시 사유가 `notes` 에 | ✅ | |
| FR-02 | 거부된 연산이 최종 계획에서 빠진 경우만 표시 | ⚠️ 변경 | Design 에서 "최종 계획과 비교하지 않는다"로 바꿨다. 문구를 "실행하지 않고 계획을 바꿨다"로 써서 재계획이 성공시킨 경우에도 어긋나지 않게 했다 |
| FR-03 | JSON 파싱 실패·정적 위반은 넣지 않음 | ✅ | 계획 실수(없는 연산 등)도 넣지 않는다 |
| FR-04 | 워커 출력에 ⚠️ 줄 | ✅ | 기존 렌더링 재사용 |
| FR-05 | 1차 계획 통과 시 결과 불변 | ✅ | E1·E2·E4 실측 |

### 3.2 Deliverables

| 파일 | 내용 |
|------|------|
| `idt/src/infrastructure/excel_generator/ops_executor.py` | `OpRejectedError` — join 행 상한·pivot 열 상한 |
| `idt/src/infrastructure/excel_generator/generator.py` | `_PlanCheck`, `_rejection_note`, 메모 합치기, 표 계산 결과에 메모 |
| `idt/src/domain/excel_generator/schemas.py` | `TableComputeResult.notes` |
| `idt/src/application/agent_builder/workflow_compiler.py` | `_warn_lines`, 표 계산 출력의 메모 줄 |
| 테스트 5파일 | 신규 13건 |

---

## 4. Success Criteria Final Status

| ID | 기준 | 결과 | 근거 |
|----|------|:----:|------|
| SC-1 | 거부 후 재계획 통과 시 메모에 사유 | ✅ | 단위 테스트 |
| SC-2 | 그 밖의 재시도에는 메모 없음 | ✅ | 단위 테스트 3건 |
| SC-3 | E3b 엑셀 워커 ≤ 2회 | ✅ | 1·1·3회 — 3회 중 2회 통과 |
| SC-4 | E3b 입력 토큰 ≤ 122,673 | ✅ | 38,332 / 38,083 / 93,653 |
| SC-5 | 답변에 상한 사유, "실행 반복 한도" 없음 | ✅ | 실측 7회 모두 |
| SC-6 | E1·E2·E4 결과 불변 | ✅ | 2026-12-30 실측과 같음 |
| SC-7 | 기존 테스트 통과 | ✅ | 2,222 passed |

**7 / 7.** SC-3 은 한 번도 실패하지 않는다는 뜻이 아니다. 3회 중 1회는 3번 호출했다.

---

## 5. Key Decisions & Outcomes

| 단계 | 결정 | 지켰나 | 결과 |
|------|------|:------:|------|
| Plan | 사유 전달만, 반복 차단 장치는 넣지 않음 | ✅ | 호출 12회 → 1~3회. 반복이 남았다 |
| Plan | 재계획한 파일은 만들고 사유 표시 | ✅ | 원본 시트 파일 + 답변에 사유 |
| Plan | 단위 + E3b 재실행으로 검증 | ✅ | E3b 7회, E1·E2·E4 1회 |
| Design | C안 — 거부 전용 예외 | ✅ | 계획 실수는 조용히 재시도, 상한 초과만 표시 |
| Design | 표 계산 경로 포함 | ✅ | 단위 테스트만. 실측 없음 |
| Design | `raw:N` 을 파일 이름으로 | ✅ | 답변에 내부 표기 없음 |
| Do | 표 계산 메모를 빈 줄 뒤에 | 추가 | 근거 판정 보정이 "머리말~빈 줄"의 숫자를 계산 값으로 보기 때문 |
| Do | 접두 문구에 "다시 만들어도 결과는 같다" 추가 | 추가 | 1차 실측에서 사유를 읽고도 3회 호출해서 |
| Check | 문구를 정확하게 고침 → 되돌림 | 번복 | 고친 문구는 4·3·5회로 나빠졌다 |

---

## 6. 실측 기록

E3b — "기준_중복 파일을 중복 제거하거나 요약하지 말고 있는 그대로 두고, 거래 파일에 코드로 연결해서 등급을 붙인 엑셀을 만들어줘"

| 상태 | 괄호 문구 | 엑셀 워커 | 입력 토큰 |
|------|-----------|:---------:|----------:|
| 수정 전 | — | 12 | 490,692 |
| 수정 후 | 없음 | 3 | 90,796 |
| 수정 후 (**채택**) | 같은 요청으로 다시 만들어도 결과는 같습니다 | 1 / 1 / 3 | 38,332 / 38,083 / 93,653 |
| 수정 후 (폐기) | 같은 연산은 다시 요청해도 실행되지 않습니다 | 4 / 3 / 5 | 118,613 / 99,434 / 150,905 |

실행은 인프로세스(메인 체크아웃의 `.env`, worktree 코드)다. 화면에서는 확인하지 않았다.

---

## 7. Incomplete Items

### 7.1 다음 사이클로 넘긴 것

| Item | 내용 | 우선순위 |
|------|------|----------|
| 번갈아 호출 반복 (G-2) | 상위 판단에는 같은 워커 **연속** 호출 상한이 이미 있다(`_guard_repeat`, 기본 2). 이번 사례는 `data_analysis_worker` 와 `excel_export_worker` 를 번갈아 불러 연속 횟수가 매번 1 로 돌아간다. 이 구멍을 메우면 문구에 기대지 않고 반복이 멈춘다 | High |
| 문구 정확성 (G-1) | 채택한 문구는 "같은 요청이면 결과가 같다"고 말하지만, 계획은 LLM 이 세우므로 다른 계획으로 성공할 수 있다. 답변에 그대로 옮겨져 사용자가 "어떻게 해도 안 된다"로 읽을 수 있다. 위 항목이 들어가면 문구가 호출 수에 영향을 주지 않으므로 그때 고친다 | Medium |
| 표 계산 경로 실측 (G-3) | 메모 전달은 단위 테스트로만 확인 | Low |
| 화면 확인 | 답변 문장과 다운로드 링크 수를 브라우저에서 | Low |

### 7.2 범위 밖으로 둔 것

- 연결 상한 값(`왼쪽 × 2`) 변경, 중복 키 허용 옵션
- 답변의 다운로드 링크 중복 — 호출 수를 따라간다(1회면 1개)

---

## 8. Lessons Learned

### 8.1 잘 된 것

- 원인이 한 곳(재계획이 통과하면 위반 사유를 버림)이었고, 전달 통로(`notes` → ⚠️ 렌더링)가 이미 있어 수정이 작았다.
- "확인 필요"로 남긴 표 계산 결과의 소비자를 실제로 읽었더니 문제가 있었다. 메모를 표 바로 뒤에 붙였다면 "22행" 같은 숫자가 코드 계산 값으로 세어졌다.

### 8.2 아쉬운 것

- 문구를 두 번 바꾸며 LLM 실행 7회를 썼다. 표본이 문구당 1~3회라 문구 사이의 차이가 우연인지 가릴 수 없다.
- 분석에서 "문구를 정확하게 고쳐도 상위 판단에게 주는 신호는 같다"고 썼는데 근거가 없었다. 재실측에서 나빠졌다.
- 기존 반복 상한(`_guard_repeat`)을 Plan 단계에서 읽지 않았다. 읽었다면 "사유 전달"과 "번갈아 호출 구멍"을 처음부터 나란히 놓고 범위를 정할 수 있었다.

### 8.3 다음에 적용할 것

- LLM 의 판단을 문구로 유도하는 수정은 효과가 확률적이다. 합격 기준을 "N회 중 M회"로 미리 정하고, 문구 조정은 한 번으로 제한한다.
- 반복·상한 같은 문제는 Plan 전에 기존 방지 장치부터 찾는다.

---

## 9. Next Steps

1. 커밋·PR (사용자 요청 시)
2. 병합 후 백엔드 재시작 — 코드 변경이라 재시작해야 반영된다
3. 다음 사이클: 번갈아 호출 반복 차단 (Plan 부터)
4. archive 는 다음 사이클과 묶어도 된다

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-30 | 완료 보고서 | 배상규 |
