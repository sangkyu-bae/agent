# wizard-existing-subagent-recommend Analysis Report

> 분석일: 2026-12-11 · 대상: worktree `wt/wizard-existing-subagent-recommend` (브랜치 `feat/wizard-existing-subagent-recommend`, 미커밋)
> 기준 문서: Plan v0.1 · Design v0.1 (C안)

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드가 기존 에이전트를 모르고 하위 에이전트를 항상 새로 만든다 |
| **WHO** | 자연어로 에이전트를 만드는 사용자(P2 운영자·일반 사용자), 공개 에이전트를 만든 운영자 |
| **RISK** | 이름·설명만으로 판단해 엉뚱한 에이전트를 추천(오탐), 참조한 원본이 나중에 바뀌거나 삭제됨 |
| **SUCCESS** | 맞는 에이전트가 있는 요청에서 추천 적중, 맞는 것이 없는 요청에서 추천 0건, 논스톱 결과 불변 |
| **SCOPE** | 백엔드 TOOLS 단계 추천 + ROLES 연동 + 생성 요청 전달 / 프론트 도구 카드 묶음 — 한 PR |

## Strategic Alignment Check

- 핵심 문제(위저드가 기존 에이전트를 모름)는 해결 경로가 끝까지 이어져 있다: TOOLS 단계 추천 → 도구 카드 체크 → 에코 → 서버 재검증 → ROLES "이미 맡은 일" → 부모 위임 부록 → 스튜디오 `form.subAgents` → `sub_agent_configs` 저장.
- 사용자 결정(이름·설명만 판단, 0건 허용, 권한 범위 전체, 참조, 위저드 전용, 도구 카드 묶음, 기본 체크 해제, 합계 3, 부모 도구 추천 불변)이 모두 코드에 반영됐다.
- 전략적 불일치 없음.

### Success Criteria Status

| SC | 내용 | 상태 | 근거 |
|----|------|------|------|
| SC-1 | 맞는 요청 5건 중 4건 이상 추천 | ⏳ Pending | 실 LLM 실측 필요(OpenAI 크레딧 확보 후, module-5) |
| SC-2 | 맞는 것 없는 요청 5건에서 추천 0건 | ⏳ Pending | 같은 이유. 0건 경로 자체는 `test_l2_empty_match_is_empty_list_and_tools_ok` |
| SC-3 | 체크한 기존 에이전트와 같은 일의 새 담당 미생성 | ✅ Met (단위) | 계획기 `covered` 전달 `test_existing_passed_to_planner_as_covered`, 프롬프트 규칙 `test_role_planner_covered.py`, 예산 `test_l7_two_existing_leave_no_room_for_new_roles` — LLM 준수율은 SC-1 실측 때 함께 확인 |
| SC-4 | 저장된 부모가 기존 에이전트를 sub_agent 워커로 참조·실행 | ⚠️ Partial | 저장 경로 연결은 확인(`wizardResultToForm`→`AgentBuilderPage/index.tsx:438` `sub_agent_configs`), 실행 결과 반영은 실측 필요 |
| SC-5 | 권한 없는 에이전트는 후보·추천·저장 어디에도 없음 | ✅ Met | 후보는 `ListAvailableSubAgentsUseCase` 범위, 에코 재검증 `test_l6_inaccessible_echo_dropped_and_server_values_used`, 저장은 기존 `SubAgentWorkerBuilder` 가시성 검증 |
| SC-6 | 논스톱 결과·단계 구성 불변 | ✅ Met | `test_l4_nonstop_never_matches`, 파이프라인 회귀 350 통과 |

**정적 기준 4/6 충족(Partial 1, Pending 2 — 모두 실 LLM 실측 대기).**

### Decision Record Verification

| 결정 | 반영 |
|------|------|
| C안: TOOLS 안 매처, 셀렉터와 병렬 | ✅ `use_case.py` `_run_tools` 의 `asyncio.gather(_select_tools, _match_sub_agents)` |
| 위저드 전용(stop=tools, 미확정 첫 호출만) | ✅ `SubAgentMatchPolicy.should_match` |
| 요청 단위 별칭(a1…) → 서버가 id 복원 | ✅ `alias_book`·`resolve`, 후보 밖 번호 버림 |
| 기본 체크 해제 | ✅ `ExistingAgentSuggestions` + L2-1 테스트 |
| 기존+새 합계 3 | ✅ `role_budget`, `validate(max_roles=)`, budget<2 면 계획 생략 |
| 매처 실패 → 추천 없음 | ✅ `_match_sub_agents` try/except → `()` |
| FR-10 태그 해당 없음(정정) | ✅ 역할 계획기와 같게 태그 없이 호출 — 파이프라인 LLM 은 채팅 스트림 경로가 아님(Design §11 주석) |

## 1. Analysis Overview

- 범위: 백엔드 도메인·인프라·애플리케이션·스키마·라우터·조립(main.py), 프론트 타입·위저드 화면·스토어·폼 변환.
- 방법: Design §3~§8 대조 + 테스트 실행 결과. 서버 기동 없음 → 정적 공식 사용.

## 2. Gap Analysis (Design vs Implementation)

### 2.1 API (POST /agent-pipeline, /agent-pipeline/stream)

| 항목 | Design | 구현 | 상태 |
|------|--------|------|------|
| 요청 `existing_sub_agents[]` (≤3, agent_id 1..36, task ≤200) | §4 | `ExistingSubAgentIn`, 422 테스트 2건 | ✅ |
| 응답 `sub_agent_suggestions[]` | §4 | `SubAgentSuggestionOut` | ✅ |
| 응답 `existing_sub_agents[]` (서버 확정본) | §4 | 같은 형식 | ✅ |
| 필드 없는 기존 요청 회귀 | §8.2-9 | `test_defaults_keep_existing_contract` | ✅ |

### 2.2 Data Model

`SubAgentCandidateRef`·`SubAgentSuggestion`·`SubAgentPick`·`SubAgentMatchResult`·`ExistingSubAgentEcho`·`SubAgentMatchPolicy` 모두 Design §3 대로. DB 변경 없음(마이그레이션 0).

### 2.3 Component Structure

| Design §5.3 / §11 | 파일 | 상태 |
|-------------------|------|------|
| `ExistingAgentSuggestions` | `pages/AgentCreateEntryPage/components/ExistingAgentSuggestions.tsx` | ✅ |
| `ToolsStep` 묶음 배치 | `components/ToolsStep.tsx` | ✅ |
| `RolesStep` 기존 에이전트 줄 | `components/RolesStep.tsx` (`existingNames`) | ✅ |
| 페이지 상태·에코·handoff | `index.tsx` (`subAgentSuggestions`/`selectedExistingIds`/`existingSubAgents`) | ✅ |
| `WizardResult.existingSubAgents` | `store/agentDraftStore.ts` | ✅ |
| `wizardResultToForm` → `form.subAgents` | `utils/wizardResultToForm.ts` | ✅ |
| 매처·후보 리더·포트 | `sub_agent_matcher.py`, `sub_agent_candidates.py`, `interfaces.py` | ✅ |

### 2.4 Functional Depth

플레이스홀더 없음. 실패 경로(매처 예외·후보 0건·접근 불가 에코·예산 초과)가 모두 테스트로 덮여 있다.

### 2.5 Page UI Checklist (Design §5.4)

| 항목 | 상태 | 근거 |
|------|------|------|
| 추천 있을 때만 제목 | ✅ | 컴포넌트 테스트 1·2, L2-2 |
| 체크박스(기본 해제)·이름·설명·맡길 일·출처 배지 | ✅ | 컴포넌트 테스트 2 |
| 참조 안내 1줄 | ✅ | 컴포넌트 테스트 2 |
| 체크한 항목만 `existing_sub_agents` | ✅ | L2-3, 미체크 시 필드 생략 테스트 |
| 역할 카드 기존 에이전트 줄 | ✅ | L2-5 |
| 스튜디오 하위 목록에 기존 에이전트 | ✅ | L2-4 + `wizardResultToForm` 테스트 2건 |

### 2.6 API Contract (3-way)

| 필드 | 백엔드 스키마 | 프론트 타입 | 프론트 사용 | 상태 |
|------|--------------|------------|------------|------|
| `existing_sub_agents` (요청) | `list[ExistingSubAgentIn]` ≤3 | `PipelineExistingSubAgent[]?` | `requestPrompt` 에코 | ✅ |
| `sub_agent_suggestions` | `list[SubAgentSuggestionOut]` 기본 [] | `PipelineSubAgentSuggestion[]?` | tools_proposed 반영 | ✅ |
| `existing_sub_agents` (응답) | 같은 형식 기본 [] | 같은 타입 `?` | roles_proposed/prompt_ready 반영 | ✅ |
| `source_type` | owned/department/public | `SUB_AGENT_SOURCE_LABEL` 3종 | 배지(미지 값은 배지 없음) | ✅ |

### 2.7 Runtime Verification

- 서버 미기동 → L1 curl·Playwright 생략. 대신 L1 9개 시나리오는 pytest(use case 13 + 라우터 5)로, L2 5개는 Vitest(페이지 6 + 컴포넌트 5)로 실행.
- 백엔드: 파이프라인 api/application/domain/infra 350 통과·1 skip, module-1/2 시점 전체 2407 통과.
- 프론트: 전체 2599 통과·10 실패. 실패 5파일(ChatPage TC-FE-2, CreateCollectionModal, UpdateScopeModal, DatasetsTab, KnowledgeBaseDetailPage)은 변경 모듈을 참조하지 않고 소스가 master와 같으며 단독 실행도 실패 → 기존 실패.
- L3(실 LLM E2E, SC-1/2/4)는 미실행.

### 2.8 Match Rate Summary (정적 공식)

| 축 | 점수 | 감점 사유 |
|----|------|----------|
| Structural | 100% | — |
| Functional | 96% | FR-01 깊이 위반 후보 사전 제외 없음(G-1) |
| Contract | 100% | — |
| **Overall** | **98.4%** | 0.2×100 + 0.4×96 + 0.4×100 |

## 3. Gap List

| ID | 심각도 | 확신 | 내용 | 위치 |
|----|--------|------|------|------|
| G-1 | Minor | 90% | Plan FR-01 "중첩 깊이 위반 후보 제외"를 추천 단계에서 하지 않는다. `ListAvailableSubAgentsUseCase` 도 깊이를 거르지 않는다. 후보가 손자 하위까지 가진 경우 추천·체크는 되고 스튜디오 저장 때 기존 `SubAgentWorkerBuilder` 가 422로 막는다. Design §6 은 이 동작을 "드묾, 기존 422 그대로"로 받아들였다 → Plan 문구와 Design 사이의 차이 | `application/agent_builder/list_available_sub_agents_use_case.py`, Design §6 |
| G-2 | Minor | 85% | 참조 원본 삭제 시 부모 실행 전체 실패(`workflow_compiler` ValueError) — 기존 동작, Plan·Design 에서 범위 밖으로 기록 | 기존 코드 |

Critical·Important 없음.

## 4. Code Quality

- 새 함수 40줄 이하, 중첩 2단계 이하. 포트는 예외를 던지지 않는다(매처·후보 리더 모두 실패 시 빈 결과).
- ruff 새 경고 없음(남은 3건은 master 기존: `use_case.py:539`, `test_degraded_prompt_policy.py` I001, `test_roles_parent_only.py` E501).
- 프론트 eslint 변경 파일 경고 0, tsc 변경 파일 신규 오류 0(남은 오류는 master 기존 테스트 픽스처).
- 보안: 에코된 id 는 매 호출 접근 가능 후보로 재검증, 이름·설명은 서버 값 사용(클라이언트 값 무시).

## 5. Test Coverage

| 층 | 새 테스트 |
|----|----------|
| 도메인 | `test_sub_agent_match.py`, `test_roles_existing.py` |
| 인프라 | `test_sub_agent_matcher.py`, `test_role_planner_covered.py` |
| 애플리케이션 | `test_use_case_existing_sub_agents.py`(13), `test_sub_agent_candidates.py` |
| API | `test_agent_pipeline_router_existing_sub_agents.py`(5) |
| 프론트 | `ExistingAgentSuggestions.test.tsx`(5), `index.test.tsx` 기존 에이전트 하위 추천(6), `wizardResultToForm.test.ts`(+2) |

## 6. Next Steps

1. G-1: 사용자 결정(2026-12-11) "그대로 진행" — Design §6 수용, Plan FR-01 문구 정정 완료. 반복(iterate) 없음.
2. module-5: OpenAI 크레딧 확보 후 SC-1·2·4 실측(로컬 에이전트 3~5개 준비).
3. `/pdca report` → 한 PR(백엔드+프론트).
