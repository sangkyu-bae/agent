# builder-doc-type-guard Completion Report

> **Feature**: builder-doc-type-guard
> **Date**: 2026-12-06
> **Plan**: [builder-doc-type-guard.plan.md](../01-plan/features/builder-doc-type-guard.plan.md) (v0.3)
> **Design**: [builder-doc-type-guard.design.md](../02-design/features/builder-doc-type-guard.design.md) (v0.2, C안)
> **Analysis**: [builder-doc-type-guard.analysis.md](../03-analysis/builder-doc-type-guard.analysis.md) (Check 95.8% → Act-1 99.0% → 실측 재검증 95.0%)
> **Branch**: `feature/builder-doc-type-guard` (worktree `../wt/builder-doc-type-guard`, base 161edd81)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 출발점 | 자연어 에이전트 생성 E2E ③(2026-12-05) — 보고서 에이전트를 만들면 문서 유형이 등록되지 않아 첫 실행이 반드시 실패하고, Fix 탭 재요청은 문서생성기 도구를 지웠다 |
| 범위 | 백엔드: 문서 유형 초안 API·저장 검증(생성·수정·파이프라인)·composer 도구 id 정규화·논스톱 초안 자동 채움 / 프론트: 위저드 문서 유형 카드·스튜디오 저장 차단 |
| 기간 | 2026-12-05 Plan → 2026-12-06 Act-1 |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| 일치율 | Check 95.8% → Act-1 99.0%(정적) → 실측 재검증 95.0%(런타임 포함, SC-6 미실행) |
| Success Criteria | 6/7 충족(SC-1·2 실측 통과), SC-6 부분(Fix 탭 composer 가 OpenAI 고정) |
| 결함 | Important 1 · Minor 3 중 수정 3, 변경 불필요 1 |
| 회귀 | 백엔드 전체 16,026 passed · 65 failed(기준 63 + 시간 의존 2, 단독 통과), 프론트 관련 793 passed |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| Problem | 문서생성기를 고른 에이전트는 문서 유형 없이 저장되어, 사용자가 실행해 본 뒤에야 "등록된 문서 유형이 없습니다" 오류를 만났다 |
| Solution | 위저드에서 요청 문장으로 섹션 초안(LLM 1회)을 만들어 편집·확정하게 하고, 문서 유형 없는 신규 저장은 화면과 서버(422 `GENERATION_TYPE_REQUIRED`) 모두에서 막는다. 논스톱 생성은 같은 초안으로 자동 채운다 |
| Function UX Effect | 위저드 문서 단계에 섹션 카드가 바로 채워진다. 초안이 실패하면 빈 카드와 안내가 나오고 진행은 막히지 않는다. 기존 문서생성기 에이전트의 이름 수정 등 다른 수정은 그대로 통과한다 |
| Core Value | "저장은 되는데 실행하면 반드시 실패하는" 상태를 저장 시점에 없앴다. 판정 규칙은 도메인 정책 하나(`GenerationTypeRequirementPolicy`)를 모든 경로가 공유한다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 E2E ③ 요청으로 섹션 ≥3·DOCX | ✅ | 실측(Claude): API 8.8초 섹션 6·DOCX, 위저드 카드에 섹션 6 채워짐 → 확정 요약 "섹션 6 · DOCX" |
| SC-2 확정 저장 후 첫 실행 docx | ✅ | 실측: 스튜디오 저장 시 문서 유형·`type_id` 연결, 첫 실행 222초에 `투자 검토 보고서.docx`(제목 1~6장), "등록된 문서 유형이 없습니다" 없음 |
| SC-3 초안 실패 시 빈 카드·진행 | ✅ | 화면 확인(degraded 안내), T-4·F-3, StrictMode 회귀 테스트 |
| SC-4 섹션 0개 저장 차단·API 422 | ✅ | 화면 차단 테스트 + API 생성 422 실측 |
| SC-5 기존 미등록 에이전트 이름 수정 통과 | ✅ | T-8·F-7 + 로컬 실측 |
| SC-6 Fix 탭 후 문서생성기 유지 | ⚠️ 부분 | 도구 id 정규화 T-11·12 통과 + Design 단계 실LLM 재현(3/3). Fix 탭 화면 실측은 composer 가 `ChatOpenAI` 고정이라 Claude 로 못 함 |
| SC-7 문서생성기 없는 흐름 회귀 0 | ✅ | 위저드·스튜디오 기존 테스트 전부 통과 |

**충족률: 6/7** (SC-6 은 OpenAI 크레딧 충전 또는 composer 의 공급자 경유 전환 후 확인)

## 1.5 Decision Record Summary

| 결정 | 단계 | 따랐는가 | 결과 |
|---|---|---|---|
| 초안 + 저장 차단 + Fix 탭 유지를 한 사이클로 | Plan | ✅ | E2E ③의 세 실패 원인을 함께 닫음 |
| 문서생성기만 대상(추출기·발표 이월) | Plan | ✅ | 범위 유지 |
| Fix 탭 원인 H1(내부 표기 `internal:` 접두사 불일치) 재현 후 확정 | Design | ✅ | 정규화 후 판정으로 문서생성기 유지, 진짜 환각 id 는 계속 제외 |
| C안: 도메인 정책 + 초안 UseCase + 작은 전용 라우터, 카드는 화면 판단 | Design | ✅ | 파이프라인 응답 계약 무변경 |
| 거부 코드 422(기존 저장 검증 매핑) | Design | ✅ | Plan 의 400 을 정정 |
| 수정은 문서생성기를 새로 붙일 때만 막음 | Plan FR-08 | ✅ | 기존 에이전트의 다른 수정 통과 |
| 초안 LLM 은 보조 LLM 공급자 경유 | Do | ✅ | 관리자 설정 모델·PII 마스킹을 따름(Design 의 ChatOpenAI 직접 생성에서 변경) |
| 논스톱 생성은 초안 자동 채움, 실패면 422 | Act-1 (사용자 결정) | ✅ | LLM 비용을 다 쓴 뒤 저장 거부로 끝나던 경로 해소 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| E2E 보고서 | `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` (P1-3) |
| Plan | `docs/01-plan/features/builder-doc-type-guard.plan.md` |
| Design | `docs/02-design/features/builder-doc-type-guard.design.md` |
| Analysis | `docs/03-analysis/builder-doc-type-guard.analysis.md` |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|---|---|---|
| FR-01 | 확정 도구에 문서생성기가 있을 때만 문서 유형 카드 | ✅ |
| FR-02 | 요청 문장으로 LLM 1회 초안(섹션 최대 10) | ✅ |
| FR-03 | 출력 형식 키워드 추론(언급 없으면 docx) | ✅ |
| FR-04 | 초안 실패·시간 초과·0섹션이면 빈 카드+안내, 진행 허용 | ✅ |
| FR-05 | 카드 편집·확정, 확정한 초안만 스튜디오로 | ✅ |
| FR-06 | 스튜디오 저장 차단(수정 예외) | ✅ |
| FR-07 | 서버 생성 422 | ✅ |
| FR-08 | 서버 수정은 신규 부착만 422 | ✅ |
| FR-09 | Fix 탭 후 문서생성기 유지 | ✅ (실제 LLM 확인 남음) |
| FR-10 | Fix 탭 적용 후 문서 유형 초안 유지 | ✅ |
| FR-11 | 논스톱 CREATE 초안 자동 채움(Act-1) | ✅ |

### 3.2 Non-Functional Requirements

- 초안 호출은 내부 LLM 태그(`INTERNAL_LLM_TAG`)로 표시되어 사용자 스트림에 섞이지 않는다
- 초안 시간 제한 20초, 실패해도 API 는 항상 200(`degraded=true`)
- 저장 판정은 트랜잭션 전에 끝나 거부 시 아무것도 저장되지 않는다

### 3.3 Deliverables

- 백엔드: `domain/document_generator`(예외·`GenerationTypeRequirementPolicy`·`OutlineDraftPolicy`), `application/document_generator/outline_draft_use_case.py`, `POST /api/v1/document-generator/outline-draft`, create·update·파이프라인 검증, composer 도구 id 정규화, 파이프라인 `_draft_generation_type`
- 프론트: `GenerationTypeRequestCard`, 위저드 문서 단계 연결·스튜디오 핸드오프, 스튜디오 저장 차단(`validateGeneratorDraftForSave`), `OUTLINE_REQUEST_LIMITS`
- 테스트: 백엔드 도메인·UseCase·라우터·파이프라인, 프론트 카드·위저드·스튜디오·유틸

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 | 조건 |
|---|---|---|
| SC-6 Fix 탭 화면 실측 | composer·planner 가 `ChatOpenAI` 고정 + OpenAI 크레딧 소진 | 크레딧 충전, 또는 composer 를 보조 LLM 공급자 경유로 옮기는 후속 사이클 |
| 논스톱 생성 실 LLM 초안으로 저장 확인 | Act-1 추가 경로, 화면은 PROMPT 정지 후 스튜디오 저장이라 미실행 | 논스톱 호출 시 |
| 위저드 프롬프트 4,785자 > 상한 4,000자로 스튜디오 저장 422 | 기존 결함(이번 범위 밖), 실측 중 발견 | 별도 사이클 |
| 같은 도구의 두 표기(`document_generator` + `internal:document_generator`)를 함께 PATCH 하면 이후 agent_tool 중복키 500 | 기존 결함 후보(중복 표기 정규화 없음) | 별도 사이클 |

### 4.2 Cancelled/On Hold Items

- 추출기·발표 생성기의 같은 저장 검증 — Plan 범위 밖(이월)

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 97% | 99% |
| Functional | 95% | 99% |
| Contract | 96% | 99% |
| **정적 종합** | **95.8%** | **99.0%** |

실측 재검증(Analysis §7.3): Runtime 87.5%(계획 8건 중 7건 통과, SC-6 미실행) → 종합 95.0% = 0.15×99 + 0.25×99 + 0.25×99 + 0.35×87.5

### 5.2 Resolved Issues

| # | 심각도 | 내용 | 처리 |
|---|---|---|---|
| G-1 | Important | 논스톱 생성이 문서생성기를 고르면 앞 단계 LLM 비용을 쓴 뒤 422 로 끝남 | 초안 자동 채움, 실패 시에만 422 |
| G-2 | Minor | 카드가 서버 길이 제한을 넘는 요청을 보내 빈 카드가 됨 | 1000·300·200자로 잘라 보냄 |
| G-3 | Minor | 수정 화면에서 상세 로딩 전 저장 시 오차단 가능성 | 로딩 가드로 이미 막혀 변경 없음 |
| G-4 | Minor | 문서생성기를 뺐다 넣으면 이전 초안·확정이 남음 | 뺄 때 초안·확정을 버림 |
| Do 중 | — | 카드 자동 요청이 StrictMode 이중 마운트에서 로딩이 끝나지 않음 | `mutateAsync` Promise 로 받도록 수정 + 회귀 테스트 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- Fix 탭 원인을 Design 단계에서 실제 LLM 으로 재현(3/3)한 뒤 고쳐, 추측으로 범위를 넓히지 않았다
- 판정 규칙을 도메인 한 곳에 두어 생성·수정·파이프라인이 같은 함수를 부른다
- Act-1 의 G-4 는 수정 전에 테스트가 결함 때문에 실패하는지 먼저 확인했다

### 6.2 What Needs Improvement (Problem)

- 실제 LLM 확인이 크레딧 소진으로 막혀, 보조 모델을 Claude 로 바꿔 SC-1·2 를 확인했다. 초안을 공급자 경유로 만든 덕에 설정만으로 전환됐지만, Fix 탭 composer 는 OpenAI 고정이라 SC-6 은 남았다
- 다른 세션이 남긴 미커밋 변경 위에서 Do 를 이어가 상태 확인에 시간이 들었다

### 6.3 What to Try Next (Try)

- 외부 LLM 이 필요한 SC 는 Plan 에서 "크레딧·키 확인"을 사전 조건으로 적는다
- 같은 도구의 여러 표기를 저장 전에 한 표기로 정규화하는 것을 별도 사이클로 검토

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 파이프라인처럼 정지 지점이 있는 흐름은 Design 에서 "정지하지 않는 경로(논스톱)"의 사용자 경험을 따로 적는다 — G-1 은 Check 에서야 드러났다

### 7.2 Tools/Environment

- 프론트 컴포넌트 테스트 일부(`DocumentThemeSelect`)는 묶음 실행 부하에서 간헐 실패한다 — 단독 재실행으로 구분

## 8. Next Steps

### 8.1 Immediate

- 커밋·PR(요청 시). 배포 순서: 백엔드 → 프론트, 마이그레이션 없음
- 머지 후 메인 체크아웃의 untracked Plan·Design 사본을 지우고 pull

### 8.2 Next PDCA Cycle

- wizard-role-subagents (같은 위저드를 고치는 다음 사이클)
- SC-6 Fix 탭 화면 실측
- composer·planner 등 `ChatOpenAI` 고정 → 보조 LLM 공급자 경유 전환(후보)

## 9. Changelog

### v1.0.0 (2026-12-06)

- 추가: 문서 유형 초안 API, 위저드 문서 유형 카드, 논스톱 생성 초안 자동 채움
- 변경: 문서생성기 포함 신규 저장은 문서 유형 필수(422 `GENERATION_TYPE_REQUIRED`), 기존 에이전트의 다른 수정은 허용
- 수정: Fix 탭 재요청이 문서생성기 도구를 지우던 결함

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-06 | 완료 보고서 | 배상규 |
