# builder-doc-type-guard Planning Document

> **Summary**: 문서생성기를 고른 에이전트가 문서 유형 없이 만들어지지 않게 한다 — 위저드에서 요청으로 섹션 초안을 만들고, 문서 유형 없는 문서생성기는 저장 단계에서 막으며, Fix 탭이 문서생성기를 지우는 문제를 고친다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft (v0.3)
> **Base**: master `161edd81` (worktree 구현 진행 중) — 머지 전 최신 master(`d3a7e31` 이상) 병합 필요
> **출처**: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` P1-3 + P1-4 일부(Fix 탭 문서생성기 제거)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드가 `document_generator`를 골라도 문서 유형(섹션 아웃라인)을 만드는 단계가 없다. 스튜디오는 "⚠ 문서 유형 미등록" 배지만 보여 주고 화면·서버 모두 저장을 허용하므로, 실행하면 `workflow_compiler.py:2506`에서 "등록된 문서 유형이 없습니다"로 반드시 끝난다. Fix 탭에 재요청하면 문서생성기가 "후보에 없는 도구 제외"로 빠지고, 프롬프트에는 문서생성기 지침이 그대로 남는다. |
| **Solution** | 위저드 "참고할 문서" 단계에 문서 유형 카드를 추가한다. LLM을 한 번 호출해 사용자 요청에서 섹션 제목·작성 지침·출력 형식을 뽑아 초안으로 채우고, 사용자가 고친 뒤 확정한다. 스튜디오와 서버는 문서 유형 없는 문서생성기의 저장을 막는다(기존 미등록 에이전트의 다른 항목 수정은 허용). Fix 탭은 내부 도구 표기를 맞춰 문서생성기가 빠지지 않게 한다. |
| **Function/UX Effect** | "보고서를 Word로" 같은 요청이면 위저드에서 섹션 초안이 보이고, 스튜디오로 넘어가면 배지가 "✓ 섹션 N · DOCX"로 바로 뜬다. 문서 유형을 비운 채 저장하면 이유와 함께 막힌다. Fix 탭에서 다른 내용을 고쳐도 문서생성기와 문서 유형이 유지된다. |
| **Core Value** | 저장은 되지만 실행하면 반드시 실패하는 에이전트를 만들 수 없게 한다. 자연어로 만든 보고서 에이전트가 사람이 손대지 않아도 처음 실행부터 문서를 만든다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 문서생성기는 문서 유형 없이는 실행되지 않는데 위저드·스튜디오·서버 어디에서도 이를 만들거나 막지 않는다. E2E ③에서 확인된 "저장하면 반드시 실패" 경로 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 보고서 에이전트를 만드는 사람) |
| **RISK** | 서버 차단이 기존에 문서 유형 없이 저장된 에이전트의 다른 수정까지 막음 / 초안 LLM 실패 시 위저드 진행이 막힘 / 같은 위저드를 고치는 wizard-role-subagents 와 충돌 |
| **SUCCESS** | E2E ③ 요청으로 위저드→저장 시 문서 유형이 함께 저장되고 실행 첫 회에 docx 생성 / 문서 유형 없는 신규 저장은 화면·서버 모두 거부 / 기존 미등록 에이전트의 이름 수정은 통과 / Fix 탭 재요청 후 문서생성기 유지 |
| **SCOPE** | 백엔드: 초안 생성(LLM 1회)·저장 검증(create/update)·composer 도구 id 정규화 / 프론트: 위저드 문서 유형 카드·스튜디오 저장 차단 |

---

## 1. Overview

### 1.1 Purpose

문서생성기(`document_generator`)를 쓰는 에이전트가 문서 유형 없이 저장되지 않게 하고, 위저드에서는 사용자 요청으로 문서 유형 초안을 바로 만들어 준다.

### 1.2 Background

- 문서생성기는 `tool_config.type_id`가 가리키는 `document_generation_type`(이름·섹션·출력 형식)을 읽어 문서를 쓴다. 없으면 컴파일된 노드가 안내 문구만 돌려준다(`workflow_compiler.py:2504-2510`).
- 위저드(`AgentCreateEntryPage`) "참고할 문서" 단계에는 문서추출기용 양식 카드(`form_template`, wizard-template-request)만 있다. 서버는 `PipelinePolicy.document_requests_for`로 추출기가 확정 목록에 있을 때만 문서 요청을 만든다.
- 스튜디오는 `GeneratorSummaryBadge`로 "⚠ 문서 유형 미등록"만 표시한다(`LeftConfigPanel.tsx:929`). 저장 차단은 이미지 생성 모델(`validateImageGenerationDraft`)에만 있다.
- 서버 `CreateAgentUseCase`/`UpdateAgentUseCase`는 `document_generation_type`이 `None`이면 문서 유형 없이 저장한다.
- Fix 탭(`FixAgentPanel`)은 `current_config.tool_ids`에 폼 값(카탈로그 표기 `internal:document_generator`)을 보낸다. composer 후보는 내부 도구를 접두사 없이(`document_generator`) 나열하므로, LLM이 현재 설정의 표기를 그대로 돌려주면 `ComposePolicy.drop_unknown_tools`가 지운다(가설 H1 — Design 에서 재현으로 확정).

### 1.3 Related Documents

- E2E 보고서: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` (P1-3, P1-4)
- 문서생성기 원설계: doc-generator (archive), document-theme (archive)
- 위저드 양식 카드: wizard-template-request (archive) — 이번 카드의 동형 기준
- 같은 위저드를 고치는 다음 사이클: `docs/01-plan/features/wizard-role-subagents.plan.md` (이 사이클 머지 후 Design)

---

## 2. Scope

### 2.1 In Scope

- [ ] 위저드 문서 단계: 확정 도구에 `document_generator`가 있으면 문서 유형 카드 표시
- [ ] 문서 유형 초안 생성: LLM 1회로 요청에서 섹션(제목·작성 지침)·이름·출력 형식(pdf/docx) 추출, 실패·빈 결과면 빈 카드 + 직접 입력 안내
- [ ] 카드에서 섹션 추가·삭제·수정·출력 형식 변경 후 확정 → 스튜디오 폼 `documentGeneratorDraft`로 전달
- [ ] 스튜디오 저장 차단: `document_generator`가 도구에 있고 섹션이 0개면 저장 막고 이유 표시(생성·수정 공통, 단 수정은 아래 예외 규칙과 일치)
- [ ] 서버 저장 검증: 생성 시 문서생성기 워커가 있는데 `document_generation_type`이 없으면 422. 수정 시 문서생성기를 **새로 붙이면서** 문서 유형이 없으면 422. 이미 문서생성기가 있던 에이전트(문서 유형 유무 무관)의 다른 수정은 통과
- [ ] Fix 탭: 문서생성기가 "후보에 없는 도구"로 빠지지 않도록 현재 설정·LLM 출력의 내부 도구 id 표기를 후보 표기로 맞춤(원인 확정 후)
- [ ] 단위 테스트(백엔드 pytest, 프론트 Vitest+MSW) + 로컬 화면 실런 1회(E2E ③ 요청)

### 2.2 Out of Scope

- 문서추출기("⚠ 양식 미등록")·발표자료생성기("⚠ 양식 미선택") 저장 차단 — 이월 후보로 기록
- P1-4 나머지: `find_corp`·`get_financials`·`get_price_history` 누락, "종목명으로 조회" 잘못된 인자 안내, Fix 탭이 `compute_indicators`를 말없이 빼는 문제
- P1-2 서브에이전트 역할 분담(wizard-role-subagents)
- 문서 유형 초안에 테마 자동 선택(카드는 테마 없음, 스튜디오에서 기존 방식으로 연결)
- 기존에 문서 유형 없이 저장된 로컬 에이전트 데이터 정리(마이그레이션 없음)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 위저드 문서 단계는 확정 도구 목록에 `document_generator`가 있을 때만 문서 유형 카드를 보인다. 도구 단계에서 빼면 카드도 사라진다(확정 목록의 함수) | High | Done |
| FR-02 | 카드가 열리면 사용자 요청(위저드 설명 + 의도 슬롯)으로 LLM을 1회 호출해 이름·섹션(최대 10, 제목 ≤100자, 지침 ≤500자)·출력 형식 초안을 만든다. 출력은 도메인 정책(`SectionPolicy`·`GenerationTypePolicy`)을 통과하도록 서버가 자르고 정리한다 | High | Done |
| FR-03 | 출력 형식은 요청에 "Word/워드/docx"면 docx, "PDF"면 pdf, 언급 없으면 docx | Medium | Done |
| FR-04 | LLM 실패·시간 초과·섹션 0개면 빈 카드와 "섹션을 직접 입력하세요" 안내를 보이고 위저드 진행은 막지 않는다 | High | Done |
| FR-05 | 카드에서 섹션 추가·삭제·순서·내용 수정과 출력 형식 변경이 가능하고, [확정]한 초안만 스튜디오로 넘긴다. 확정하지 않고 넘어가면 스튜디오에서 미등록 상태로 보인다 | High | Done |
| FR-06 | 스튜디오 저장 시 도구에 `document_generator`가 있고 문서 유형 섹션이 0개면 저장을 막고 "문서생성기: 문서 유형 섹션을 1개 이상 등록하세요"를 표시한다. 수정 화면에서는 FR-08 예외와 같은 조건(처음부터 문서생성기가 있던 에이전트)이면 막지 않는다 | High | Done |
| FR-07 | 서버 생성: 문서생성기 워커가 있고 `document_generation_type`이 없으면 422(새 에러 코드 `GENERATION_TYPE_REQUIRED`)로 거부하고 아무것도 저장하지 않는다 | High | Done |
| FR-08 | 서버 수정: 요청 도구에 문서생성기가 있고, 기존 에이전트에는 문서생성기가 없었고, `document_generation_type`이 없으면 422. 기존에 문서생성기가 있던 에이전트는 문서 유형이 없어도 다른 수정을 허용한다 | High | Done |
| FR-09 | Fix 탭 재요청 후에도 현재 설정의 문서생성기 워커가 유지된다(현재 설정에 있는 내부 도구가 표기 차이로 지워지지 않음). 원인 확정 결과가 H1 과 다르면 Design 에서 범위를 다시 정한다 | High | Done |
| FR-10 | Fix 탭 결과를 적용해도 폼의 `documentGeneratorDraft`가 유지된다(문서생성기가 남아 있는 한) | Medium | Done |
| FR-11 | 논스톱 생성(파이프라인 CREATE)에서 문서생성기가 골라지면 같은 초안 UseCase 로 문서 유형을 채워 저장한다. 초안이 실패(degraded·0섹션)하면 저장 전에 422 (Analysis G-1, Act-1 추가) | High | Done |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 초안 생성은 카드당 LLM 1회, 내부 호출 태그(`INTERNAL_LLM_TAG`) 부착 | 단위 테스트 + 로그 |
| 지연 | 초안 생성 p50 10초 이내, 화면은 로딩 중에도 직접 입력 가능 | 로컬 실런 측정 |
| 호환 | 기존 위저드(문서생성기 없음) 화면·요청은 그대로, 기존 API 필드 추가만 | 기존 테스트 회귀 0 |
| 보안 | 초안 생성 엔드포인트는 기존 위저드와 같은 인증·권한 | 라우터 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: E2E ③ 요청("종목명 → 공시·재무 / 시세 / 보고서 세 담당, Word 보고서")으로 위저드를 진행하면 문서 유형 카드에 섹션 초안 3개 이상·DOCX가 채워진다
- [ ] SC-2: 카드를 확정하고 저장하면 `document_generation_type`이 함께 저장되고, 채팅 첫 실행에서 "등록된 문서 유형이 없습니다" 없이 docx가 생성된다
- [ ] SC-3: 초안 LLM 실패(테스트 스텁)면 빈 카드+안내가 보이고 위저드는 다음 단계로 진행된다
- [ ] SC-4: 스튜디오에서 문서생성기를 붙이고 섹션 0개로 저장하면 화면에서 막히고, API를 직접 호출해도 422 이다(생성·신규 부착 수정)
- [ ] SC-5: 기존에 문서 유형 없이 저장된 로컬 에이전트(`a0c8efc8` 류)의 이름 수정은 화면·서버 모두 통과한다
- [ ] SC-6: 문서생성기가 있는 에이전트에서 Fix 탭으로 프롬프트만 고쳐 달라고 하면 결과에 문서생성기가 남고 "후보에 없는 도구 제외"가 나오지 않는다
- [ ] SC-7: 문서생성기를 고르지 않은 위저드 흐름은 화면·요청이 기존과 같다(기존 테스트 회귀 0)

### 4.2 Quality Criteria

- [ ] 백엔드 신규·변경 테스트 통과, 전체 회귀 신규 실패 0(master 상시 실패 목록 제외)
- [ ] 프론트 신규·변경 테스트 통과, 린트 오류 증가 0, `vite build` 성공
- [ ] Gap 분석 Match Rate 90% 이상

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 서버 차단이 기존 미등록 에이전트의 수정을 막음 | High | Medium | FR-08 예외(기존에 문서생성기가 있던 에이전트는 통과) + SC-5 계약 테스트 |
| 웹훅·백그라운드 등 다른 생성 경로(포크·자동 포크·템플릿 복제)가 400 에 걸림 | High | Medium | Impact Analysis 6.2의 모든 `CreateAgentUseCase` 호출자 확인. 포크는 원본 문서 유형을 복사하는지 Design 에서 확인하고, 복사하지 않으면 검증을 호출자 opt-in 으로 둔다 |
| 초안 LLM 이 정책 위반(중복 제목·길이 초과) 출력 | Medium | High | 서버에서 자르기·중복 제거·상한 적용 후 반환, 그래도 0개면 빈 카드 |
| Fix 탭 원인이 H1 이 아님 | Medium | Medium | Design 초기에 로컬 재현(Fix 요청 1회 + composer 로그)으로 확정, 다르면 범위 재협의 |
| wizard-role-subagents 와 위저드 파일 충돌 | Medium | Low | 이 사이클을 먼저 머지하고 role-subagents 는 그 뒤 Design (사용자 결정) |
| 초안 지연으로 위저드가 느려짐 | Low | Medium | 카드 안에서만 로딩, 다른 버튼은 잠그지 않음(추출 중 잠금과 달리 진행 허용) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| 위저드 문서 요청 (`PipelinePolicy.document_requests_for`, `DocumentRequestKind`) | Domain / API Schema | `document_generator` 확정 시 새 kind(예: `generation_type`) 추가 |
| 문서 유형 초안 생성 | 신규 UseCase + 엔드포인트(또는 파이프라인 단계) | 요청 → 섹션 초안. 위치는 Design 에서 결정 |
| `CreateAgentUseCase` / `UpdateAgentUseCase` | Application | 문서생성기 문서 유형 필수 검증 추가 |
| `ComposeAgentUseCase` / `AgentComposer` | Application | 내부 도구 id 표기 정규화(FR-09) |
| `AgentCreateEntryPage` · `DocumentsStep` | Front Page | 문서 유형 카드 추가 |
| `AgentBuilderPage` 저장 핸들러 | Front Page | 문서생성기 저장 차단 |
| `types/agentPipeline.ts` · `types/documentGenerator.ts` · 서비스/훅 | Front Types | 새 kind·초안 응답 타입 |
| `wizardResultToForm` · `composeDraftToForm` | Front Util | 확정 초안 전달·Fix 적용 시 초안 유지 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `CreateAgentUseCase.execute` | CREATE | `agent_builder_router` POST /agents (스튜디오·위저드 저장) | 검증 대상 |
| `CreateAgentUseCase` | CREATE | `fork_agent_use_case`, `auto_fork_service`, `auto_agent_builder`(auto_build) | Needs verification — 문서생성기 포함 시 문서 유형 전달 여부 |
| `UpdateAgentUseCase.execute` | UPDATE | `agent_builder_router` PATCH /agents/{id} (스튜디오·?edit 진입) | FR-08 예외 필요 |
| `UpdateAgentUseCase._validate_visibility_scope` | UPDATE | kb-scope-publish-sync(#251, base 이후 머지) — KB 범위로 공개가 막히면 `KbScopeTooNarrowError`(409 구조화) | 같은 파일 변경 — 병합 충돌 가능, FR-08 검증은 공개 범위 검증과 독립으로 유지 |
| `agent_builder_router.update_agent` 예외 매핑 | UPDATE | #251 이 `KbScopeTooNarrowError` 매핑을 `ValueError` 앞에 추가 | 새 400 에러 코드 매핑을 넣을 때 순서 유지 |
| `PipelinePolicy.document_requests_for` | READ | `agent_create_pipeline/use_case.py:436,470` → `agent_pipeline_router.py:286` | 기존 `form_template` 무변경, kind 추가만 |
| `DocumentsStep` / `FormTemplateRequestCard` | READ | `AgentCreateEntryPage` | 추출기 카드 무변경 |
| `ComposePolicy.drop_unknown_tools` | READ | 위저드 외 compose(스튜디오 초안·Fix 탭) | 정규화 후 판정, 환각 id 제거는 유지 |
| `buildDocumentGenerationTypeRequest` | READ | `AgentBuilderPage` 생성·수정 | 무변경 |

### 6.3 Verification

- [ ] 6.2의 모든 생성 경로에서 문서생성기 포함 에이전트가 400 에 걸리지 않거나, 걸리는 것이 의도임을 확인
- [ ] 문서 유형 있는 기존 에이전트 수정·문서 유형 교체 경로 무회귀
- [ ] 추출기 양식 카드 흐름(wizard-template-request 테스트) 무회귀
- [ ] 최신 master 병합 후 `update_agent_use_case.py`·`agent_builder_router.py` 의 kb-scope-publish-sync 변경(공개 409 구조화)과 이번 검증이 함께 동작

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps with backend | ☐ |
| **Enterprise** | Strict layer separation, DI | Complex architectures | ☑ |

idt 는 domain / application / infrastructure / api 분리, idt_front 는 pages·components·hooks·services·types 구조를 따른다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 초안 생성 위치 | 파이프라인 단계에 포함 / 카드 전용 엔드포인트 | Design 에서 결정 | 위저드 도구 확정은 서버 호출이 없으므로(kb-quick-setup FR-11) 카드 전용 호출이 유력 |
| 초안 방식 | LLM 1회 / 고정 아웃라인 | LLM 1회 (사용자 결정) | 요청에 보고서 구성이 드러남 |
| 실패 시 | 빈 카드 / 기본 3섹션 | 빈 카드 + 안내 (사용자 결정) | 의미 없는 기본 섹션으로 저장되는 것 방지 |
| 차단 경로 | 화면 / 화면+서버 | 화면+서버, 기존 예외 (사용자 결정) | API 직접 호출·다른 클라이언트도 막되 기존 에이전트는 보호 |
| 대상 도구 | 문서생성기 / 생성 도구 3종 | 문서생성기만 (사용자 결정) | E2E 실패 경로만, 나머지 이월 |
| 출력 형식 | 추론 / docx 고정 | 요청에서 추론, 없으면 docx (사용자 결정) | |
| 테스트 | pytest / Vitest+RTL+MSW | 둘 다 TDD | CLAUDE.md 4-4 |

### 7.3 Clean Architecture Approach

```
idt/
  domain/document_generator/       ← 초안 정리 정책(자르기·중복 제거·형식 추론), 필수 검증 규칙
  domain/agent_create_pipeline/    ← DocumentRequestKind 추가
  application/...                  ← 초안 UseCase, create/update 검증 배선, composer 정규화
  infrastructure/...               ← 초안 LLM 어댑터 (내부 태그)
  api/routes/                      ← 엔드포인트 또는 파이프라인 응답 필드
idt_front/
  pages/AgentCreateEntryPage/components/  ← 문서 유형 카드
  pages/AgentBuilderPage/                 ← 저장 차단
  types/ services/ hooks/                 ← API 계약 동기화
```

---

## 8. Convention Prerequisites

- [x] `CLAUDE.md`(루트·idt·idt_front) 코딩 규칙
- [x] idt_front: 컴포넌트 파일 런타임 상수 export 금지, `as const`는 `src/types/*.ts`
- [x] idt_front: prettier 일괄 적용 금지, 린트는 master 와 비교
- [x] idt: ruff --fix 는 변경 파일 목록에만, 테스트는 `uv run python -m pytest`
- [x] 내부 LLM 호출은 `INTERNAL_LLM_TAG` 필수(계약 테스트)
- 환경 변수 추가 없음. DB 마이그레이션 없음(기존 `document_generation_type` 테이블 사용)

---

## 9. Next Steps

1. [x] Fix 탭 원인(H1) 로컬 재현으로 확정 (Design v0.1)
2. [x] `/pdca design builder-doc-type-guard` — C안 (Design v0.1)
3. [ ] worktree `wt/builder-doc-type-guard`에서 TDD 구현 — **진행 중(미커밋)**, 다음 `/pdca do` 에서 진행 상황 확인 후 최신 master 병합부터
4. [ ] 이 사이클 머지 후 wizard-role-subagents Design

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.3 | 2026-12-06 | Check 반영 — FR-02 섹션 상한 10, 400→422 정정, FR 상태 Done, FR-11(논스톱 초안 자동 채움) 추가 | 배상규 |
| 0.2 | 2026-12-06 | base 이후 master 변경 반영 — kb-scope-publish-sync(#251)의 `UpdateAgentUseCase`·라우터 변경을 영향 분석·검증에 추가, 진행 상태 갱신 | 배상규 |
| 0.1 | 2026-12-05 | 초안 — 범위(초안+저장 차단+Fix 탭 문서생성기 유지)·LLM 1회·빈 카드·화면+서버 차단(기존 예외)·문서생성기만·출력 형식 추론·이 사이클 먼저 | 배상규 |
