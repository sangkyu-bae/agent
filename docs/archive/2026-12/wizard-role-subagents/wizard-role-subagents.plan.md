# wizard-role-subagents Planning Document

> **Summary**: 자연어 에이전트 생성 위저드가 "담당을 나눠 달라"는 요청을 하위 에이전트(서브에이전트)로 만든다. 도구 추천 뒤 "역할 분담" 단계를 추가하고, 스튜디오 저장 한 번에 하위 에이전트들과 부모를 같은 트랜잭션으로 만든다.
>
> **Project**: sangplusbot (idt 백엔드 + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | "공시·재무 / 시세 / 보고서 세 담당으로 나눠줘"라고 요청해도 위저드는 서브에이전트를 0개 만든다. 역할은 시스템 프롬프트 문장으로만 남고, Fix 탭도 계획에는 "서브에이전트로 나눈다"고 쓰면서 실제 초안엔 없다. 서브에이전트는 기존 에이전트를 참조하는 구조라, 사용자가 하위 에이전트를 하나씩 먼저 만들어야만 구성할 수 있다. |
| **Solution** | 위저드 도구 단계 뒤에 "역할 분담" 단계를 둔다. LLM 1회가 담당(최대 3)별 이름·역할·도구·짧은 지침을 계획하고, 결과물 도구(문서·엑셀 등)는 부모에 남긴다. 스튜디오 저장 요청에 "새로 만들 하위 에이전트" 초안을 실어 보내면, 생성 UseCase가 같은 세션에서 하위 에이전트를 먼저 저장하고 부모가 참조한다. |
| **Function/UX Effect** | 담당을 명시하면 위저드에 역할 카드가 나오고, 스튜디오 서브에이전트 섹션에 "저장 시 생성" 항목으로 보인다. 저장 한 번으로 하위 에이전트와 부모가 함께 만들어진다. 명시하지 않은 단순 요청은 지금과 똑같고, 도구가 많고 단계가 뚜렷하면 "역할로 나눌까요?"라고 제안만 한다. |
| **Core Value** | 사람이 일을 나누듯 에이전트도 담당별로 나눠 만들 수 있다 — 서브에이전트(multi-agent-composition)를 자연어 생성에서 바로 쓴다. nl-agent-composer 가 N4 로 미뤄 둔 "서브에이전트 조합" 후속. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 담당을 나눠 달라는 요청이 서브에이전트로 만들어지지 않아 요청대로의 에이전트가 나오지 않음 |
| **WHO** | P2 에이전트 소유자(위저드로 복잡한 업무 에이전트를 만드는 사람) |
| **RISK** | ① 하위 에이전트 일부만 저장되고 부모 실패(고아) ② 역할 계획이 도구를 잘못 배분(입력 변환 도구 누락 등) ③ 명시 없는 단순 요청까지 쪼개 예측성 저하 ④ 하위 에이전트 실행으로 실행 비용·지연 증가 ⑤ 서브에이전트 정책(최대 3·순환·깊이·권한) 우회 |
| **SUCCESS** | 삼성전자 요청에서 역할 카드(하위 2 + 부모 보고서) → 저장 1회로 하위 2개·부모 생성·참조, 실패 시 전부 롤백, 실행 시 부모가 하위에 위임해 보고서에 재무·시세 수치, 단순 요청 결과 불변, 회귀 0 |
| **SCOPE** | 위저드 파이프라인 "역할" 단계(백엔드) + 생성 요청의 새 하위 에이전트 초안 필드·같은 트랜잭션 생성 + 위저드 역할 카드·스튜디오 서브에이전트 섹션 초안 표시(프론트). Fix 탭·사이드바 묶음 표시·문서 유형 자동 등록(P1-3)·도구 누락(P1-4)은 제외 |

---

## 1. Overview

### 1.1 Purpose

위저드에서 담당 분담 요청을 서브에이전트 구성으로 만들고, 스튜디오 저장 한 번으로 하위 에이전트와 부모를 함께 생성한다.

### 1.2 Background (확인한 사실, master `7477f268`)

- 발견: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` P1-2. 요청 "① 공시·재무 담당 ② 시세 담당 ③ 보고서 담당으로 나눠줘" → 서브에이전트 0개, Fix 탭 재요청도 계획만 "서브에이전트로 나누고"이고 초안 workers 에 sub_agent 없음.
- 서브에이전트 구조(multi-agent-composition, 2026-05): `WorkerDefinition(worker_type="sub_agent", ref_agent_id=…)` — **이미 존재하는 에이전트를 참조**. `AgentBuilderPolicy.MAX_SUB_AGENTS = 3`, `MAX_WORKERS_TOTAL = 10`, `CircularReferencePolicy`·`NestingDepthPolicy`·`VisibilityPolicy`(본인·전체공개·부서공개) 검증은 `SubAgentWorkerBuilder` 가 수행.
- 생성 요청 `CreateAgentRequest.sub_agent_configs: list[SubAgentConfigRequest(ref_agent_id, description)]` — 참조만 받는다. 저장은 `CreateAgentUseCase` 의 `repository.save` 1회, 세션은 요청 단위 `get_session`(같은 트랜잭션).
- 위저드 파이프라인(`application/agent_create_pipeline/use_case.py`): intent → tools → prompt → (스튜디오 저장 시) create → bind. 서브에이전트 개념 없음.
- 프론트: 위저드 결과 `WizardResult`(systemPrompt·toolIds·kbId·documentExtractorDraft) → `wizardResultToForm` → 스튜디오 폼 → 저장 시 `POST /agents`. 스튜디오 서브에이전트 섹션(`SubAgentManagerModal`)은 기존 에이전트를 고르는 방식만 있다.
- 선례: wizard-template-request 는 위저드가 확정한 "추출기 드래프트"를 `WizardResult` → 폼 → 생성 요청 `document_template` 으로 실어 같은 생성 경로에서 저장한다. 이번도 같은 패턴을 따른다.
- nl-agent-composer Plan N4: "서브에이전트·스킬 조합(초안 범위는 도구만). 후속 확장 여지만 응답 스키마에 남긴다" — 이번이 그 후속(단, 입구는 위저드).

### 1.3 Related Documents

- 발견 보고: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md`
- 선행: `idt/docs/archive/2026-05/multi-agent-composition/`, `docs/archive/2026-06/agent-subagent-management/`, `idt/docs/archive/2026-07/nl-agent-composer/`, wizard-template-request(2026-11)
- 위키: `docs/wiki/backend/patterns/supervisor-graph-contracts.md`(서브에이전트 입력 = 원 질문 + 참고 자료 4,000자 + 현재 작업)

---

## 2. Scope

### 2.1 In Scope

- [ ] FR-01 위저드 파이프라인에 "역할 분담" 단계(도구 확정 뒤, 프롬프트 생성 전)
- [ ] FR-02 분할 판단: 사용자 요청에 담당·역할 분담이 명시되면 역할 계획, 명시가 없어도 도구 수·단계가 기준 이상이면 "역할로 나눌까요?" 제안 카드(선택은 사용자), 그 외엔 단계 생략
- [ ] FR-03 역할 계획 LLM 1회(구조화 출력): 담당별 이름·역할 설명·배정 도구·짧은 지침. 하위 최대 3개, 결과물 도구(문서생성기·문서추출기·엑셀·발표자료·이미지)는 부모에 남김, 배정 도구는 확정 도구 목록 안에서만
- [ ] FR-04 사용자가 4개 이상 담당을 요청하면 3개 이하로 합친 계획과 합친 이유를 함께 보여 준다
- [ ] FR-05 부모 프롬프트 생성에 역할 정보 전달(어떤 담당에 무엇을 맡기는지)
- [ ] FR-06 위저드 역할 카드: 담당별 이름·역할·도구 표시, 담당 제거·"나누지 않기" 가능 → 확정 결과를 `WizardResult` 로 스튜디오에 전달
- [ ] FR-07 스튜디오 서브에이전트 섹션에 "저장 시 생성" 초안 표시·제거(세부 수정은 저장 후 각 에이전트 편집에서)
- [ ] FR-08 생성 요청에 새 하위 에이전트 초안 필드 추가 → 생성 UseCase 가 같은 세션에서 하위 에이전트를 먼저 저장하고 부모가 참조. 하나라도 실패하면 전부 롤백
- [ ] FR-09 하위 에이전트: 소유자 = 부모 소유자, 비공개, 이름 `"{부모 이름} · {담당 이름}"`, 모델 = 부모와 같음. 기존 서브에이전트 정책(최대 3·총 워커 10·순환·깊이·도구 권한) 그대로 적용
- [ ] FR-10 로그·실행 관측: 역할 단계 결과(담당 수·도구 배분·생략 사유)를 파이프라인 단계 기록에 남긴다
- [ ] FR-11 API 계약 동기화: 백엔드 스키마 변경 시 프론트 타입·서비스 동시 수정(`/api-contract-sync`)

### 2.2 Out of Scope

- Fix 탭(composer) 서브에이전트 생성 — 같은 계획 모듈 재사용 후보(후속)
- 사이드바에서 하위 에이전트를 부모 아래 묶어 보이기(관계 컬럼·마이그레이션 필요)
- 저장 전 하위 에이전트 이름·지침·도구 편집
- 문서생성기 문서 유형 자동 등록(P1-3), 입력 변환 도구 누락 보정(P1-4) — 별도 사이클
- 부모 삭제 시 하위 에이전트 함께 삭제
- 기존 에이전트 재사용 매칭

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 위저드 "역할 분담" 단계 | High | Pending |
| FR-02 | 명시 요청 → 계획 / 기준 이상 → 제안 / 그 외 생략 | High | Pending |
| FR-03 | 역할 계획 LLM 1회(이름·역할·도구·지침), 결과물 도구 부모 유지, 확정 도구 안에서만 | High | Pending |
| FR-04 | 4개 이상 요청 시 3개 이하로 합치고 이유 표시 | Medium | Pending |
| FR-05 | 부모 프롬프트에 역할 정보 반영 | High | Pending |
| FR-06 | 위저드 역할 카드(확인·제거·나누지 않기) | High | Pending |
| FR-07 | 스튜디오 "저장 시 생성" 초안 표시·제거 | High | Pending |
| FR-08 | 생성 요청 새 하위 초안 필드, 같은 트랜잭션 생성·전부 롤백 | High | Pending |
| FR-09 | 하위 에이전트 소유·공개·이름·모델 규칙, 기존 정책 적용 | High | Pending |
| FR-10 | 역할 단계 기록 | Medium | Pending |
| FR-11 | API 계약 동기화 | High | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 위저드 LLM 호출 +1회(역할 계획)는 분할·제안 시에만, 생략 시 0 | 파이프라인 단계 기록·`ai_llm_call` |
| 일관성 | 생성은 한 트랜잭션 — 부분 저장 없음 | 실패 주입 테스트 |
| 예측성 | 명시 없는 단순 요청은 결과 불변 | ① 규정 상담 요청 재실행 비교 |
| 레이어 | 분할 판단·계획 검증 규칙은 domain, LLM 호출은 infrastructure 어댑터 | 경계 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1 삼성전자 요청(③과 같은 문장): 위저드 역할 카드에 하위 2개(공시·재무 / 시세) + 부모(보고서·결과물 도구), 각 하위 도구가 역할과 맞음(공시·재무 = DART 계열, 시세 = KIS 계열)
- [ ] SC-2 스튜디오 저장 1회로 하위 2개 + 부모 생성, 부모가 하위 2개를 서브에이전트로 참조. 하위 생성 중 실패를 주입하면 에이전트가 하나도 남지 않음
- [ ] SC-3 저장된 부모 실행(문서 유형은 수동 설정 — P1-3 범위 밖): 부모가 두 하위에 위임하고, 보고서에 재무·시세 수치가 들어감
- [ ] SC-4 명시 없는 단순 요청(① 여신 규정 상담): 역할 단계 생략, 결과(도구·프롬프트) 기존과 동일
- [ ] SC-5 제안 카드: "담당" 언급 없이 ③과 같은 도구 구성(결과물 제외 도구 3개 이상·출처 2곳 이상)이 되는 요청에 "역할로 나눌까요?" 표시, "나누지 않기" 선택 시 기존 결과와 동일. ①②④는 제안 없음(v0.2: Design 기준 반영)
- [ ] SC-6 4개 담당 요청 → 3개 이하로 합친 계획 + 이유 표시
- [ ] SC-7 백엔드·프론트 회귀 신규 실패 0, 역할 단계 생략 시 위저드 LLM 호출 수 불변

### 4.2 Quality Criteria

- [ ] domain 분할 판단·계획 검증 단위 테스트(최대 3·결과물 도구 부모 유지·확정 도구 밖 배정 거부·빈 담당·중복 도구)
- [ ] 생성 UseCase 트랜잭션 테스트(하위 저장 후 부모 실패 → 롤백)
- [ ] 프론트: 역할 카드·스튜디오 초안 섹션 컴포넌트 테스트(MSW), 계약 타입 일치

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 하위 일부만 저장되고 부모 실패 | High | Medium | 같은 요청 세션에서 생성, 예외 시 롤백. SC-2 실패 주입 테스트 |
| 역할 계획이 도구를 잘못 배분 | High | Medium | 확정 도구 안에서만 배정(domain 검증), 카드에서 사용자가 확인·제거. P1-4(입력 변환 도구)는 별도 사이클 |
| 단순 요청까지 쪼갬 | Medium | Medium | 명시 요청만 자동 계획, 나머지는 제안만(사용자 선택). SC-4·5 |
| 하위 실행으로 비용·지연 증가 | Medium | High | SC-3 실런에서 비용·시간 기록(토큰+달러), 기준선(단일 에이전트 $0.58)과 비교 |
| 서브에이전트 정책 우회 | High | Low | 새 하위도 기존 `SubAgentWorkerBuilder` 검증 경로를 그대로 탄다 |
| 하위 에이전트가 사이드바를 어지럽힘 | Low | High | 이름에 부모 이름 접두. 묶어 보이기는 후속 |
| 서브에이전트 참고 자료 4,000자 상한 | Medium | Medium | 하위 결과는 부모 근거로 모이고 생성기는 #242 할당 정책 적용. 실런으로 확인 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| 위저드 파이프라인 | application + domain | "역할" 단계·분할 판단·계획 검증 추가 |
| 역할 계획 어댑터(신규) | infrastructure | LLM 1회 구조화 출력 |
| `CreateAgentRequest` | API schema | 새 하위 에이전트 초안 필드 추가(선택) |
| `CreateAgentUseCase` | application | 하위 먼저 저장 → 참조 워커 구성 |
| 파이프라인 API 응답 | API schema | 역할 단계 결과(계획·제안 여부) 추가 |
| 위저드 화면·스튜디오 폼 | 프론트 | 역할 카드, `WizardResult`·폼 필드, 서브에이전트 섹션 초안 표시 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `CreateAgentRequest` | CREATE | `POST /api/v1/agents`(스튜디오 저장), 위저드 파이프라인 `_run_create` | 새 필드 선택값 — 미전송 시 기존과 동일 |
| `CreateAgentUseCase` | CREATE | 스튜디오 저장, 파이프라인, 포크·템플릿 경로(확인 필요) | 새 필드 없으면 분기 미진입 |
| 파이프라인 응답 | READ | 위저드(`AgentCreateEntryPage`), SSE 스트림 | 필드 추가(additive) |
| `WizardResult` / 폼 | READ | `wizardResultToForm`, `AgentBuilderPage` 저장 | 선택 필드 추가 |
| 서브에이전트 섹션 | READ | `LeftConfigPanel`·`SubAgentManagerModal` | 초안 항목 표시 추가 |

### 6.3 Verification

- [ ] 새 필드 미전송 시 생성·파이프라인 결과가 기존과 같음(회귀 테스트)
- [ ] 포크·템플릿 등 `CreateAgentUseCase` 다른 호출자 영향 없음 확인

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Selected |
|-------|:--------:|
| Enterprise (Thin DDD, 풀스택) | ☑ |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 입구 | 위저드 / Fix 탭 / 둘 다 | 위저드 | 새 에이전트 기본 경로(사용자 선택) |
| 하위 마련 | 새로 생성 / 기존 우선 재사용 / 기존만 | 새로 생성 후 참조 | 요청대로 완성(사용자 선택) |
| 분할 시점 | 명시+제안 / 명시만 / 자동 | 명시 요청 + 제안 | 보수적·예측 가능(사용자 선택) |
| 결과물 도구 | 부모 / 하위 | 부모 | 하위 결과가 부모 근거로 모이고 파일 링크가 최종 답변에 바로 나옴(사용자 선택) |
| 하위 지침 | 계획 LLM 1회 / 담당별 생성 | 계획 LLM 1회 | 호출 +1회(사용자 선택) |
| 저장 전 편집 | 확인·제거 / 전체 편집 | 확인·제거 | UI 범위 최소(사용자 선택) |
| 목록 표시 | 일반과 같게 / 묶음 | 일반과 같게 | 마이그레이션 없음(사용자 선택) |
| 저장 방식 | 프론트 순차 호출 / 백엔드 한 트랜잭션 | 백엔드 한 트랜잭션 | 고아 에이전트 방지, wizard-template-request 선례 |

### 7.3 Layer Placement (Design에서 확정)

```
domain/agent_create_pipeline/   ← 분할 판단·계획 검증 정책
application/agent_create_pipeline/use_case.py  ← "역할" 단계
infrastructure/...               ← 역할 계획 LLM 어댑터
application/agent_builder/create_agent_use_case.py  ← 새 하위 먼저 저장
idt_front: AgentCreateEntryPage(역할 카드), store/utils(WizardResult·폼), LeftConfigPanel(초안 표시), types/services
```

---

## 8. Convention Prerequisites

- TDD(백엔드 pytest, 프론트 Vitest+RTL+MSW), `/fullstack-feature` 순서, `/api-contract-sync`
- 프론트: 컴포넌트 파일 런타임 상수 export 금지(`as const` 는 `src/types/*.ts`), MSW `formData()` 금지, 회귀는 `--no-file-parallelism`, prettier 금지
- 백엔드: 내부 LLM 호출 태그 규약(INTERNAL_LLM_TAG), ruff 는 파일 목록으로만
- 작업 공간: worktree `../wt/wizard-role-subagents`(백엔드·프론트, `node_modules` junction)
- 마이그레이션 없음(예정) — Design 에서 재확인

---

## 9. Next Steps

1. [ ] `/pdca design wizard-role-subagents` — 역할 계획 스키마·프롬프트, 분할 판단 기준(제안 임계값), 파이프라인 단계·HITL 왕복, 생성 요청 필드·트랜잭션, 프론트 카드·폼 흐름
2. [ ] 구현(TDD) → 삼성전자 실런(SC-3)·화면 확인
3. [ ] Check

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 초안 — 사용자 결정 7건(위저드·새로 생성·명시+제안·결과물 부모·계획 1회·확인/제거·일반 표시) | 배상규 |
| 0.2 | 2026-12-05 | Design 결정 반영 — 제안 기준(결과물 제외 도구 3↑ + 출처 2↑)으로 SC-5 예시를 ②→ "담당" 없는 ③ 로 교체 | 배상규 |
