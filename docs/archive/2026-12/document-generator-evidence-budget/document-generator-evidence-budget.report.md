# document-generator-evidence-budget Completion Report

> **Summary**: 보고서·발표자료·엑셀·표 계산 노드에 넘기는 근거를 "앞에서부터 20,000자"에서 "워커별 균등 할당 + 앞·뒤 보존"으로 바꿔, 뒤에 수집된 도구 결과가 결과물에서 통째로 사라지던 문제를 고쳤다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Completed — 코드 PR #242 (`feat/document-generator-evidence-budget`, base `cae77ccd`), 문서 아카이브 PR 별도

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 생성기 근거 할당 정책(document-generator-evidence-budget) |
| 시작 | 2026-12-05 (자연어 에이전트 생성 화면 검증 P1-1 에서 발견) |
| 완료 | 2026-12-05 |
| 범위 | domain 정책 1 + 컴파일러 조립 메서드 + 노드 4곳 + DI |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| Match Rate | Check 95.25% → Act-1 후 약 96.8%(재추정) |
| Success Criteria | 7/7 충족(SC-7 은 정의 기준 충족, 실행 전체 비용 증가는 별도 기록) |
| 변경 | 신규 1(정책 162줄) · 수정 2(+78/−13) · 테스트 신규 2(39건) |
| 회귀 | 전체 15,830 passed / 55 failed — 55건 모두 변경 전과 동일(신규 0) |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 생성기가 근거를 앞에서 20,000자만 써서, 삼성전자 투자 보고서 재현에서 공시 목록(23,470자) 하나가 상한을 다 차지했다. 재무·현재가·주가 도구는 모두 성공했지만 보고서 2·3장에 "근거 자료에 재무 수치가 포함되어 있지 않다"가 적혔다. |
| **Solution** | domain `EvidenceBudgetPolicy`가 ① JSON 근거를 공백 없이 재직렬화(44,971→32,291자) ② 짧은 워커부터 균등 몫을 채우고 남는 몫을 큰 워커에 재분배 ③ 잘리는 워커는 앞 60%·뒤 40%를 남기고 `…(중간 N자 생략)…` 표시. 컴파일러 `_split_budgeted_context`를 문서생성기·엑셀·표 계산·발표자료 4노드가 쓴다. |
| **Function/UX Effect** | 같은 요청 실런(`0db1cc59`)에서 근거 20,000자에 워커 5개가 모두 들어갔고, 보고서에 매출·영업이익·부채 3개년 표와 현재가 190,900원·기술지표가 실렸다. 보고서 수치 5개를 근거 원문과 대조해 모두 일치. 문서생성기 포함 supervisor 묶음 호출 17회 동일, 입력 토큰 −5%. |
| **Core Value** | "도구를 추가하면 에이전트가 그 도구로 실제 업무를 한다"는 약속이 결과물 단계에서 깨지지 않는다 — 도구를 여러 개 붙일수록 뒤쪽 결과가 사라지던 구조적 결함 제거. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 상태 | 증거 |
|---|---|:-:|---|
| SC-1 | 재현 보고서에 재무·현재가·주가 수치, "근거 부족" 없음 | ✅ | 실런 `0db1cc59` docx: 재무 표(2025 매출 333,605,938,000,000 등), 현재가 190,900, RSI 45.65 등. 값 5개 근거 덤프와 일치 |
| SC-2 | 근거 ≤ 20,000, 워커 5개, 생략 표시 | ✅ | 근거 정확히 20,000자, 워커 5개, 공시 목록만 잘림+표시 |
| SC-3 | 상한 이하 입력은 압축 외 동일 | ✅ | T-1·T-2·A-2 |
| SC-4 | 생성기 노드 계약 테스트 | ✅ | C-1(4노드 budgeted / 추출기·이미지 legacy), A-4·A-5·A-6 |
| SC-5 | 워커별 글자 수 로그 | ✅ | `evidence_budget_applied`(본문 원문 없음), A-3 |
| SC-6 | 신규 회귀 0 | ✅ | 55 failed = 변경 전 기준선(단건 5파일 `git stash -u` 대조) |
| SC-7 | 생성기 입력 토큰 ≤ 수정 전, 호출 수 동일, 토큰+달러 기록 | ✅ | supervisor 목적(문서생성 포함) 17→17회, 191,461→181,932 토큰, $0.434→$0.380. **단 실행 전체 $0.505→$0.581**: final_answer·근거 판정 1→2회(아래 4.1 G-1) |

**Overall Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐는가 | 결과 |
|---|---|:-:|---|
| Plan | 적용 범위: 생성기 3종 공통(문서추출기 제외) | ✅ | 추출기·이미지 근거는 바이트 동일(A-6·C-1) |
| Plan | 분배: 워커별 균등 + 재분배 | ✅ | 재현에서 작은 워커 3개 전부, 큰 워커 2개 6,819자씩 |
| Plan | 보조: JSON 압축 + 생략 표시·로그, 상한 20,000 유지 | ✅ | 비용 증가 없이 32% 분량 절감 |
| Plan | 검증: 단위 + 삼성전자 실런 | ✅ | 실런 1회($0.58)로 SC-1·2·7 확인 |
| Plan(추가) | 잘리는 워커는 앞·뒤 보존 | ✅ | 오래된 순 주가 이력의 최신 봉(2026-12-04) 보존(덤프) |
| Design | C안: domain 정책 + 컴파일러 새 조립 메서드, 생성기 인터페이스 불변 | ✅ | 생성기·기존 테스트 무수정 |
| Design | 표 계산 노드 포함(4노드) | ✅ | A-5 |
| Design | 킬스위치 없음(미주입도 기본 정책) | ✅ | 기존 노드 테스트 헬퍼(미주입)로도 할당 확인 |
| Act-1 | 극단값은 머리말만, 빈 본문 보호, 로그 본문 단위 | ✅ | Design v0.2 반영 |

---

## 2. Related Documents

| 문서 | 경로 |
|---|---|
| 발견 보고 | `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` (P1-1) |
| Plan v0.2 | [document-generator-evidence-budget.plan.md](document-generator-evidence-budget.plan.md) |
| Design v0.2 | [document-generator-evidence-budget.design.md](document-generator-evidence-budget.design.md) |
| Analysis | [document-generator-evidence-budget.analysis.md](document-generator-evidence-budget.analysis.md) |

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|:-:|
| FR-01 | domain 근거 할당 정책 | ✅ |
| FR-02 | 본문 전체가 JSON 이면 압축 | ✅ |
| FR-03 | 균등 할당 + 재분배 | ✅ |
| FR-04 | 앞·뒤 보존 | ✅ |
| FR-05 | `…(중간 N자 생략)…` (N = 실제 생략 글자 수, 자릿수 고정점) | ✅ |
| FR-06 | 상한 이하면 압축 외 변화 없음 | ✅ |
| FR-07 | 4노드 같은 정책, 생성기 `_truncate` 안전망 유지 | ✅ |
| FR-08 | 워커별 글자 수 로그(본문 제외) | ✅ |
| FR-09 | 상한은 `document_generator_llm_input_max_chars` | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 비용 | 생성기 묶음 호출 수 동일·토큰 −5% |
| 결정성 | LLM·난수 없음, T-15 |
| 레이어 | 정책은 `json`·`collections.abc`·`dataclasses` 만 import |
| 코딩 규칙 | 함수 ≤ 40줄, 중첩 ≤ 2, print 없음, ruff 새 파일 0건 |

### 3.3 Deliverables (PR #242)

| 파일 | 내용 |
|---|---|
| `idt/src/domain/agent_builder/evidence_budget_policy.py` (신규) | 정책·데이터 클래스 |
| `idt/src/application/agent_builder/workflow_compiler.py` | `_split_budgeted_context`, `_log_evidence_budget`, `_conversation_block`, 4노드 교체, 생성자 인자 |
| `idt/src/api/main.py` | DI 1곳 |
| `idt/tests/domain/agent_builder/test_evidence_budget_policy.py` (신규) | 23건 |
| `idt/tests/application/agent_builder/test_workflow_compiler_evidence_budget.py` (신규) | 16건 |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| # | 항목 | 이유 |
|---|---|---|
| G-1 | 실행 전체 비용 +15% 원인 확인 | 최종 답변이 보고서 요약을 길게 써 근거 판정 재작성 1회 추가. 이번 변경 경로 밖(최종 답변은 대화 전체 입력)으로 보이나 1회 표본. 재실런으로 편차 확인 필요 |
| G-7 | 깊게 중첩된 JSON 의 RecursionError | `_compact` 는 ValueError 만 처리. 발생 가능성 낮음 |
| G-8 | `1e400`→Infinity, 중복 키 마지막 값 | json 표준 동작, 기록만 |
| — | 문서추출기(상한 없음)·이미지 생성(4,000자) 근거 | Plan 범위 밖 |
| — | 큰 MCP 결과 자체 축소(공시 100건 등) | 장기적으로 근거 품질 개선 여지 |

### 4.2 Cancelled/On Hold Items

없음.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 후(재추정) |
|---|:-:|:-:|
| Structural | 98 | 100 |
| Functional | 95 | 98 |
| Contract | 97 | 99 |
| Runtime | 93 | 93 |
| **Overall** | **95.25%** | **≈96.8%** |

### 5.2 Resolved Issues

| # | 내용 | 조치 |
|---|---|---|
| G-2 | 극단값에서 출력이 상한의 2배 가까이 → 안전망이 뒤 워커를 다시 잘라냄 | 표시를 못 넣는 몫이면 머리말만 |
| G-3 | 빈 본문에 `…(중간 0자 생략)…`·truncated=True | `len(body) <= max(keep, 0)` |
| G-4 | A-1 워커 3개 | 재현과 같은 5개, 최신 봉 보존 단언 |
| G-5 | 테스트 공백(JSON 배열·앞뒤 공백 JSON·T-6·DI) | 4건 추가 |
| G-6 | 로그 단위 불일치 | `compacted_chars`·`kept_body_chars`·항목 `compacted` 추가 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 원인 가설을 Plan 전에 인프로세스 재현(코드 무수정, `generate` 감싸 덤프)으로 확정해, "워커 출력이 실제로 얼마나 들어가는가"를 숫자로 보고 설계했다(워커별 길이·누적표).
- 정책 프로토타입을 scratchpad 에서 재현 덤프에 먼저 돌려 Design 에 기대값(6,886/20,000)을 적었고, 구현 후 같은 덤프로 그대로 확인했다.
- 기존 노드 테스트 헬퍼를 재사용해 4노드 연결을 행동으로 검증했고, 소스 계약 테스트로 범위 밖 소비자(추출기·이미지)를 고정했다.

### 6.2 What Needs Improvement (Problem)

- `ai_llm_call` 에서 문서생성기 호출이 `supervisor` 목적으로 묶여, 생성기 단독 토큰을 분리 측정하지 못했다(SC-7 을 묶음 기준으로 판정).
- 실런 1회로는 LLM 경로 선택(이번엔 주가 이력 대신 기술지표)과 최종 답변 길이 편차를 구분하기 어렵다.

### 6.3 What to Try Next (Try)

- 생성기 노드 LLM 호출에 별도 purpose(예: `document_generator`)를 붙이면 비용 비교가 쉬워진다 — 후속 후보.
- 비용 SC 는 같은 요청 2회 이상의 평균으로 잡는다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 화면 검증(E2E)에서 나온 결함을 바로 PDCA 로 옮길 때, 발견 보고서의 재현 수치를 Plan §1.2 에 그대로 넣으면 Design 기대값까지 한 줄로 이어진다(이번 사이클에서 효과 확인).

### 7.2 Tools/Environment

- worktree 는 `idt/samples` 가 없어 blueprint 골든 6건이 허위 실패 → 복사 후 확인(기존 메모 재확인).
- 백엔드 상시 실패가 57→55건으로 줄었다(master `cae77ccd`, anthropic 2건 통과).

## 8. Next Steps

### 8.1 Immediate

- [x] 커밋·PR #242 (`feat/document-generator-evidence-budget`, 커밋 2개)
- [ ] 머지 후 메인 pull, worktree·브랜치 정리
- [ ] 배포: 백엔드만(마이그레이션·설정 키 추가 없음)

### 8.2 Next PDCA Cycle

| 후보 | 근거 |
|---|---|
| 자연어 생성기 P1-2~P1-4(서브에이전트 미생성·문서 유형 미등록·도구 누락) | `nl-agent-builder-e2e-2026-12-05.md` |
| G-1 비용 편차 확인 + 생성기 LLM purpose 분리 | 본 보고서 4.1·6.3 |
| `ai_run.latency_ms` +9시간(UTC/KST 혼용) | 발견 보고서 §3 기존 결함 |

## 9. Changelog

### v1.0.0 (2026-12-05)

**Added:**
- `EvidenceBudgetPolicy`(JSON 압축·균등 할당·앞뒤 보존 절단·생략 표시)
- `WorkflowCompiler._split_budgeted_context` + `evidence_budget_applied` 로그

**Changed:**
- 문서생성기·엑셀 생성·표 계산·발표자료 노드가 워커별 할당 근거를 받는다

**Fixed:**
- 앞 워커가 근거 상한을 다 써서 뒤 워커(재무·시세 등) 결과가 보고서에서 사라지던 문제

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-05 | 완료 보고서 — Check 95.25%, Act-1, SC 7/7 | 배상규 |
