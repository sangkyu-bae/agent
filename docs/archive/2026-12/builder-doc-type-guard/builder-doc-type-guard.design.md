# builder-doc-type-guard Design Document

> **Summary**: 문서생성기는 문서 유형 없이 저장할 수 없게 하고, 위저드에서는 요청으로 섹션 초안을 만들어 주며, Fix 탭이 내부 도구를 지우지 않게 한다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft (v0.2)
> **Planning Doc**: [builder-doc-type-guard.plan.md](../../01-plan/features/builder-doc-type-guard.plan.md)
> **Base**: master `161edd81`
> **Architecture**: Option C — Pragmatic Balance (사용자 선택)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 문서생성기는 문서 유형 없이는 실행되지 않는데 위저드·스튜디오·서버 어디에서도 이를 만들거나 막지 않는다. E2E ③에서 확인된 "저장하면 반드시 실패" 경로 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오로 보고서 에이전트를 만드는 사람) |
| **RISK** | 서버 차단이 기존에 문서 유형 없이 저장된 에이전트의 다른 수정까지 막음 / 초안 LLM 실패 시 위저드 진행이 막힘 / 같은 위저드를 고치는 wizard-role-subagents 와 충돌 |
| **SUCCESS** | E2E ③ 요청으로 위저드→저장 시 문서 유형이 함께 저장되고 실행 첫 회에 docx 생성 / 문서 유형 없는 신규 저장은 화면·서버 모두 거부 / 기존 미등록 에이전트의 이름 수정은 통과 / Fix 탭 재요청 후 문서생성기 유지 |
| **SCOPE** | 백엔드: 초안 생성(LLM 1회)·저장 검증(create/update/파이프라인)·composer 도구 id 정규화 / 프론트: 위저드 문서 유형 카드·스튜디오 저장 차단 |

---

## 1. Overview

### 1.1 Design Goals

1. 문서생성기 워커가 있는 에이전트는 문서 유형과 **같은 요청**으로만 새로 생긴다 — 모든 생성 경로(스튜디오·위저드 파이프라인 CREATE·자동 생성).
2. 기존에 문서생성기가 있던 에이전트는 문서 유형이 없어도 다른 수정이 막히지 않는다.
3. 위저드에서 문서생성기를 고르면 요청 문장으로 섹션 초안이 채워진 카드가 나온다. LLM 이 실패해도 위저드는 멈추지 않는다.
4. Fix 탭이 현재 설정의 내부 도구를 표기 차이로 지우지 않는다.

### 1.2 Design Principles

- 판정 규칙은 도메인 한 곳(`GenerationTypeRequirementPolicy`)에 두고 create/update/파이프라인이 같은 함수를 부른다(gated_worker_validation 과 같은 형태).
- 초안 정리(자르기·중복 제거·출력 형식)는 순수 도메인 정책, LLM 호출은 UseCase 가 구조화 출력으로 1회.
- 카드 표시 여부는 화면의 확정 도구 목록으로 판단한다(도구 단계에서 넣고 빼면 바로 반영). 파이프라인 응답 계약은 바꾸지 않는다.
- 기존 API 는 필드 추가·엔드포인트 추가만 한다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: Minimal | B: Clean | **C: Pragmatic** |
|----------|:-:|:-:|:-:|
| 접근 | 기존 파일에 if문·엔드포인트 직접 | 포트·어댑터·전용 UseCase·파이프라인 문서 요청 종류 추가 | 도메인 정책 + UseCase(LLM 주입) + 작은 전용 라우터, 카드는 화면 판단 |
| 신규 파일 | 2 | 9 | 6 |
| 수정 파일 | 8 | 14 | 12 |
| 복잡도 | Low | High | Medium |
| 유지보수 | Low(규칙 흩어짐) | High | High |
| 위험 | 규칙 어긋남 | 파이프라인 계약 변경 | 계약 추가만 |

**Selected**: C — 판정 규칙은 한 곳에, 계약 변경은 추가만으로 끝난다.

### 2.1 Component Diagram

```
[위저드 DocumentsStep]
   └─ GenerationTypeRequestCard ──POST /api/v1/document-generator/outline-draft──▶ document_generator_router
          │ (selectedIds 에 internal:document_generator 있을 때만)                     └─ DraftGenerationOutlineUseCase
          │                                                                               ├─ LLM.with_structured_output(_OutlineOutput) ×1
          └─ 확정 draft → WizardResult.documentGeneratorDraft                              └─ OutlineDraftPolicy (domain, 정리·형식 추론)
                         → wizardResultToForm → 스튜디오 form.documentGeneratorDraft

[스튜디오 handleSave] ─ validateGeneratorDraftForSave (화면 차단) ─▶ POST/PATCH /api/v1/agents
                                                                      ├─ CreateAgentUseCase ─┐
                                                                      └─ UpdateAgentUseCase ─┼─ GenerationTypeRequirementPolicy (domain)
[파이프라인 CREATE] ─ PipelinePolicy.validate_generator_tools ─────────────────────────────────┘
[auto_agent_builder] ─ CreateAgentUseCase (같은 검증)

[Fix 탭] ─ compose(current_config.tool_ids=internal:…) ─▶ AgentComposer
             ├─ 설정 블록: ComposePolicy.to_candidate_tool_id 로 표기 변환
             └─ _sanitize_workers: 정규화 → drop_unknown_tools
```

### 2.2 Data Flow

1. 위저드 도구 확정 → 문서 단계. `selectedIds` 에 문서생성기가 있으면 카드가 마운트되고 초안이 없으면 1회 자동 호출.
2. 응답 `sections` 로 draft 채움(`degraded=true` 면 빈 draft + 안내). 사용자가 편집 → [확정].
3. [계속]/[건너뛰기] → 프롬프트 단계 → [스튜디오로]: 확정 draft 만 `WizardResult.documentGeneratorDraft` 로 전달.
4. 스튜디오 저장 → 화면 검증 → 서버 검증(정책) → 저장 시 `document_generation_type` 함께 저장(기존 바인딩 경로).

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| DraftGenerationOutlineUseCase | UtilityLLMProviderPort(관리자 설정 보조 모델 + PII 마스킹, 호출 시점마다 temperature 0으로 얻음), OutlineDraftPolicy, Logger | 초안 1회 생성 |
| GenerationTypeRequirementPolicy | (없음, 순수) | 저장 판정 |
| GenerationTypeRequestCard | useDraftGenerationOutline, DocumentGeneratorConfigPanel | 편집 UI 재사용 |

---

## 3. Data Model

DB 변경 없음. 기존 `document_generation_type`(V059) 사용, 마이그레이션 없음.

### 3.1 신규 값 객체 (domain)

```python
# src/domain/document_generator/outline.py
@dataclass(frozen=True)
class OutlineDraft:
    name: str                       # ≤100자, 비면 "" (화면이 에이전트 이름으로 폴백)
    description: str                # ≤500자
    sections: tuple[DocumentSection, ...]   # 0~MAX_DRAFT_SECTIONS
    output_format: str              # "pdf" | "docx"
    degraded: bool                  # LLM 실패·0개면 True
```

---

## 4. API Specification

### 4.1 Endpoint List

| Method | Path | Description | Auth |
|--------|------|-------------|------|
| POST | `/api/v1/document-generator/outline-draft` | 요청 문장 → 문서 유형 초안 (무저장) | Required (`get_current_user`) |
| POST | `/api/v1/agents` | (기존) 문서생성기+문서 유형 없음 → 422 `GENERATION_TYPE_REQUIRED` | Required |
| PATCH | `/api/v1/agents/{id}` | (기존) 문서생성기 **신규 부착**+문서 유형 없음 → 422 | Required |
| POST | `/api/v1/agents/pipeline` | (기존) CREATE 단계 전 사전 검증 → 422 | Required |

### 4.2 Detailed Specification

#### `POST /api/v1/document-generator/outline-draft`

**Request:**
```json
{
  "user_request": "종목명을 받으면 공시·재무 / 시세 / 보고서 세 담당으로 … Word 보고서로",
  "purpose": "투자 검토 보고서 작성",
  "agent_name": "투자 검토 보고서"
}
```
- `user_request`: 1~1000자 필수. `purpose`: ≤300자 선택(위저드 의도 슬롯). `agent_name`: ≤200자 선택.

**Response (200):** 항상 200 — LLM 실패도 `degraded=true` 로 돌려준다(FR-04).
```json
{
  "name": "투자 검토 보고서",
  "description": "종목의 공시·재무·시세를 정리한 검토 보고서",
  "sections": [
    {"title": "회사 개요와 최근 공시", "guidance": "최근 90일 주요 공시를 날짜와 함께 요약"},
    {"title": "재무 현황", "guidance": "최신 매출·영업이익·순이익과 전년 대비"},
    {"title": "주가 흐름", "guidance": "최근 3개월 종가 추이와 현재가"},
    {"title": "종합 의견", "guidance": "근거로 확인된 사실만으로 정리"}
  ],
  "output_format": "docx",
  "degraded": false
}
```
**Errors:** 401(미인증), 422(요청 검증 실패 — pydantic).

#### 저장 거부 (create/update/pipeline 공통)

```
422 {"detail": "GENERATION_TYPE_REQUIRED: 문서생성기를 쓰려면 문서 유형 섹션을 1개 이상 등록해야 합니다."}
```
- `GenerationTypeRequiredError(DocumentGeneratorError, ValueError)` → 라우터 기존 `except ValueError` → `save_error_http_exception` 에서 접두어 `GENERATION_TYPE_REQUIRED` 를 `_VALIDATION_CODE_PREFIXES` 에 추가해 422.
- Plan FR-07/08 의 "400" 은 기존 저장 검증 오류 매핑(422)에 맞춰 **422 로 정정**한다.

---

## 5. UI/UX Design

### 5.1 Screen Layout — 위저드 문서 단계

```
┌ 참고할 문서가 있나요? ───────────────────────────┐
│ [양식 요청 카드]        (추출기 있을 때, 기존)       │
│ ┌ 문서 유형 ─────────────────────────────────┐ │
│ │ 문서생성기가 쓸 목차입니다. 요청을 보고 초안을 │ │
│ │ 만들었습니다. 고친 뒤 확정하세요.             │ │
│ │ (로딩: "목차 초안을 만드는 중…")              │ │
│ │ [DocumentGeneratorConfigPanel: 이름·섹션·형식] │ │
│ │ [다시 만들기]                    [확정]       │ │
│ └──────────────────────────────────────────┘ │
│ [지식베이스 블록] (기존)                          │
│                         [건너뛰기]  [계속]        │
└────────────────────────────────────────────────┘
```
- degraded: 안내 "초안을 만들지 못했습니다. 섹션을 직접 입력하세요." + 빈 패널.
- 확정 후: 패널 읽기 전용 + "✓ 문서 유형 확정 · 섹션 N · DOCX" + [수정].
- locked(프롬프트 단계 이후): 확정이면 요약만, 아니면 "건너뜀 — 스튜디오에서 등록해야 저장할 수 있습니다".

### 5.2 User Flow

도구 확정(문서생성기 포함) → 문서 단계 카드 자동 초안 → 편집·확정 → [계속] → 프롬프트 → [스튜디오로] → 배지 "✓ … 섹션 N · DOCX" → [저장].
미확정으로 넘기면 스튜디오 배지 "⚠ 문서 유형 미등록" → [저장] 시 오류 문구 → 문서생성기 설정 모달에서 섹션 등록 후 저장.

### 5.3 Component List

| Component | Location | Responsibility |
|-----------|----------|----------------|
| `GenerationTypeRequestCard` | `pages/AgentCreateEntryPage/components/` | 초안 호출·편집·확정 (신규) |
| `DocumentsStep` | 같은 폴더 | 카드 배치, [계속] 조건에 확정 초안 추가 |
| `DocumentGeneratorConfigPanel` | `components/agent-builder/` | 편집 UI 재사용(무변경) |
| `AgentBuilderPage.handleSave` | `pages/AgentBuilderPage/` | 저장 전 화면 차단 |

### 5.4 Page UI Checklist

#### 위저드 문서 단계
- [ ] 문서생성기 미선택 → 카드 없음(기존 화면과 동일)
- [ ] 문서생성기 선택 → 카드 + 로딩 문구, 로딩 중에도 [건너뛰기]/[계속] 잠그지 않음
- [ ] 초안 섹션 목록(제목·지침) 편집, 추가·삭제
- [ ] 출력 형식 PDF/DOCX 선택(초안 값 반영)
- [ ] [다시 만들기] → 재호출(편집 내용 덮어씀)
- [ ] [확정] — 제목 있는 섹션 0개면 비활성
- [ ] degraded 안내 문구
- [ ] [계속] 은 KB 연결·양식 확정·문서 유형 확정 중 하나면 활성

#### 스튜디오 저장
- [ ] 문서생성기+섹션 0 → 저장 안 됨, 오류 "문서생성기: 문서 유형 섹션을 1개 이상 등록하세요"
- [ ] 수정 화면이고 원래 문서생성기가 있던 에이전트 → 차단 안 함
- [ ] 서버 422 `GENERATION_TYPE_REQUIRED` 메시지가 저장 결과에 표시

---

## 6. Error Handling

### 6.1 Error Code Definition

| Code | 상황 | HTTP | 처리 |
|------|------|------|------|
| `GENERATION_TYPE_REQUIRED` | 생성: 문서생성기 워커 있고 `document_generation_type` 없음 / 수정: 신규 부착인데 없음 / 파이프라인: CREATE 전 | 422 | 아무것도 저장 안 함(트랜잭션 전 판정) |
| (없음) | 초안 LLM 예외·시간 초과(20초)·섹션 0 | 200 `degraded=true` | 경고 로그, 빈 카드 |
| 422 | 초안 요청 검증 실패 | 422 | 화면은 degraded 와 같은 안내 |

### 6.2 판정 규칙 (domain `GenerationTypeRequirementPolicy`)

```python
class GenerationTypeRequirementPolicy:
    @staticmethod
    def validate_create(worker_tool_ids: Iterable[str], has_generation_type: bool) -> None
    @staticmethod
    def validate_update(before_tool_ids, after_tool_ids, has_generation_type: bool) -> None
        # after 에 있고 before 에 없고 has_generation_type False → raise
```
- 파이프라인은 별도 함수 없이 `PipelinePolicy.validate_generator_tools(tool_ids, has_generation_type)` 가 `validate_create` 를 부른다.
- 논스톱 CREATE(v0.2, Analysis G-1): 문서생성기가 골라지면 `AgentCreatePipelineUseCase` 가 주입받은 `DraftGenerationOutlineUseCase` 로 초안을 1회 만들어 `CreateAgentRequest.document_generation_type` 에 넣는다(이름이 비면 에이전트 이름). 초안이 degraded·0섹션이거나 초안 UseCase 가 주입되지 않았으면 `has_generation_type=False` 로 422. 정지 지점(TOOLS·PROMPT)에서는 초안을 만들지 않는다(위저드는 카드에서 만든다).
- tool_id 비교는 `to_catalog_tool_id` 로 정규화해 `document_generator`·`internal:document_generator` 를 같은 것으로 본다.
- 수정 시 `request.tool_ids is None`(도구 무변경)이면 검사하지 않는다.
- 수정 예외는 "원래 문서생성기가 있었는가"만 본다 — 문서 유형 유무는 보지 않는다(Plan FR-08, SC-5).

---

## 7. Security Considerations

- [x] 초안 엔드포인트 인증 필수(`get_current_user`), 저장 없음
- [x] 입력 길이 제한(1000/300/200자), LLM 출력은 정책으로 길이·개수 재절단
- [x] LLM 출력은 화면에 텍스트로만 표시(HTML 렌더 없음)
- [x] 초안 LLM 호출에 `INTERNAL_LLM_TAG` 부착(추적 분류 일관성)

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| L0 Unit (BE) | 정책 2종·UseCase·composer 정규화·create/update/pipeline 검증 | pytest |
| L0 Unit (FE) | 카드·DocumentsStep·저장 검증 유틸·wizardResultToForm·서비스 | Vitest + RTL + MSW |
| L1 API | outline-draft, 저장 422 | TestClient(인프로세스) |
| L3 E2E | E2E ③ 요청 위저드→저장→채팅 실행 | Chrome 수동(사용자가 서버 기동) |

### 8.2 백엔드 테스트 케이스

| ID | 대상 | 기대 |
|----|------|------|
| T-1 | `OutlineDraftPolicy.normalize` | 빈 제목 제거, 제목 중복 제거, 제목 100/지침 500자 절단, 최대 `MAX_DRAFT_SECTIONS`(10) |
| T-2 | `OutlineDraftPolicy.infer_output_format` | "Word/워드/docx/워드파일"→docx, "PDF/pdf"→pdf, 둘 다/없음→docx |
| T-3 | UseCase 정상 | 스텁 LLM 4섹션 → 200, degraded False, 형식은 요청 키워드 기준 |
| T-4 | UseCase 실패 | LLM 예외·시간 초과·0섹션 → degraded True, sections [] |
| T-5 | `validate_create` | 문서생성기 있고 유형 없음 → `GenerationTypeRequiredError`, 유형 있음·도구 없음 → 통과 |
| T-6 | `validate_update` | 신규 부착+없음 → 에러 / 기존 보유+없음 → 통과 / 제거 → 통과 |
| T-7 | CreateAgentUseCase | 문서생성기+유형 없음 → 예외, repo.save 미호출 |
| T-8 | UpdateAgentUseCase | 기존 문서생성기 에이전트 이름만 수정(tool_ids None) → 통과 / tool_ids 동일 재전송 → 통과 / 신규 부착 → 예외 |
| T-9 | PipelinePolicy.validate_generator_tools + `_run_create` | 문서생성기 포함 → 저장 UseCase 미호출, 422 |
| T-10 | 라우터 매핑 | 접두어 `GENERATION_TYPE_REQUIRED` → 422 (create/update) |
| T-11 | composer 설정 블록 | `internal:document_generator` 가 `document_generator` 로 표시 |
| T-12 | `_sanitize_workers` | LLM 이 `internal:document_generator` 를 돌려줘도 유지, notes 에 "후보에 없는 도구 제외" 없음 / 진짜 환각 id 는 여전히 제외 |
| T-13 | outline-draft 라우터 | 인증 없음 401, 정상 200 스키마 |

### 8.3 프론트 테스트 케이스

| ID | 대상 | 기대 |
|----|------|------|
| F-1 | DocumentsStep | 문서생성기 미선택 → 카드 없음(기존 스냅샷 유지) |
| F-2 | GenerationTypeRequestCard | 마운트 시 1회 호출(MSW), 섹션 표시, [확정] → onDraftChange(confirmed) |
| F-3 | 카드 degraded | 안내 문구 + 빈 패널, [확정] 비활성 |
| F-4 | DocumentsStep [계속] | 문서 유형 확정만으로 활성 |
| F-5 | AgentCreateEntryPage | 확정 초안이 `WizardResult.documentGeneratorDraft` 로 전달, 도구 단계에서 문서생성기 빼면 초안 버림 |
| F-6 | wizardResultToForm | 초안 + 도구 포함 시 form.documentGeneratorDraft 설정 |
| F-7 | validateGeneratorDraftForSave | 생성: 섹션 0 → 오류 / 수정+원래 보유 → null / 수정+신규 부착 → 오류 |
| F-8 | AgentBuilderPage 저장 | 차단 시 mutate 미호출, 오류 문구 표시 |

### 8.4 L3: E2E Scenario

| # | Scenario | 기대 | SC |
|---|----------|------|----|
| 1 | E2E ③ 요청으로 위저드 진행 | 카드 섹션 ≥3, DOCX | SC-1 |
| 2 | 확정 → 스튜디오 저장 → 채팅 실행 | docx 생성, "등록된 문서 유형이 없습니다" 없음 | SC-2 |
| 3 | 스튜디오에서 문서생성기 붙이고 섹션 0 저장 | 화면 차단 / curl 422 | SC-4 |
| 4 | 로컬 `a0c8efc8`(문서 유형 있음/없음 무관 기존 보유) 이름 수정 | 통과 | SC-5 |
| 5 | 문서생성기 에이전트 Fix 탭 "프롬프트만 간결하게" | 문서생성기 유지, 제외 안내 없음 | SC-6 |

### 8.5 Seed Data Requirements

| Entity | 조건 |
|--------|------|
| 로컬 user 7 에이전트 | `a0c8efc8` 투자 검토 보고서(문서생성기 보유) 그대로 사용 |
| SC-5 용 | 문서 유형 없는 문서생성기 에이전트가 없으면 SQL 로 soft-delete 된 상태를 만드는 대신, 테스트(T-8)로 대체하고 화면은 기존 보유 에이전트로 확인 |

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| `OutlineDraft`, `OutlineDraftPolicy` | Domain | `idt/src/domain/document_generator/outline.py` |
| `GenerationTypeRequirementPolicy`, `GenerationTypeRequiredError` | Domain | `idt/src/domain/document_generator/policies.py`, `exceptions.py` |
| `ComposePolicy.to_candidate_tool_id` / `normalize_internal_ids` | Domain | `idt/src/domain/agent_composer/policies.py` |
| `PipelinePolicy.validate_generator_tools` | Domain | `idt/src/domain/agent_create_pipeline/policies.py` |
| `DraftGenerationOutlineUseCase` + 요청/응답 스키마 | Application | `idt/src/application/document_generator/outline_draft_use_case.py`, `schemas.py` |
| create/update/pipeline 배선 | Application | 기존 UseCase 파일 |
| 라우터 | API | `idt/src/api/routes/document_generator_router.py` + `main.py` DI |
| 타입·상수·서비스·훅 | Front | `types/documentGenerator.ts`, `constants/api.ts`, `services/documentGeneratorService.ts`, `hooks/useDocumentGenerator.ts` |
| 카드·단계 | Front Page | `pages/AgentCreateEntryPage/components/` |
| 저장 검증 유틸 | Front Util | `utils/documentGenerator.ts` |

---

## 10. Coding Convention Reference

### 10.4 This Feature's Conventions

| Item | Convention Applied |
|------|-------------------|
| 프론트 상수 | `as const`·런타임 상수는 `src/types/*.ts`(컴포넌트 파일 export 금지) |
| 프론트 서식 | prettier 일괄 적용 금지, 린트는 master 와 비교 |
| 백엔드 린트 | `ruff --fix` 는 변경 파일 목록에만 |
| 테스트 실행 | `uv run python -m pytest`, 프론트 회귀는 `--no-file-parallelism` 재실행 허용 |
| 주석 | `# Design Ref: builder-doc-type-guard §x` |
| 환경 변수 | 추가 없음(초안 시간 초과 20초는 UseCase 기본 인자) |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  src/domain/document_generator/outline.py                    (신규)
  src/domain/document_generator/policies.py                   (+GenerationTypeRequirementPolicy)
  src/domain/document_generator/exceptions.py                 (+GenerationTypeRequiredError)
  src/domain/agent_composer/policies.py                       (+내부 id 정규화)
  src/domain/agent_create_pipeline/policies.py                (+validate_generator_tools)
  src/application/document_generator/__init__.py              (신규, 없으면)
  src/application/document_generator/outline_draft_use_case.py (신규)
  src/application/document_generator/schemas.py               (신규)
  src/application/agent_builder/create_agent_use_case.py      (검증 1곳)
  src/application/agent_builder/update_agent_use_case.py      (검증 1곳)
  src/application/agent_create_pipeline/use_case.py           (사전 검증 1곳)
  src/application/agent_composer/composer.py                  (설정 블록 표기)
  src/application/agent_composer/compose_agent_use_case.py    (정리 단계 정규화)
  src/api/routes/document_generator_router.py                 (신규)
  src/api/routes/agent_builder_router.py                      (접두어 1줄)
  src/api/main.py                                             (DI·include_router)
  tests/...                                                   (T-1~13)
idt_front/src/
  types/documentGenerator.ts        (+초안 요청/응답 타입)
  constants/api.ts                  (+DOCUMENT_GENERATOR_OUTLINE_DRAFT)
  services/documentGeneratorService.ts (신규 또는 기존에 추가)
  hooks/useDocumentGenerator.ts     (+useDraftGenerationOutline)
  pages/AgentCreateEntryPage/components/GenerationTypeRequestCard.tsx (신규)
  pages/AgentCreateEntryPage/components/DocumentsStep.tsx
  pages/AgentCreateEntryPage/index.tsx
  store/agentDraftStore.ts          (WizardResult.documentGeneratorDraft)
  utils/wizardResultToForm.ts
  utils/documentGenerator.ts        (+validateGeneratorDraftForSave, 응답→draft 변환)
  pages/AgentBuilderPage/index.tsx  (저장 차단)
  mocks/handlers                    (MSW)
```

### 11.2 Implementation Order

1. [ ] 도메인: 예외·`GenerationTypeRequirementPolicy`·`OutlineDraftPolicy`·composer 정규화·파이프라인 검증 (테스트 먼저)
2. [ ] create/update/pipeline 배선 + 라우터 접두어 (T-7~10)
3. [ ] 초안 UseCase·라우터·DI (T-3·4·13)
4. [ ] composer 설정 블록·정리 단계 (T-11·12)
5. [ ] 프론트 계약(타입·상수·서비스·훅·MSW)
6. [ ] 카드·DocumentsStep·진입 페이지·store·wizardResultToForm (F-1~6)
7. [ ] 스튜디오 저장 차단 (F-7·8)
8. [ ] 전체 회귀 + 로컬 화면 E2E (SC-1~7)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 저장 가드 | `module-1` | 도메인 판정·예외 + create/update/pipeline 배선 + 422 매핑 | 15-20 |
| 초안 API | `module-2` | OutlineDraftPolicy + UseCase + 라우터 + DI | 15-20 |
| Fix 탭 | `module-3` | composer 내부 id 정규화(설정 블록·정리 단계) | 8-10 |
| 프론트 | `module-4` | 계약 + 위저드 카드 + 스튜디오 저장 차단 | 25-30 |
| 실측 | `module-5` | 전체 회귀 + 화면 E2E SC-1~7 | 10-15 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-3` (백엔드 가드 + Fix 탭) | 25-30 |
| Session 2 | Do | `--scope module-2` | 15-20 |
| Session 3 | Do | `--scope module-4` | 25-30 |
| Session 4 | Do + Check | `--scope module-5` → `/pdca analyze` | 25-30 |

작업 위치: worktree `../wt/builder-doc-type-guard`(브랜치 `feature/builder-doc-type-guard`, base master), idt_front `node_modules` 는 junction.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.2 | 2026-12-06 | Check 반영 — 초안 LLM 은 UtilityLLMProviderPort, 파이프라인 검증 함수 표기 정정, 논스톱 CREATE 초안 자동 채움(G-1) 추가 | 배상규 |
| 0.1 | 2026-12-05 | C안. H1 재현 확정(내부 표기 3/3 제외·접두사 없음 3/3 유지, scratchpad repro_fix_drop.py). 모든 생성 경로 거부(사용자 결정). 거부 코드는 기존 저장 검증 매핑에 맞춰 422로 정정. 카드는 화면 판단, 파이프라인 응답 계약 무변경 | 배상규 |
