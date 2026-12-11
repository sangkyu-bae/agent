# wizard-existing-subagent-recommend Completion Report

> 작성일: 2026-12-11 · 브랜치 `feat/wizard-existing-subagent-recommend`(미커밋) · Match Rate 98.4%(정적)

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| 기능 | 자연어 위저드가 접근 가능한 기존 에이전트를 이름·설명만으로 판단해 하위 에이전트로 추천 |
| 기간 | 2026-12-11 (Plan → Design → Do module-1~4 → Check) |
| 범위 | 백엔드 TOOLS 단계 매칭·ROLES 연동·응답 필드 / 프론트 도구 카드 체크 묶음·스튜디오 넘김 |
| 설계안 | C안(실용 균형) — TOOLS 단계 안 매처, 셀렉터와 병렬 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 98.4% (Structural 100 · Functional 96 · Contract 100) |
| Success Criteria | 정적 기준 3/6 충족, 1 부분, 2 실측 대기 |
| 반복(Act) | 0회 — Critical·Important 없음 |
| 마이그레이션 | 0 |
| 테스트 | 백엔드 파이프라인 350 통과·1 skip / 프론트 2599 통과(실패 10건은 무관 기존 실패) |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드는 이미 있는 "○○규정 담당" 같은 에이전트를 몰라, 사용자가 빌더에서 직접 찾아 붙이거나 같은 일을 하는 하위 에이전트를 새로 만들었다. |
| **Solution** | TOOLS 단계에서 권한 범위의 에이전트 이름·설명만 보조 LLM에 보여 주고 요청 단위 번호(a1…)로 최대 3개를 고르게 했다. 서버가 번호를 id로 되돌리고, 체크한 항목은 매 호출 다시 확인한다. |
| **Function/UX Effect** | 정지 단계는 그대로다. 맞는 에이전트가 있을 때만 도구 카드 아래 체크 묶음(기본 해제, 출처 배지, 참조 안내)이 나타난다. 체크하면 역할 분담에서 같은 일의 새 담당이 빠지고(합계 3), 부모 지침 위임 부록과 스튜디오 하위 목록에 들어간다. |
| **Core Value** | 검증된 에이전트를 참조로 재사용해 같은 담당을 반복해서 만들지 않는다. 운영자(P2)가 만든 공개 에이전트가 다른 사람의 에이전트 안에서 쓰인다. |

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|----|------|------|------|
| SC-1 | 맞는 요청 5건 중 4건 이상 추천 | ⏳ 실측 대기 | OpenAI 크레딧 소진 — module-5 이월 |
| SC-2 | 맞는 것 없는 요청 5건 추천 0건 | ⏳ 실측 대기 | 같은 이유. 0건 경로는 단위 테스트로 확인 |
| SC-3 | 같은 일의 새 담당 미생성 | ✅ (단위) | 계획기 `covered` 전달·프롬프트 규칙·예산 테스트 |
| SC-4 | 저장된 부모가 기존 에이전트를 워커로 참조·실행 | ⚠️ 부분 | 저장 경로(`form.subAgents`→`sub_agent_configs`) 확인, 실행 반영은 실측 필요 |
| SC-5 | 권한 없는 에이전트 배제 | ✅ | 후보 범위 = available-sub-agents, 에코 재검증 테스트 |
| SC-6 | 논스톱 불변 | ✅ | 논스톱 매처 미호출 테스트, 파이프라인 회귀 |

**3/6 충족 · 1 부분 · 2 대기** (대기·부분은 모두 실 LLM 실측 항목)

## 1.5 Decision Record Summary

| 결정 | 출처 | 반영 | 결과 |
|------|------|------|------|
| 판단 근거는 이름·설명만, 맞는 게 없으면 0건 | 사용자(Plan) | ✅ | 매처 입력에 지침·도구 없음, `{"matches": []}` 허용 |
| 후보는 권한 범위 전체, 참조(복사 아님) | 사용자(Plan) | ✅ | `ListAvailableSubAgentsUseCase` 래핑, `sub_agent_configs` 저장 |
| 위저드 전용, 새 정지 단계 없음 | 사용자(Plan) | ✅ | `should_match`(stop=tools·미확정), 도구 카드 아래 묶음 |
| 체크한 몫은 ROLES 새 담당에서 뺌(합계 3) | 사용자(Plan) | ✅ | `role_budget`·`validate(max_roles=)`·note |
| C안 — 셀렉터와 병렬 | 사용자(Design) | ✅ | `asyncio.gather` — TOOLS 지연 증가 최소 |
| 기본 체크 해제 | 사용자(Design) | ✅ | 오탐이 그대로 저장되지 않음 |
| FR-10 태그 해당 없음 | Design 정정 | ✅ | 파이프라인 LLM 은 채팅 스트림 경로가 아님 |
| 깊이 위반 후보는 저장 시 422 | Check 결정(G-1) | ✅ | Plan FR-01 문구 정정 |

## 2. Related Documents

- Plan: `idt/docs/01-plan/features/wizard-existing-subagent-recommend.plan.md`
- Design: `idt/docs/02-design/features/wizard-existing-subagent-recommend.design.md`
- Analysis: `idt/docs/03-analysis/wizard-existing-subagent-recommend.analysis.md`

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 내용 | 상태 |
|----|------|------|
| FR-01 | 후보 = 권한 범위 전체(깊이 위반은 저장 시 422) | ✅ (문구 정정) |
| FR-02 | 매칭 입력은 요청 + 이름·설명만 | ✅ |
| FR-03 | 요청 단위 번호 → 서버가 id 복원, 후보 밖 번호 버림 | ✅ |
| FR-04 | 맞는 것 없으면 빈 목록, 최대 3 | ✅ |
| FR-05 | 위저드 전용, 매칭 실패는 추천 없음으로 진행 | ✅ |
| FR-06 | 도구 카드 아래 체크 묶음, 0건이면 숨김 | ✅ |
| FR-07 | ROLES 계획기에 "이미 맡은 일", 합계 3 초과 시 새 담당 축소·note | ✅ |
| FR-08 | 체크 항목을 `sub_agent_configs` 로 저장 | ✅ |
| FR-09 | 부모 `## 담당 위임` 부록에 기존 에이전트 포함 | ✅ |
| FR-10 | 내부 LLM 태그 | — 해당 없음(Design 정정) |

### 3.2 Non-Functional Requirements

- 포트는 예외를 던지지 않음(매처·후보 리더 실패 → 빈 결과), 매처 타임아웃 20초(`AGENT_PIPELINE_SUBAGENT_MATCHER_TIMEOUT_SEC`).
- 프롬프트 후보 상한 100, 설명 미리보기 160자, 맡길 일 200자.
- 기존 요청(새 필드 없음) 응답 불변.

### 3.3 Deliverables

| 층 | 파일 |
|----|------|
| 도메인 | `domain/agent_create_pipeline/sub_agent_match.py`(신규), `interfaces.py`, `roles.py` |
| 인프라 | `infrastructure/agent_create_pipeline/sub_agent_matcher.py`(신규), `role_planner.py`, `config/agent_create_pipeline_config.py` |
| 애플리케이션 | `application/agent_create_pipeline/use_case.py`, `events.py`, `sub_agent_candidates.py`(신규) |
| 인터페이스 | `interfaces/schemas/agent_pipeline.py`, `api/routes/agent_pipeline_router.py`, `api/main.py` |
| 프론트 | `types/agentPipeline.ts`, `AgentCreateEntryPage/{index.tsx, components/ExistingAgentSuggestions.tsx(신규), ToolsStep.tsx, RolesStep.tsx}`, `store/agentDraftStore.ts`, `utils/wizardResultToForm.ts` |
| 테스트 | 백엔드 신규 8파일, 프론트 신규 1파일 + 기존 2파일 보강 |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 사유 | 조건 |
|------|------|------|
| module-5 실측(SC-1·2·4) | OpenAI 크레딧 소진 | 크레딧 확보 후 로컬 에이전트 3~5개 준비 → 맞는 요청 5·안 맞는 요청 5 |
| 화면 확인(도구 카드 묶음·역할 카드 줄) | 서버는 사용자가 기동 | 실측 때 함께 |
| 참조 원본 삭제 시 부모 실행 전체 실패(G-2) | 기존 동작, 범위 밖 | 별도 사이클 후보 |

### 4.2 Cancelled/On Hold Items

- 추천 단계 깊이 위반 후보 제외(G-1): 사용자 결정으로 보류 — 저장 시 기존 422 유지.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | 점수 |
|----|------|
| Structural | 100% |
| Functional | 96% |
| Contract | 100% |
| Overall | 98.4% |

### 5.2 Resolved Issues

- 확정 역할 예산 테스트 픽스처가 이미 배정된 도구를 재사용해 담당이 지워지던 문제 → 단일 도구 담당 3개로 재구성.
- 논스톱 테스트가 문서생성기 도구 때문에 GENERATION_TYPE_REQUIRED 로 빠지던 문제 → 셀렉터 가짜 결과 교체.
- 새 파일 ruff E501 정리(남은 3건은 master 기존).

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 기존 저장 경로(`sub_agent_configs`+`SubAgentWorkerBuilder`)와 후보 조회 유스케이스를 그대로 재사용해 DB·저장 검증을 새로 만들지 않았다.
- 새 kwargs(`covered`, `appendix`)는 값이 있을 때만 넘겨 기존 테스트 대역을 고치지 않았다.
- 매처를 셀렉터와 병렬로 돌려 위저드 첫 응답 지연을 늘리지 않았다.

### 6.2 What Needs Improvement (Problem)

- gap-detector 에이전트가 30턴 한도에 걸려 보고서 없이 끝남 → 직접 분석.
- 프론트 전체 회귀(`--no-file-parallelism`)가 10분을 넘겨 첫 실행이 시간 제한에 걸림.

### 6.3 What to Try Next (Try)

- 분석 에이전트에는 확인 항목을 5개 이하로 좁혀 주고 파일 출력을 먼저 지시.
- 프론트 전체 회귀는 처음부터 timeout 1시간으로 백그라운드 실행.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- 실 LLM 이 필요한 SC 는 Plan 단계에서 "실측 SC"로 따로 표시해 정적 Check 와 섞이지 않게 한다.

### 7.2 Tools/Environment

- worktree 테스트는 `.env` 가 없어 `OPENAI_API_KEY=sk-dummy` 가 필요하다.

## 8. Next Steps

### 8.1 Immediate

1. 커밋·PR(백엔드+프론트 한 PR).
2. 머지 후 archive.

### 8.2 Next PDCA Cycle

- module-5 실측(크레딧 확보 후).
- 참조 원본 삭제·비공개 전환 시 부모 실행 처리(G-2) 후보.

## 9. Changelog

### v1.0.0 (2026-12-11)

- 위저드 도구 카드에 "쓸 만한 기존 에이전트" 추천(기본 체크 해제, 최대 3).
- 파이프라인 요청 `existing_sub_agents`, 응답 `sub_agent_suggestions`·`existing_sub_agents` 추가(추가형, 기존 계약 유지).
- 역할 분담이 체크한 기존 에이전트 몫을 빼고 합계 3을 지킨다.
- 스튜디오 넘김 시 기존 에이전트를 하위 에이전트(참조)로 채운다.

## Version History

| 버전 | 날짜 | 내용 | 작성 |
|------|------|------|------|
| 1.0 | 2026-12-11 | 완료 보고서 | 배상규 |
