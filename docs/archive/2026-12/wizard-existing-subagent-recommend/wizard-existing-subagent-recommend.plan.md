# wizard-existing-subagent-recommend Planning Document

> **Summary**: 자연어 위저드가 요청 문장을 보고, 사용자가 접근할 수 있는 기존 에이전트 중 이름·설명이 맞는 것을 하위 에이전트로 추천한다. 맞는 것이 없으면 추천하지 않는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-11
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | "○○규정을 확인해서 △△ 작업하는 에이전트 만들어줘"라고 해도 위저드는 이미 있는 "○○규정 담당" 에이전트를 모른다. 사용자는 빌더에서 하위 에이전트를 직접 찾아 붙이거나, 같은 일을 하는 하위 에이전트를 새로 만든다. |
| **Solution** | 위저드 TOOLS 단계에서 접근 가능한 에이전트(내 것·부서 공개·전체 공개)의 이름·설명만 LLM에 보여 주고 요청과 맞는 것을 번호로 고르게 한다. 결과는 도구 카드 아래 체크 묶음으로 보여 주고, 체크한 것만 `sub_agent_configs` 참조로 저장한다. |
| **Function/UX Effect** | 위저드 정지 단계는 늘지 않는다. 맞는 에이전트가 있을 때만 묶음이 나타나고, 체크한 기존 에이전트가 맡는 일은 ROLES 새 담당 제안에서 빠진다. |
| **Core Value** | 이미 검증된 에이전트를 재사용해 같은 담당을 반복해서 만들지 않는다. 운영자(P2)가 만든 규정 담당 에이전트가 다른 사람의 에이전트 안에서 쓰인다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드가 기존 에이전트를 모르고 하위 에이전트를 항상 새로 만든다 |
| **WHO** | 자연어로 에이전트를 만드는 사용자(P2 운영자·일반 사용자), 공개 에이전트를 만든 운영자 |
| **RISK** | 이름·설명만으로 판단해 엉뚱한 에이전트를 추천(오탐), 참조한 원본이 나중에 바뀌거나 삭제됨 |
| **SUCCESS** | 맞는 에이전트가 있는 요청에서 추천 적중, 맞는 것이 없는 요청에서 추천 0건, 논스톱 결과 불변 |
| **SCOPE** | 백엔드 TOOLS 단계 추천 + ROLES 연동 + 생성 요청 전달 / 프론트 도구 카드 묶음 — 한 PR |

---

## 1. Overview

### 1.1 Purpose

위저드로 에이전트를 만들 때, 요청 안에 이미 있는 에이전트가 맡을 만한 일이 있으면 그 에이전트를 하위로 붙이자고 제안한다.

### 1.2 Background

현재 상태(코드 확인, 2026-12-11):

- 기존 에이전트를 하위로 참조하는 저장 경로는 이미 있다. `CreateAgentRequest.sub_agent_configs`(`ref_agent_id`, `description`)를 `SubAgentWorkerBuilder`가 `VisibilityPolicy.can_access`(본인·부서 공개·전체 공개)·순환 참조·중첩 깊이(`MAX_NESTING_DEPTH=2`)로 검증한다.
- 후보 목록 API `GET /api/v1/agents/available-sub-agents`가 같은 범위를 돌려준다. 빌더의 `SubAgentManagerModal`은 이를 써서 사람이 직접 고른다.
- 위저드 ROLES 단계(#265)는 **새** 하위 에이전트(`new_sub_agents`)만 만든다. 실행 조건도 "담당을 나눠 달라는 명시" 또는 "도구 3개↑·출처 2개↑"뿐이라, 문맥상 기존 에이전트가 맞는 경우를 보지 않는다.
- 하위 에이전트 상한은 부모당 3개(`MAX_SUB_AGENTS`).

따라서 새로 필요한 것은 "요청 문장 ↔ 기존 에이전트 이름·설명" 매칭과 그 결과를 위저드·ROLES·저장 요청으로 잇는 일이다.

### 1.3 Related Documents

- 위키: `docs/wiki/backend/agent-builder/create-pipeline.md` (6단계·ROLES·저장)
- 위키: `docs/wiki/backend/patterns/llm-id-selection-contract.md` (번호 id·서버 되돌림)
- 위키: `docs/wiki/backend/patterns/supervisor-graph-contracts.md` (하위 결과 전달)
- 아카이브: `wizard-role-subagents`(#265·#266), `tool-recommendation-coverage`(#272·#273)

---

## 2. Scope

### 2.1 In Scope

- [ ] 위저드 TOOLS 단계에서 접근 가능 에이전트 후보를 읽고, 이름·설명만으로 요청과 맞는 것을 LLM이 고른다(번호 id)
- [ ] 맞는 것이 없으면 추천 0건(빈 묶음은 화면에 안 보임)
- [ ] 응답에 추천 목록(에이전트 id·이름·설명·맡길 일 한 줄) 추가
- [ ] 도구 카드 아래 "쓸 만한 기존 에이전트" 체크 묶음(기본 체크 여부는 Design에서 결정)
- [ ] 체크한 기존 에이전트를 ROLES 계획기에 "이미 맡은 일"로 넘겨 같은 담당을 새로 만들지 않음. 기존+새 합계 3개 상한
- [ ] 저장 시 `sub_agent_configs` 참조로 전달(기존 검증 경로 재사용)
- [ ] 부모 지침의 `## 담당 위임` 부록에 기존 에이전트도 포함

### 2.2 Out of Scope

- 논스톱 파이프라인(`stop_after` 없음) — 지금과 같게 유지(회귀 잠금)
- 기존 에이전트 복사본 생성 — 참조만
- 부모 도구 추천 변경 — 겹치는 도구도 그대로 추천
- 에이전트 지침·도구 내용을 보는 매칭 — 이름·설명만 본다
- 빌더 수동 하위 선택 화면(`SubAgentManagerModal`) 변경
- 참조 원본이 바뀌었을 때 알림

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 후보는 `available-sub-agents`와 같은 범위(본인·부서 공개·전체 공개, 삭제 제외). 편집 중인 자기 자신은 제외. 중첩 깊이 위반 후보(손자 하위까지 가진 드문 경우)는 추천 단계에서 거르지 않고 저장 시 기존 `SubAgentWorkerBuilder` 422로 막는다(Design §6, 2026-12-11 Check 결정) | High | Pending |
| FR-02 | 매칭 입력은 요청 문장 + 후보의 이름·설명만. 지침·도구 목록은 넣지 않는다 | High | Pending |
| FR-03 | LLM은 후보를 요청 단위 번호(a1…)로 보고 번호와 "맡길 일" 한 줄을 돌려준다. 서버가 id로 되돌리고 후보 밖 번호는 버린다 | High | Pending |
| FR-04 | 요청에 해당 일이 없거나 맞는 후보가 없으면 빈 목록. 추천 최대 3개 | High | Pending |
| FR-05 | 위저드에서만 실행. 매칭 실패(LLM 오류·타임아웃)는 추천 없음으로 진행하고 TOOLS 단계를 실패시키지 않는다 | High | Pending |
| FR-06 | 위저드 도구 카드 아래 체크 묶음 표시. 추천 0건이면 묶음 숨김 | High | Pending |
| FR-07 | 체크한 기존 에이전트를 ROLES 계획기 입력에 "이미 맡은 일"로 전달 → 같은 일의 새 담당을 만들지 않음. 기존+새 합계 3개 초과 시 새 담당을 줄이고 note | High | Pending |
| FR-08 | 저장 요청에 체크한 항목을 `sub_agent_configs`로 담는다. 서버 검증은 기존 `SubAgentWorkerBuilder` 그대로 | High | Pending |
| FR-09 | 부모 지침의 `## 담당 위임` 부록에 기존 에이전트 이름과 맡길 일을 포함 | Medium | Pending |
| FR-10 | 매칭 LLM 호출은 보조 LLM 경유 + `INTERNAL_LLM_TAG`(사용자 스트림에 안 섞임) | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 성능 | TOOLS 단계 추가 지연이 셀렉터와 병렬 실행 기준 체감 증가 없음(직렬이면 +3초 이내) | 위저드 실측 단계 시간 |
| 보안 | 접근 불가 에이전트는 후보에도 응답에도 안 나옴. 저장 시 재검증 | 단위 테스트(다른 부서 private/department 후보) |
| 비용 | 후보가 많을 때 프롬프트 상한(후보 수·설명 길이) 적용 | 후보 200개 픽스처 토큰 측정 |
| 회귀 | 논스톱 응답·`steps[]` 6단계 value 불변 | 기존 파이프라인 테스트 + 계약 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~FR-10 구현, 백엔드 pytest·프론트 Vitest 통과
- [ ] API 계약 동기화(백엔드 응답 스키마 ↔ `idt_front/src/types`)
- [ ] 실제 화면에서 추천 묶음 확인

### 4.2 Success Criteria (측정)

| SC | 기준 |
|----|------|
| SC-1 | 맞는 기존 에이전트가 있는 요청 5건 중 4건 이상에서 해당 에이전트가 추천됨 |
| SC-2 | 맞는 에이전트가 없는 요청 5건에서 추천 0건(오탐 0) |
| SC-3 | 체크한 기존 에이전트와 같은 일의 새 담당이 ROLES에서 만들어지지 않음 |
| SC-4 | 저장된 부모가 기존 에이전트를 `sub_agent` 워커로 참조하고, 실행 시 하위 결과가 부모 답변에 들어감 |
| SC-5 | 접근 권한 없는 에이전트는 후보·추천·저장 어디에도 나오지 않음 |
| SC-6 | 논스톱 파이프라인 결과·단계 구성 불변 |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 이름·설명이 모호한 에이전트(예: "테스트", "내 에이전트")가 오탐 | 중 | 중 | 프롬프트에 "맞는 게 없으면 빈 목록" 출력 예시를 넣고, 확신 없는 매칭은 버리게 한다. SC-2로 실측 |
| 공개 에이전트가 많아 프롬프트가 커짐 | 중 | 저(현재) | 후보 수·설명 길이 상한. 넘으면 내 것→부서→전체, 최근 수정 순으로 자름(Design에서 확정) |
| 참조 원본이 수정·삭제되어 부모 동작이 바뀜 | 중 | 중 | 범위 밖(참조 선택). 원본 삭제 시 실행 경로 처리를 Design에서 확인하고, 깨지면 별도 사이클 |
| 기존 에이전트가 이미 하위를 가져 중첩 깊이 2 초과 | 저 | 저 | FR-01에서 후보 단계에서 제외(저장 검증과 같은 규칙) |
| 실행 비용 증가(하위 실행 추가) | 중 | 중 | 기본 체크 여부를 Design에서 결정, 카드에 "하위로 실행됨" 표시 |
| OpenAI 크레딧 소진으로 E2E 실측 불가 | 중 | 고 | 단위·계약 테스트로 먼저 닫고 SC-1·2·4 실측은 이월 가능 |

---

## 6. Impact Analysis

| 영역 | 변경 |
|------|------|
| `idt/src/application/agent_create_pipeline/use_case.py` | TOOLS 단계에 기존 에이전트 매칭 추가, ROLES 입력에 확정된 기존 에이전트 전달 |
| `idt/src/domain/agent_create_pipeline/` | 매칭 결과 검증 정책(번호 되돌림·상한·합계 3개) |
| `idt/src/domain/agent_create_pipeline/roles.py` | 기존 에이전트 몫을 반영한 담당 상한 |
| 파이프라인 요청/응답 스키마 | 추천 목록 필드, 위저드 재호출 시 확정 기존 에이전트 에코 |
| `idt/src/api/main.py` | 매처·후보 리더 조립 |
| `idt_front` 위저드(`AgentCreateEntryPage` 도구 카드) | 체크 묶음, 저장 요청 `sub_agent_configs` |
| `idt_front/src/types` | 응답 타입 동기화 |
| DB | 변경 없음(마이그레이션 0) |

---

## 7. Architecture Considerations

- 매칭은 TOOLS 단계 안에서 셀렉터와 병렬로 돈다(새 `PipelineStage` 추가 없음 → wire 계약 불변).
- 후보 읽기는 `ListAvailableSubAgentsUseCase`의 범위 규칙을 재사용한다(새 권한 규칙 금지).
- LLM 선택은 `llm-id-selection-contract` 규약(요청 단위 번호, 출력 형식 예시에 받을 키, 화이트리스트)을 따른다.
- 위저드 재호출은 stateless — 사용자가 확정한 기존 에이전트 id를 에코로 받고 서버가 접근 권한을 다시 검증한다.
- 저장은 기존 `sub_agent_configs` 경로. `new_sub_agents`와 함께 올 때 합계 3개 검증을 `AgentBuilderPolicy`에서 한다.

---

## 8. Convention Prerequisites

- 백엔드 TDD(pytest Red→Green), `uv run python -m pytest`
- 프론트 Vitest + MSW(`formData()` 금지), idt_front prettier 금지
- 구조화 출력 LLM 호출은 `INTERNAL_LLM_TAG` 계약 테스트
- worktree에서 작업, 백엔드+프론트 한 PR

---

## 9. Next Steps

1. [ ] `/pdca design wizard-existing-subagent-recommend` — 3안 비교(매칭 위치·후보 상한·기본 체크·원본 삭제 시 실행 처리)
2. [ ] Design에서 확인할 것: 원본 삭제·비공개 전환 시 부모 실행 경로 동작, 후보 수 상한 값

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-11 | 초안 — 사용자 확인 사항 반영(이름·설명만 판단, 없으면 미추천, 권한 범위 전체, 참조, 위저드 전용, 도구 카드 묶음, ROLES 중복 제거, 부모 도구 추천 유지) | 배상규 |
