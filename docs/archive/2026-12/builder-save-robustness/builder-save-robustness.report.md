# builder-save-robustness Completion Report

> **Status**: Complete
>
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Completion Date**: 2026-12-11
> **PDCA Cycle**: builder-save-robustness (출처 `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` 순서 4)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | Agent Builder 저장 흐름 결함 4건(E-1 지침 상한, E-2 수정 500, E-3 목록 실패 중 초안 적용, D-3 저장 후 테스트 진입) |
| Start Date | 2026-12-11 |
| End Date | 2026-12-11 |
| Duration | 1일 (Plan → Design → Do 2세션 → Check → Report) |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 98.5%   Success Criteria: 7/7   │
├─────────────────────────────────────────────┤
│  ✅ FR 완료:     7 / 7                        │
│  ⏳ 이월:        5건 (범위 밖 보고)            │
│  ❌ 취소:        0                             │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드가 만든 4,785자 지침이 저장에서 422 로 막히고, 수정 직후 다음 수정이 500(중복 키)으로 깨지고, 모델 목록 조회가 실패하면 모델이 빈 초안이 열리고, 저장 후에는 목록으로만 돌아가 바로 테스트할 수 없었다 |
| **Solution** | 에이전트 생성·수정·삭제 세션을 응답 전에 커밋하도록 바꾸고(원인), 워커 저장 직전 같은 worker_id 를 하나로 줄이고(방어), 지침 상한을 도메인 상수 8,000 하나로 묶고, 목록 조회 실패 중에는 초안을 보류하고, 저장 대화상자를 [목록으로]·[테스트하기]로 나눴다 |
| **Function/UX Effect** | 실서버 측정: 연속 수정 전부 200, 수정 직후 조회 최신 값 12/12(이전 6회 중 4회 옛 이름), 생성 직후 조회 200(이전 404). 4,785자 생성 201·수정 200. 화면에서 8,001자는 요청 없이 막히고, 저장 후 [테스트하기] 한 번에 테스트 탭으로 들어간다 |
| **Core Value** | P2 에이전트 소유자가 위저드·Fix 로 만든 에이전트를 저장에서 막히지 않고 저장 직후 시험할 수 있다 |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---|:-:|---|
| SC-1 | 4,785자 저장 200, 8,001자 422 | ✅ | `test_policies.py`, 실측(임시 8019) 생성 201·수정 200 / 422 |
| SC-2 | Fix 탭 4,000자 초과 허용·출력 미절단 | ✅ | `TestComposeCurrentConfigPromptCap`, `TestComposePromptClamp` |
| SC-3 | 두 표기 PATCH 뒤 수정 200·중복 0 | ✅ | `test_agent_builder_di_wiring.py`, 저장소 중복 제거 3건, 실측 연속 PATCH 200·GET 12/12·IntegrityError 0 |
| SC-4 | 목록 실패 시 초안 보류·재조회 후 적용 | ✅ | F-6/F-7·F-6b, 화면 확인 |
| SC-5 | '테스트하기'·'목록으로' | ✅ | F-4·F-5·F-5c·C9·C9b, 화면 확인 |
| SC-6 | 8,000자 초과 사전 차단 | ✅ | F-3·F-3b, 화면 요청 0건 |
| SC-7 | 회귀 신규 실패 0 | ✅ | 백엔드 54 실패 = 상시 목록, 프론트 2 실패 = master 동일, eslint 신규 0, tsc 215 = master |

**Success Rate**: 7/7 (100%)

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|---|---|:-:|---|
| [Plan] | E-2 는 재현으로 원인을 찾고, 원인 수정 + 저장 단계 방어를 함께 | ✅ | 실서버 재현으로 원인 확정(응답 뒤 커밋 경합). TestClient 로는 재현되지 않는다는 점이 함께 드러남 |
| [Design] | Option C — 에이전트 생성·수정·삭제만 `scope="function"` | ✅ | 수정 범위 3개 팩토리 + 계약 테스트. 다른 변경 API 는 이월 X-1 |
| [Design] | 지침 상한 도메인 상수 1개 | ✅ | 스키마 3종·Fix 스키마·Fix 절단·계약 테스트가 같은 상수 참조 |
| [Design] | 공용 컴포넌트는 선택 prop 으로만 확장 | ✅ | ConfirmDialog·AgentTestPanel 기존 호출부 무변경 |
| [Do] | 보류 판정을 `errorUpdateCount > 0 && !data` 로 변경 | 편차(개선) | 재조회 중 isError 가 풀려 모델 없는 초안이 적용되던 결함을 테스트가 잡아 수정 |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [builder-save-robustness.plan.md](builder-save-robustness.plan.md) | ✅ |
| Design | [builder-save-robustness.design.md](builder-save-robustness.design.md) | ✅ |
| Check | [builder-save-robustness.analysis.md](builder-save-robustness.analysis.md) | ✅ 98.5% |
| Report | 이 문서 | ✅ |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|----|-------------|:-:|---|
| FR-01 | 지침 상한 한 상수(8,000) 공유 | ✅ | `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH` |
| FR-02 | 화면 사전 차단 + 안내 | ✅ | `MAX_SYSTEM_PROMPT_CHARS`, `N / 8,000자` |
| FR-03 | 연속 수정 중복 키 500 해소(원인) | ✅ | DI `scope="function"` |
| FR-04 | worker_id 중복 제거 + warning | ✅ | `_unique_workers`(save·_sync_workers) |
| FR-05 | 목록 실패 시 초안 보류·다시 시도 | ✅ | 보류 안내 + 실패한 목록만 재조회 |
| FR-06 | 성공 대화상자 [테스트하기]·[목록으로], 닫기는 머무름 | ✅ | 생성 화면에서 닫으면 저장한 에이전트 수정 화면 |
| FR-07 | 실패 대화상자는 닫으면 화면 유지 | ✅ | 기존 동작 유지 |

### 3.2 Non-Functional Requirements

| Item | Target | Achieved |
|---|---|---|
| 마이그레이션 | 0 | 0 |
| API 형식 변경 | 없음 | 없음(커밋 시점과 상한 값만) |
| 회귀 | 신규 실패 0 | 0 |

### 3.3 Deliverables

| Deliverable | Location |
|---|---|
| 백엔드 | `idt/src/api/main.py`, `domain/agent_builder/policies.py`, `application/agent_builder/schemas.py`, `application/agent_composer/schemas.py`, `infrastructure/agent_builder/agent_definition_repository.py` (+주석 2파일) |
| 프론트 | `types/agentBuilder.ts`·`agentPipeline.ts`, `ConfirmDialog.tsx`, `AgentTestPanel.tsx`, `StudioLayout.tsx`, `LeftConfigPanel.tsx`, `pages/AgentBuilderPage/index.tsx` |
| 테스트 | 신규 3파일(`test_agent_builder_di_wiring.py`, `ConfirmDialog.test.tsx`, `AgentTestPanel.test.tsx`) + 수정 9파일 |
| 문서 | plan·design·analysis·report |

변경 규모: 22파일 수정 + 3파일 신규, 마이그레이션 0.

---

## 4. Incomplete Items

### 4.1 Carried Over (범위 밖 보고)

| # | Item | Reason |
|---|---|---|
| X-1 | 다른 기능의 변경 API(구독·포크·스케줄·KB 등)도 기본 scope → 같은 "200 직후 옛 상태" 위험 | 전수 점검은 별도 사이클 후보 |
| X-2 | 로컬 DB `agent_tool` 에 V010 이 지웠어야 할 `uq_agent_tool` 잔존 | 사용자 판단 필요, 손대지 않음 |
| X-3 | `?edit` 진입 중 목록 조회 실패 시 폼 프라임 품질 | 이번 범위 밖 |
| X-4 | AgentBuilderPage 기존 테스트의 `LLM_MODELS` MSW 핸들러가 실제 응답 형태(`{ models }`)와 달라 모델 목록이 늘 비어 있음 | 새 테스트만 실제 형태로 맞춤, 기존 테스트 정리는 별도 |
| X-5 | Minor 갭 G-1(낡은 4000 문구 2곳: `prompt_composer_router.py` docstring, `criteria_block.py` 주석)·G-3(Design 문구 2곳) | Checkpoint 5 에서 "그대로 진행" 선택 |

### 4.2 남긴 데이터

- 로컬 DB 검증 에이전트 `[검증] 저장 흐름 확인` 1개(화면 확인용). 삭제 여부는 사용자 판단.

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Metric | Result |
|---|---|
| Match Rate | 98.5% (Structural 100 / Functional 97 / Contract 97 / Runtime 100) |
| 백엔드 대상 테스트 | 21 + 62 passed |
| 백엔드 전체 | 16,436 passed, 54 failed(상시 목록) |
| 프론트 대상 | 104 passed |
| 프론트 회귀 | 1,682 / 1,684(실패 2 = master 동일) |
| lint / tsc / ruff 신규 | 0 / 0 / 0 |

### 5.2 Resolved Issues

| Issue | Resolution | Result |
|---|---|---|
| E-1 4,785자 위저드 지침 422 | 상한 8,000 통일(정책·스키마·Fix·하위 에이전트) | ✅ |
| E-2 수정 직후 수정 500·옛 상태 조회 | 응답 전 커밋 + worker_id 중복 제거 | ✅ |
| E-3 목록 실패 중 빈 모델 초안 | 보류 + 다시 시도 | ✅ |
| D-3 저장 후 테스트 진입 없음 | [테스트하기] 분기 + 제어 탭 | ✅ |

---

## 6. Lessons Learned

### 6.1 Keep

- 재현이 안 되면 실행 방식을 바꿔 본다. TestClient 는 커밋이 끝난 뒤 응답을 돌려줘 경합이 사라진다. 임시 uvicorn + httpx 로 바꾸자 404·500·옛 이름이 모두 재현됐다.
- 이미 검증된 처방(document-theme 의 `scope="function"` + DI 계약 테스트)을 그대로 가져왔다.

### 6.2 Problem

- 설계는 "조회 실패면 보류"로 썼지만, TanStack Query v5 는 데이터 없는 오류 상태에서 재조회하면 status 가 pending 으로 바뀌어 isError 가 잠깐 풀린다. 설계 단계에서 라이브러리 상태 전이를 확인하지 않았다.
- 기존 테스트 픽스처의 응답 형태가 실제 API 와 달라, 모델 관련 동작이 기존 테스트에서는 검증되지 않고 있었다.
- 독립 검증용 gap-detector 서브에이전트가 결과 파일을 남기지 않고 끝나 직접 대조했다.

### 6.3 Try

- 상태 판정 조건을 설계할 때 "재시도 중" 상태를 테스트 시나리오에 넣는다.
- MSW 핸들러는 서비스 타입(`LlmModelListResponse`)과 같은 형태로 만든다.

---

## 7. Process Improvement Suggestions

| Area | Suggestion |
|---|---|
| 백엔드 실측 | 저장·조회가 섞인 결함은 인프로세스가 아니라 실서버 경로로 먼저 재현 |
| 화면 확인 | 사용자 서버가 master 코드면 worktree 프론트를 `[::1]:5175`(프록시 8000, cacheDir 분리)로 띄워 확인 |

---

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR(요청 시)
- [ ] 머지 후 `/pdca archive builder-save-robustness`
- [ ] 로컬 검증 에이전트 정리 여부 결정

### 8.2 Next PDCA Cycle 후보

| Item | Priority |
|---|---|
| X-1 변경 API 세션 scope 전수 점검 | Medium |
| X-4 AgentBuilderPage 테스트 픽스처 응답 형태 정리 | Low |

---

## 9. Changelog

### v1.0.0 (2026-12-11)

**Fixed:**
- 에이전트 생성·수정·삭제가 응답 전에 커밋되어 연속 저장·직후 조회가 옛 상태를 보지 않는다.
- 워커 저장 직전 같은 worker_id 는 하나만 남긴다(warning 로그).
- 지침 상한을 8,000자로 통일(새 하위 에이전트·Fix 탭 포함).

**Added:**
- 스튜디오 지침 글자 수 `N / 8,000자`, 초과 시 저장 전 차단.
- 저장 성공 대화상자 [목록으로]·[테스트하기], 닫으면 화면에 머묾.
- 모델·도구 목록 조회 실패 시 초안 보류 안내와 [다시 시도].

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-11 | 완료 보고서 | 배상규 |
