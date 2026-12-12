# builder-save-robustness Planning Document

> **Summary**: Agent Builder 저장 흐름의 결함 4건(E-1 지침 4,000자 상한 불일치, E-2 같은 도구 두 표기 뒤 중복 키 500, E-3 목록 조회 실패 중 초안 적용, D-3 저장 후 테스트 탭으로 못 감)을 고친다.
>
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Date**: 2026-12-11
> **Status**: Draft
> **출처**: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` 순서 4 (E-1·E-2·E-3·D-3)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드가 만든 4,000자 넘는 지침(실측 4,785자)이 저장에서 거부되고, 같은 도구를 두 표기로 보낸 수정 뒤에는 그 에이전트의 다음 수정이 500 으로 실패한다. 모델 목록 조회가 실패한 채 초안을 적용하면 모델이 빈 채로 열리고, 저장을 마치면 대화상자의 어느 버튼을 눌러도 목록으로 가서 바로 테스트할 수 없다. |
| **Solution** | 지침 상한을 8,000자 한 상수로 통일하고 화면에서 저장 전에 막는다. 중복 키는 재현으로 원인을 확정해 고치고 저장 직전 같은 worker_id 를 하나로 줄인다. 목록 조회가 실패하면 초안 적용을 미루고 다시 시도를 안내한다. 저장 완료 대화상자에 '테스트하기'·'목록으로'를 나눈다. |
| **Function/UX Effect** | 위저드 결과를 손으로 줄이지 않고 바로 저장할 수 있고, 저장 직후 테스트 탭에서 결과를 확인할 수 있다. 저장·수정이 서버 오류로 끊기지 않는다. |
| **Core Value** | P2 에이전트 소유자가 "만들기 → 저장 → 테스트"를 한 흐름으로 끝낼 수 있어야 Agent Builder 를 믿고 쓴다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드·Fix 로 만든 에이전트가 저장 단계에서 막히거나 이후 수정이 500 으로 깨지고, 저장 후 바로 테스트할 수 없다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 에이전트를 만들고 고치는 사람) |
| **RISK** | 상한을 올리면 기존 4,000자 전제 코드(Fix 출력 절단·하위 에이전트 생성)가 어긋남 / E-2 원인이 캐시라면 다른 수정 경로에도 영향 / 저장 후 화면 전환이 ?edit·returnTo 흐름과 충돌 |
| **SUCCESS** | 4,785자 위저드 지침 저장 200, 두 표기 PATCH 뒤 이어지는 수정 200(중복 행 0), 목록 조회 실패 시 모델 빈 폼이 열리지 않음, 저장 후 '테스트하기'로 테스트 탭 진입 |
| **SCOPE** | ① 지침 상한 8,000 통일(백엔드 정책·Fix·하위 + 화면 사전 차단) → ② E-2 재현·원인 수정·저장 직전 중복 제거 → ③ 초안 적용 보류·다시 시도 → ④ 저장 완료 대화상자 분기 |

---

## 1. Overview

### 1.1 Purpose

Agent Builder 에서 에이전트를 만들고 저장하고 고치는 흐름이 서버 오류나 막다른 화면 없이 끝나게 한다.

### 1.2 Background

2026-12-05 자연어 에이전트 생성 E2E 와 builder-doc-type-guard 실측(R-2·R-3)에서 발견해 이월된 결함이다. 순서표의 1·2·3·5 번 사이클이 끝나 마지막으로 남았다.

확인한 코드 사실:

| # | 사실 | 위치 |
|---|---|---|
| E-1 | 생성·수정 요청 스키마는 8,000자(prompt-depth FR-20)인데 도메인 정책 `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH = 4000` 이 그대로라 생성(`create_agent_use_case.py:330`)·수정(`UpdateAgentPolicy.validate_update`) 모두 4,000자에서 거부 | `idt/src/domain/agent_builder/policies.py:93,124,440` |
| E-1 | Fix 탭 요청 `ComposeCurrentConfig.system_prompt` 4,000, Fix 출력도 4,000 으로 절단, 새 하위 에이전트 요청 4,000 | `application/agent_composer/schemas.py:20`, `compose_agent_use_case.py:288`, `application/agent_builder/schemas.py:142` |
| E-2 | 요청 단계 `normalize_tool_id` 가 `internal:` 접두사를 벗기고 같은 id 를 합친다. 그런데도 "200 뒤 다음 수정 500, 재시작하면 해소, DB 무손상" → 프로세스 안 상태(캐시·세션)나 빌트인 워커 병합이 원인 후보. DB 제약은 `uq_agent_worker (agent_id, worker_id)` | `worker_skeleton_builder.py:20,103`, `update_agent_use_case.py:356`, `V010` |
| E-3 | 스튜디오는 모델·도구 목록이 *로딩 중*일 때만 초안 소비를 미룬다. 조회 *실패*(로딩 끝·data 없음)면 그대로 소비해 모델이 `''` 로 열림 | `idt_front/src/pages/AgentBuilderPage/index.tsx:234,269`, `utils/composeDraftToForm.ts:38` |
| D-3 | 저장 결과 `ConfirmDialog` 의 `onClose`·`onConfirm` 이 같은 핸들러 → 성공이면 항상 목록(또는 returnTo) | `AgentBuilderPage/index.tsx:730,893-894` |

### 1.3 Related Documents

- 출처: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md`
- builder-doc-type-guard 분석 R-2·R-3: `docs/archive/2026-12/builder-doc-type-guard/builder-doc-type-guard.analysis.md:131-132`
- prompt-depth(4,000→8,000 스키마 변경 이력): 스키마 주석 `application/agent_builder/schemas.py:180`

---

## 2. Scope

### 2.1 In Scope

- [ ] E-1 지침 상한 8,000 단일 상수: 도메인 정책·Fix 요청·Fix 출력 절단·새 하위 에이전트 요청
- [ ] E-1 화면: 지침이 8,000자를 넘으면 저장 전에 막고 이유 표시(글자 수 표시와 같은 상수)
- [ ] E-2 재현 스크립트로 원인 확정 → 원인 수정 + 워커 저장 직전 같은 worker_id 하나만 남김 + 회귀 테스트
- [ ] E-3 모델·도구 목록 조회 실패 시 초안 적용 보류, 안내 + 다시 시도, 성공하면 그때 적용(초안 유지)
- [ ] D-3 저장 완료 대화상자: '테스트하기'(저장한 에이전트 수정 화면 + 테스트 탭) / '목록으로'(기존 동작), 닫기는 화면에 머무름
- [ ] 실측: 4,785자 지침 저장, 두 표기 PATCH → 이어지는 수정, 화면 확인(E-3·D-3)

### 2.2 Out of Scope

- 미들웨어 에이전트(별도 제품) 지침 4,000 상한
- 지침 길이 자체를 줄이는 위저드 생성 개선
- 문서추출기·발표 생성기 저장 검증(E-4), 문서 유형 이름 문장형(E-5)
- 저장 후 자동 테스트 실행

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 에이전트 지침 상한은 한 상수(8,000)로 생성·수정 정책·요청 스키마·Fix 요청·Fix 출력 절단·새 하위 에이전트가 공유한다 | High | Pending |
| FR-02 | 화면은 지침이 상한을 넘으면 저장을 막고 "지침은 8,000자 이하" 안내를 보인다(서버 422 에 의존하지 않음) | High | Pending |
| FR-03 | 같은 도구를 서로 다른 표기로 보낸 수정이 이후 수정의 중복 키 500 을 일으키지 않는다(원인 수정) | High | Pending |
| FR-04 | 워커 저장 직전 같은 worker_id 가 둘 이상이면 하나만 남기고 warning 로그(방어) | Medium | Pending |
| FR-05 | 모델·도구 목록 조회가 실패하면 초안·위저드 결과를 적용하지 않고 보관하며, 안내와 다시 시도를 보인다. 재조회 성공 시 적용 | High | Pending |
| FR-06 | 저장 성공 대화상자에 '테스트하기'(저장한 에이전트 수정 화면에 머물고 테스트 탭 선택)와 '목록으로'(기존 동작: returnTo 있으면 그곳)를 둔다. 닫기는 화면에 머문다 | High | Pending |
| FR-07 | 저장 실패 대화상자는 지금처럼 닫으면 화면에 남는다 | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호환성 | 4,000자 이하 지침·단일 표기 도구 요청은 기존과 같은 결과 | 기존 테스트 |
| 계약 | 상한 상수 정합을 테스트로 강제(스키마·정책·Fix·하위) | 계약 테스트 |
| API | 응답 형식·엔드포인트 변경 없음 | 기존 API 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 4,785자 지침으로 생성·수정 저장 200, 8,001자는 422(단위 + 실측)
- [ ] SC-2: Fix 탭에 4,000자 넘는 현재 지침을 보내도 422 가 아니고, Fix 출력이 4,000자에서 잘리지 않는다(단위)
- [ ] SC-3: `document_generator` + `internal:document_generator` 를 함께 보낸 PATCH 뒤 같은 프로세스에서 이름만 바꾸는 PATCH 가 200, `agent_tool` 같은 worker_id 행 1개(재현 스크립트 + 회귀 테스트)
- [ ] SC-4: 모델 목록 조회 실패 상태에서 초안이 적용되지 않고 안내·다시 시도가 보이며, 재조회 성공 시 모델이 채워진 초안이 적용된다(프론트 테스트 + 화면)
- [ ] SC-5: 저장 성공 후 '테스트하기' → 같은 에이전트 수정 화면·테스트 탭, '목록으로' → 목록(또는 returnTo)(프론트 테스트 + 화면)
- [ ] SC-6: 화면에서 8,000자 초과 지침은 저장 전에 막힌다(프론트 테스트)
- [ ] SC-7: 백엔드·프론트 회귀 신규 실패 0

### 4.2 Quality Criteria

- [ ] 변경 파일 lint·tsc 신규 오류 0
- [ ] TDD: 테스트 먼저(Red 확인) 후 구현

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 4,000 을 전제로 한 다른 코드(시장 분석 기본 지침 주석, 테스트 기대값)가 어긋남 | Medium | Medium | 4000 검색으로 사용처 전수 확인, 상수 정합 테스트 |
| E-2 가 재현되지 않음 | Medium | Medium | 재현 실패 시 저장 직전 중복 제거(FR-04)만으로 증상 차단하고 원인 후보를 기록 |
| 상한 8,000 으로 LLM 입력 토큰 증가 | Low | Medium | 기존 스키마가 이미 8,000 — 정책만 맞추는 것이라 실제 허용 범위는 의도와 같음 |
| '테스트하기' 전환이 ?edit·returnTo·fromEntry 흐름과 충돌 | Medium | Low | 기존 handleEdit 경로를 재사용, 상태 전이 테스트 |
| 목록 조회 실패 보류 중 사용자가 화면을 떠나 초안 유실 | Low | Low | 보류 중 초안은 스토어에 유지(소비하지 않음) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH` | domain 상수 | 4000 → 8000, 스키마·Fix·하위가 참조 |
| `ComposeCurrentConfig.system_prompt`, `NewSubAgentRequest.system_prompt` | 요청 스키마 | max_length 4000 → 상수 |
| 수정 경로 워커 저장 | application/infrastructure | E-2 원인 수정 + 저장 직전 worker_id 중복 제거 |
| `AgentBuilderPage` | 프론트 페이지 | 초안 소비 조건(실패 보류), 저장 결과 대화상자 분기, 지침 상한 사전 차단 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| validate_system_prompt | 생성·수정 검증 | create/update use case | 상한만 변경 |
| Fix compose | 요청·출력 | agent_composer | 4,000 → 8,000, 출력 절단 안내 문구 숫자 |
| 위저드 하위 에이전트 생성 | NewSubAgentRequest | create use case | 상한 변경 |
| 초안 소비 effect | 진입 화면·Fix 핸드오프 | AgentBuilderPage | 실패 시 보류 분기 추가 |
| 저장 결과 대화상자 | 생성·수정 성공·실패 | AgentBuilderPage | 버튼 분기 |

### 6.3 Verification

- [ ] 백엔드 관련 묶음(agent_builder·agent_composer·agent_create_pipeline·prompt_composer) + 전체 회귀
- [ ] 프론트 agent-builder·pages 회귀(--no-file-parallelism)
- [ ] 실측: TestClient 인프로세스로 4,785자 생성·두 표기 PATCH 연속 수정

---

## 7. Architecture Considerations

### 7.1 Project Level

Dynamic (기존 Thin DDD 구조 유지).

### 7.2 Key Architectural Decisions

| Decision | Selected | Rationale |
|----------|----------|-----------|
| 지침 상한 | 8,000 단일 상수(domain 정책) | 사용자 결정. 스키마가 이미 8,000 — 정책·Fix·하위만 뒤처짐 |
| E-2 | 원인 수정 + 저장 직전 중복 제거 | 사용자 결정. 원인이 캐시여도 저장 단계 방어가 증상을 막음 |
| E-3 | 조회 성공까지 보류 + 다시 시도 | 사용자 결정. 빈 모델 폼을 아예 만들지 않음 |
| D-3 | '테스트하기' / '목록으로' 두 버튼, 닫기는 머무름 | 사용자 결정 |
| 미들웨어 에이전트 4,000 | 유지(범위 밖) | 별도 제품·별도 정책 |

---

## 8. Convention Prerequisites

- 백엔드: `idt/CLAUDE.md`, TDD(pytest), 로그 규칙 LOG-001, worktree 테스트는 메인 venv + `PYTHONPATH=.`
- 프론트: `idt_front/CLAUDE.md`, Vitest + RTL + MSW, 컴포넌트 파일 런타임 상수 export 금지(상수는 `src/types/*.ts`·`constants`), prettier 금지
- worktree: `../wt/builder-save-robustness`, 프론트 node_modules junction(삭제 전 먼저 제거)

---

## 9. Next Steps

1. [ ] `/pdca design builder-save-robustness` — E-2 재현 스크립트로 원인 확정 포함
2. [ ] Do (백엔드 → 프론트)
3. [ ] 실측·화면 확인 → Check

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | 초안: E-1 8,000 통일·E-2 원인+방어·E-3 보류·D-3 두 버튼(사용자 결정) | 배상규 |
