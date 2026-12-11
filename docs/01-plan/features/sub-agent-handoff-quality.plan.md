# sub-agent-handoff-quality Planning Document

> **Summary**: 하위 에이전트로 넘기는 참고자료가 잘려 수치가 빠지고, 하위 결과가 부모 입력을 키우며, 프롬프트가 실제로 없는 담당을 적는 문제를 고친다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-10
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 역할 분담 에이전트에서 ① 하위에 넘기는 참고자료가 최신 산출 앞 4,000자만 남아 당기순이익 같은 뒷부분 수치가 빠지고, ② 하위 결과가 상한 없이 부모 대화 기록에 쌓여 입력 비용이 늘며($0.57→$0.75), ③ 생성된 프롬프트가 실제로 없는 "재무 담당"·"보고서 담당"을 적는다. |
| **Solution** | 참고자료는 근거 예산 정책(EvidenceBudgetPolicy)으로 모든 담당 결과의 앞·뒤를 보존하고(12,000자), 하위 결과는 12,000자를 넘을 때만 보조 LLM 으로 요약하되 수치 대조에 실패하거나 호출이 실패하면 결정적 자르기로 대체한다. 프롬프트 생성(위저드·Fix 탭)에는 실제 하위 에이전트 목록을 넘겨 없는 담당을 적지 않게 한다. |
| **Function/UX Effect** | 역할 분담 보고서에 재무 수치가 빠지지 않고, 하위 결과가 커도 부모 호출 비용이 늘지 않으며, 프롬프트의 담당 목록이 실제 구성과 일치한다. |
| **Core Value** | 역할 분담을 켜도 결과물 품질과 비용이 단일 에이전트보다 나빠지지 않아야 P2 가 역할 분담을 믿고 쓴다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 역할 분담 시 수치 누락·비용 증가·프롬프트와 실제 구성 불일치 |
| **WHO** | P2 에이전트 소유자(위저드·Fix 탭으로 역할 분담 에이전트 생성·수정), 그 에이전트 사용자(보고서 수신) |
| **RISK** | LLM 요약이 수치를 바꾸거나 빠뜨림 / 요약 호출이 사용자 스트림에 섞임 / 요약 지연 / Fix 탭 API 계약 변경 |
| **SUCCESS** | E2E ③ 재현에서 당기순이익 포함, 부모 입력 비용이 수정 전보다 낮음, 프롬프트 속 담당 이름이 실제 하위와 일치, 수치 대조 실패 시 결정적 대체 |
| **SCOPE** | ① 참고자료 근거 예산 → ② 하위 결과 요약(조건부)+대조+대체 → ③ 위저드 프롬프트에 실제 담당 → ④ Fix 탭 하위 구성 전달(풀스택) → ⑤ 실측 |

---

## 1. Overview

### 1.1 Purpose

역할 분담(하위 에이전트) 경로에서 정보 손실과 비용 증가를 막고, 프롬프트가 실제 구성을 설명하게 한다.

### 1.2 Background

- 출처: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` §2 C-1·C-2·B-1·B-2, 작업 순서 제안 3순위(1·2순위 wizard-tool-dependencies·llm-routing-hardcoded-openai 종료).
- 코드 확인(master `075d3e46`):

| 문제 | 위치 | 현재 동작 |
|---|---|---|
| C-1 | `idt/src/domain/agent_builder/sub_agent_context_policy.py:38` `DEFAULT_REFERENCE_MAX_CHARS = 4000`, `_pick_within_budget` | 최신 산출부터 채우다 안 맞는 항목에서 멈춰 이전 산출은 통째로 버리고, 최신 1건이 넘으면 앞부분만(`…(절단됨)`). 설정으로 바꿀 수 없음 |
| C-2 | `idt/src/application/agent_builder/sub_agent_result.py:26` `collect_sub_agent_answer` → `workflow_compiler._wrap_sub_agent` | 담당별 최신 결과를 상한 없이 `[name]\n…` 로 이어 부모 `messages` 에 AIMessage 로 추가 → 이후 모든 부모 LLM 호출 입력에 남음 |
| B-1·B-2 위저드 | `agent_create_pipeline/use_case.py` `_run_prompt` → `compose_prompt_use_case.py` | 프롬프트 생성 LLM 은 요청·도구만 받고 실제 역할 계획은 생성 뒤 "담당 위임" 부록으로만 붙음 → 요청의 "보고서 담당"을 역할로 옮겨 적음(결과물 도구는 부모 유지라 그런 하위는 없음) |
| B-1·B-2 Fix 탭 | `idt_front/.../FixAgentPanel.tsx` → `ComposeCurrentConfig`(sub_agent 필드 없음) → `composer.py` | composer 가 연결된 하위 에이전트를 모름 |

- 재사용 정책: `idt/src/domain/agent_builder/evidence_budget_policy.py` `EvidenceBudgetPolicy(max_chars, head_ratio=0.6).render(items)` — 항목별 몫, 앞 60%·뒤 40% 보존, `…(중간 N자 생략)…` 표기(P1-1, PR #242).

### 1.3 Related Documents

- `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md`
- wizard-role-subagents(PR #265), document-generator-evidence-budget(PR #242) archive
- llm-routing-hardcoded-openai(`UtilityLLMResolver`, PR #270)

---

## 2. Scope

### 2.1 In Scope

- [ ] C-1: 하위 참고자료를 `EvidenceBudgetPolicy` 로 구성 — 모든 담당 산출 유지, 항목별 앞·뒤 보존, 상한 새 설정 키(기본 12,000자)
- [ ] C-2: 하위 결과(부모로 돌아가는 답)가 상한(새 설정 키, 기본 12,000자)을 넘을 때만 보조 LLM(공급자 경유) 요약
  - 요약 지침: 숫자·날짜·종목코드·고유명사·출처는 원문 그대로
  - 숫자 대조: 요약에 원문에 없는 수치가 있으면 요약 폐기 → 결정적 자르기(`EvidenceBudgetPolicy`)로 대체
  - 요약 예외·타임아웃(기본 30초) → 결정적 자르기 + warning
  - 내부 LLM 호출 태그(INTERNAL_LLM_TAG)로 사용자 스트림에 섞이지 않게
- [ ] B 위저드: 프롬프트 생성에 실제 역할 계획(담당 이름·설명)을 입력으로 넘기고 "목록에 없는 담당을 쓰지 말 것", 역할 분담이 없으면 "하위 담당을 만들지 말 것"
- [ ] B Fix 탭: 현재 연결된 하위 에이전트(이름·설명)를 compose 요청에 실어 composer 가 알게 함 — 백엔드 스키마 + 프론트 타입·서비스·패널(풀스택, API 계약 동기화)
- [ ] 관측 로그: 참고자료·하위 결과의 원문/결과 글자 수, 요약 여부·대체 사유(본문은 로그에 남기지 않음)

### 2.2 Out of Scope

- B-3(supervisor 가 호출하지 않은 도구를 "마쳤다"고 기록)
- 하위 에이전트 추가·삭제 UI 변경
- 문서 생성기 근거 예산(이미 P1-1)·이미지 노드의 `evidence_block[:4000]`
- 기존 저장 에이전트 프롬프트 자동 보정

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 하위 참고자료는 모든 담당 산출을 포함하고, 상한 초과 시 항목별 앞·뒤를 보존하며 생략 표기를 남긴다 | High | Pending |
| FR-02 | 참고자료 상한은 설정 키로 바꿀 수 있다(기본 12,000자) | Medium | Pending |
| FR-03 | 하위 결과가 상한(기본 12,000자) 이하이면 지금과 같은 원문을 부모에 넘긴다 | High | Pending |
| FR-04 | 상한 초과 시 보조 LLM 으로 요약하며, 숫자·날짜·코드·고유명사·출처 보존을 지시한다 | High | Pending |
| FR-05 | 요약에 원문에 없는 수치가 있으면 요약을 버리고 결정적 자르기 결과를 넘긴다 | High | Pending |
| FR-06 | 요약 예외·타임아웃 시 결정적 자르기 + warning, 실행은 계속한다 | High | Pending |
| FR-07 | 요약 호출은 내부 LLM 태그로 사용자 스트림에 노출되지 않는다 | High | Pending |
| FR-08 | 위저드 프롬프트 생성이 실제 역할 계획을 받아 목록에 없는 담당을 쓰지 않는다 | High | Pending |
| FR-09 | Fix 탭 compose 요청이 현재 하위 에이전트 구성을 포함하고, composer 가 이를 근거로 프롬프트를 고친다 | High | Pending |
| FR-10 | 처리 결과 글자 수·요약/대체 사유를 로그로 남긴다(본문 제외) | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호환성 | 상한 이하 입력은 참고자료·결과 모두 기존 형식 유지 | 기존 테스트 + 동일성 테스트 |
| 비용 | E2E ③ 재현에서 부모 입력 비용이 수정 전보다 낮거나 같음 | 실행 비용 기록 |
| 지연 | 요약은 상한 초과 때만, 타임아웃 30초 | 로그 |
| API | Fix 탭 요청 필드 추가는 선택 필드(기존 클라이언트 호환) | 계약 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 긴 재무 산출(4,000자 이후에 당기순이익)이 있는 참고자료에서 당기순이익이 하위 입력에 남는다 (단위)
- [ ] SC-2: 상한 이하 하위 결과는 수정 전과 동일 문자열 (단위)
- [ ] SC-3: 상한 초과 시 요약이 쓰이고, 요약에 원문에 없는 수치가 있으면 결정적 자르기로 대체된다 (단위)
- [ ] SC-4: 요약 예외·타임아웃 시 결정적 자르기 + warning, 실행 계속 (단위)
- [ ] SC-5: 위저드·Fix 탭 프롬프트의 담당 이름이 실제 하위 구성과 일치한다(없는 담당 0) — 단위 + 실측
- [ ] SC-6: E2E ③ 재현 전·후 1회씩 — 수정 후 보고서에 당기순이익 포함, 부모 입력 비용 수정 전 이하, 프롬프트 담당 일치
- [ ] SC-7: 백엔드·프론트 회귀 신규 실패 0

### 4.2 Quality Criteria

- [ ] TDD, 변경 파일 lint 신규 경고 0, 프론트 tsc 통과
- [ ] 요약 호출 INTERNAL_LLM_TAG 계약 테스트

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 요약이 수치를 바꾸거나 빠뜨림 | High | Medium | 보존 지침 + 수치 대조(원문에 없는 수치면 폐기·대체). 빠뜨림은 대조로 못 잡음 → 실측에서 핵심 수치(당기순이익) 확인 |
| 요약 호출이 채팅 스트림에 노출 | High | Medium | INTERNAL_LLM_TAG 필수(기존 규약·계약 테스트) |
| 요약 지연으로 실행 시간 증가 | Medium | Medium | 상한 초과 때만 + 30초 타임아웃 + 대체 |
| 참고자료 확대(4,000→12,000)로 하위 호출 비용 증가 | Medium | High | 설정 키로 조정 가능, 실측으로 전체 비용 비교 |
| 숫자 대조 오탐(단위·표기 차이 "1,234"↔"1234") | Medium | Medium | 정규화(쉼표 제거) 후 대조, 오탐 시 결정적 대체라 안전 쪽 |
| Fix 탭 계약 변경 | Low | Low | 선택 필드, 프론트·백 동시 PR, api-contract-sync |
| 프롬프트 생성 LLM 이 지시를 어기고 없는 담당을 씀 | Medium | Low | 실측 확인, 필요 시 결정적 후처리는 Design 에서 결정 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `domain/agent_builder/sub_agent_context_policy.py` | Domain | 참고자료 구성에 EvidenceBudgetPolicy 사용, 상한 주입 |
| `application/agent_builder/sub_agent_context.py`·`sub_agent_result.py`·`workflow_compiler.py` | Application | 상한 설정 전달, 하위 결과 요약·대조·대체 |
| `application/prompt_composer`·`agent_create_pipeline/use_case.py` | Application | 실제 역할 계획을 생성 입력으로 |
| `application/agent_composer/schemas.py`·`composer.py` | Application | `ComposeCurrentConfig` 에 하위 구성 |
| `api` 스키마·`idt_front` 타입·서비스·`FixAgentPanel.tsx` | API/Front | 하위 구성 전달 |
| `config.py`·`main.py` | Config/DI | 설정 키 2개(참고자료·결과 상한) + 요약 타임아웃, 배선 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| SubAgentContextPolicy | 하위 입력 | `TaskWithOriginStrategy.build` | 상한 이하 동일, 초과 시 앞·뒤 보존 |
| collect_sub_agent_answer | 부모 반환 | `_wrap_sub_agent` | 상한 이하 동일 |
| ComposePrompt | 위저드 프롬프트 | `agent_create_pipeline._run_prompt` | 입력 추가 |
| ComposeAgentUseCase | Fix 탭 | `POST /api/v1/agents/compose` | 선택 필드 추가 |

### 6.3 Verification

- [ ] 기존 테스트(`test_sub_agent_context_policy.py`, `test_sub_agent_result.py`, `test_workflow_compiler_sub_agent.py`, `test_roles.py`, prompt_composer·agent_composer) 통과 또는 의도된 기대값 변경만
- [ ] 권한·마이그레이션 변경 없음

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise(기존 구조).

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 참고자료 절단 | 앞부분 / 근거 예산 | 근거 예산 12,000 | 사용자 결정, 기존 정책 재사용 |
| 하위 결과 | 원문 / 결정적 상한 / LLM 요약 | 상한 초과 시 LLM 요약 + 수치 대조 + 결정적 대체 | 사용자 결정 |
| 요약 모델 | 고정 / 보조 LLM 공급자 | 보조 LLM 공급자(`UtilityLLMResolver`) | 관리자 설정·PII 경계 일치 |
| 담당 불일치 | 후처리 / 생성 입력 | 생성 입력에 실제 목록(Design 에서 후처리 필요성 판단) | 원인 직접 해소 |
| Fix 탭 | 백엔드만 / 풀스택 | 풀스택 | 사용자 결정 |

---

## 8. Convention Prerequisites

- 루트·`idt/`·`idt_front/` CLAUDE.md, TDD, API 계약 동기화(`/api-contract-sync`), 프론트 상수 export 규칙
- 내부 LLM 호출은 INTERNAL_LLM_TAG(기존 계약 테스트)
- 마이그레이션 없음, 환경 변수 추가는 config 기본값으로(.env 변경 불필요)

---

## 9. Next Steps

1. [ ] `/pdca design sub-agent-handoff-quality`
2. [ ] Do → Check(E2E ③ 전·후 실측)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-10 | 초안: 코드 확인 결과, 사용자 결정(C-1 근거 예산 12,000, C-2 상한 초과 시 LLM 요약+수치 대조+결정적 대체, B 위저드+Fix 탭, E2E ③ 전·후 실측) | 배상규 |
