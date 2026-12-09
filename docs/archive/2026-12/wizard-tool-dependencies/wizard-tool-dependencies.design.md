# wizard-tool-dependencies Design Document

> **Summary**: tool-recommendation-coverage 의 번호 별칭(`aliasing.py`)에 "이름 유일 보정"을 더하고, LLM 이 도구 id 를 옮겨 적는 나머지 3곳(composer·planner, 역할 계획기, 프롬프트 생성기)에 넓힌다. 함께 Fix 탭 도구 유실 보정(A-5), 프롬프트 인자 요약(A-4, 카탈로그 저장), 역할 분담 결과물·변환 도구 부모 고정과 "직접 사용" 표시(A-6)를 넣는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-08
> **Status**: Draft
> **Planning Doc**: [wizard-tool-dependencies.plan.md](../../01-plan/features/wizard-tool-dependencies.plan.md) (v0.2)
> **Base**: master 1aef2d5d (tool-recommendation-coverage #272·#273, llm-routing #270·#271 머지 후)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 선별기 LLM 이 정답 도구를 고르고도 서버 UUID 를 틀리게 옮겨 적어(실측 3/3) 추천이 버려지고, 보고서 재무 장이 빈다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오·Fix 탭으로 에이전트를 만드는 사람) |
| **RISK** | 별칭 도입으로 기존 선별·초안 경로가 깨짐 / 이름 보정이 다른 도구로 잘못 연결 / Fix 탭 되살리기가 사용자의 제거 의도를 무시 |
| **SUCCESS** | E2E ③ 요청 위저드 도구 단계 5회 모두 `get_financials` 포함·버려진 id 0 / 실행 보고서 재무 장에 수치 / Fix "프롬프트만" 요청 후 도구 수 유지 / 역할 카드에서 결과물·변환 도구가 하위에 없음 |
| **SCOPE** | 백엔드: `aliasing.py` 이름 보정 추가 + composer·planner·역할 계획기·프롬프트 생성기 별칭화 + Fix 탭 유실 보정 + `tool_catalog.args_summary`(V120) + 역할 배정 규칙 / 프론트: 역할 카드 "직접 사용" 표시. 선별기·auto_agent_builder 는 범위 밖(§1.3) |

---

## 1. Overview

### 1.1 Design Goals

1. LLM 이 보는 도구 표기는 짧은 번호(`t1`…)뿐이고, 서버가 원래 id 로 되돌린다 — 4곳이 **같은 모듈**을 쓴다.
2. LLM 이 번호 대신 원래 id 를 쓰다 서버 부분을 틀려도, 도구 이름이 후보 중 하나뿐이면 맞는 id 로 보정한다. 둘 이상이면 보정하지 않는다(SC-8).
3. Fix 탭은 사용자가 빼라고 하지 않은 도구를 말없이 잃지 않는다.
4. 프롬프트 생성기는 도구의 실제 입력 인자(예: `symbol — 6자리 종목코드`)를 보고 지침을 쓴다.
5. 역할 분담에서 결과물·변환 도구는 항상 부모에 있고, 배정되지 않은 수집 도구는 "이 에이전트가 직접 사용"으로 보인다.

### 1.2 Design Principles

- **재사용 우선**: 별칭은 `domain/tool_selection/aliasing.py` 하나. 새 별칭 모듈을 만들지 않는다(Plan v0.2).
- **보정은 좁게**: 이름 보정은 "후보 중 하나뿐"일 때만. 그 밖은 지금처럼 버리고 관측한다.
- **데이터 기준 판정**: 결과물·변환 도구 판정에 새 도구명 하드코딩을 더하지 않는다 — 카탈로그 `category`(관리자 지정값)를 쓴다.
- **없으면 지금처럼**: 인자 요약이 없는 도구(내부 도구·스키마 없는 MCP)는 기존 프롬프트 그대로.

### 1.3 Plan 대비 범위 조정 (Design 결정)

| Plan 항목 | 결정 | 이유 |
|---|---|---|
| FR-05 auto_agent_builder | **제외** | `agent_spec_inference_service.py` 는 고정 내부 도구 4개(`internal_document_search`·`tavily_search`·`excel_export`·`python_code_executor`)만 짧은 이름으로 보여 준다. MCP UUID 가 없어 옮겨 적기 오류가 생길 자리가 없다 |
| FR-07 인자 요약 경로 | **카탈로그 저장**(사용자 선택) | MCP 동기화가 이미 `inputSchema` 를 받는다(`tool_registry.py:121` `mcp_input_schema`) — 저장만 안 하고 있다 |
| FR-07 내부 도구 | **이번엔 없음** | 내부 도구 `ToolMeta` 에는 입력 스키마가 없다. SC-7 대상(시세·공시)은 MCP 도구다 |
| FR-08 판정 기준 | 기존 `_OUTPUT_TOOL_IDS` 유지 + 카탈로그 `category == "action"` 추가 | 기존 목록은 wizard-role-subagents 의 결정(D4)이라 그대로 두고, MCP 쪽은 데이터로 판정 |
| (Do) tool_selection 탈부착 계약 | `application/agent_composer/composer.py`·`planner.py` 를 `test_module_boundaries._DECLARED_CONSUMERS` 에 선언 | composer·planner 가 domain `aliasing` 을 문다. role_planner 선례와 같이 순수 domain 만 물고 LLM 구현은 물지 않는다 |

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: Minimal | B: Clean | C: Pragmatic |
|----------|:-:|:-:|:-:|
| **Approach** | 각 지점이 AliasBook 직접 사용, 렌더 지점마다 따로, 인자는 설명 Args 파싱 | `domain/tool_reference` 신설 + 포트·어댑터, 4곳 DI 교체 | `aliasing.py` 에 이름 보정 추가 + 공용 렌더, 인자 요약은 동기화 때 저장 |
| **New Files** | 0 | 5+ | 2 (+마이그레이션 1) |
| **Modified Files** | ~8 | ~15 | ~13 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Medium(렌더 중복) | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | Args 형식이 없으면 A-4 무효 | DI 배선 회귀 | Low |
| **Recommendation** | 급할 때 | 장기 대규모 | **기본 선택** |

**Selected**: **Option C — Pragmatic Balance** (사용자 선택, 2026-12-08). A-4 경로는 "동기화 때 카탈로그 저장"(사용자 선택).

### 2.1 Component Diagram

```
                       domain/tool_selection/aliasing.py
                       ├─ build_alias_book(candidates)          (기존)
                       ├─ AliasBook.resolve(raw_ids)            (기존: 번호→id)
                       ├─ AliasBook.resolve_with_name_fallback  (신규: ①번호 ②원래 id ③이름 유일 보정)
                       └─ render_alias_lines(book, extra=…)     (신규: 묶음별 "[t3] 이름 — 설명" 라인)
                                   ▲
       ┌───────────────────────────┼─────────────────────────────┐
composer.py / planner.py   role_planner.py              prompt_composer/adapter.py
(build_candidates_block    (build_user_prompt,          (도구 블록 + 인자 요약,
 → 별칭 블록, 출력 해석)     _to_draft tool_ids 해석)       tool_id 해석 후 관측)
       │
compose_agent_use_case._sanitize_workers
  └─ ComposePolicy.restore_kept_tools (신규, A-5)

SyncMcpToolsUseCase ─ summarize_input_schema(schema) (신규 domain/tool_catalog/args_summary.py)
  └─ tool_catalog.args_summary (V120) ─ ToolCatalogMetaReader → ToolMeta.args_summary → prompt adapter

agent_create_pipeline/use_case.py ─ RoleSplitPolicy.decide/validate(…, parent_only=카탈로그 action 도구)
  └─ RolePlan.direct_tool_ids (신규) ─ API RolePlanResponse ─ RolesStep "이 에이전트가 직접 사용"
```

### 2.2 Data Flow

**별칭 왕복 (composer 예)**

```
CandidateTool[] → to_tool_candidates() → build_alias_book()
  → 프롬프트: "[KIS 시세] (서버 설명)\n- [t3] get_price — 현재가 조회"
  → LLM 출력: workers[].tool_id="t3", matched_tool_ids=["t3","t7"], tool_hints[].tool_id
  → book.resolve_with_name_fallback() → "mcp:dab…:get_price"
  → (기존) normalize_internal_ids → drop_unknown_tools → dedupe → clamp
```

**Fix 탭 유실 보정 (A-5)**

```
current_config.tool_ids (Fix 탭, 저장 표기) → to_candidate_tool_id 로 후보 표기화
  → 초안 workers 에 없고 후보에 있음 → 요청 문장에 제거 의도?
       아니오 → 워커로 되살림, notes "유지한 도구: X"
       예     → 되살리지 않음, notes "빠진 도구: X"
  → (기존) clamp(MAX_TOOLS) — 되살린 도구도 상한 안에서만
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| composer·planner·role_planner·prompt adapter | `domain/tool_selection/aliasing.py` | 번호 별칭·이름 보정·렌더 |
| `SyncMcpToolsUseCase` | `domain/tool_catalog/args_summary.py`, `MCPToolAdapter.mcp_input_schema` | 인자 요약 저장 |
| `agent_create_pipeline/use_case.py` | 카탈로그 조회(기존 리포지토리) | `category == "action"` 도구 목록 |

---

## 3. Data Model

### 3.1 Entity / VO 변경

```python
# domain/tool_selection/aliasing.py (추가)
@dataclass(frozen=True)
class ResolveOutcome:
    ids: list[object]                # 해석 결과(검증은 기존 sanitize/drop 이 한다)
    name_fixed: tuple[tuple[str, str], ...]  # (원문, 보정 id) — 로그용

class AliasBook:
    def resolve_with_name_fallback(self, raw_ids) -> ResolveOutcome: ...
    def resolve_one(self, raw: object) -> object: ...   # 단일 필드(workers[].tool_id)용

def render_alias_lines(book, *, describe: Callable[[ToolCandidate], str] | None = None,
                       extra: Callable[[str], str | None] | None = None) -> str: ...
```

해석 순서(FR-02):
1. 문자열이고 별칭(`t\d+`, 대소문자·`[ ]` 무시)이면 → 원래 id
2. 후보 id 와 정확히 같으면 → 그대로
3. 원래 id 형태(`mcp:{x}:{name}` / `internal:{name}` / `{name}`)에서 마지막 조각을 이름으로 뽑아, 후보 중 `display_name` 이 그 이름인 것이 **정확히 1개**면 그 id (`name_fixed` 에 기록)
4. 그 밖 → 원문 그대로(호출부의 sanitize/drop 이 버리고 관측)

```python
# domain/agent_create_pipeline/roles.py
@dataclass(frozen=True)
class RolePlan:
    mode: RoleSplitMode
    roles: tuple[RoleDraft, ...]
    parent_tool_ids: tuple[str, ...]
    note: str = ""
    direct_tool_ids: tuple[str, ...] = ()   # 신규: parent_tool_ids 중 결과물이 아닌(배정 안 된 수집) 도구

class RoleSplitPolicy:
    @classmethod
    def decide(cls, user_request, tool_ids, parent_only: frozenset[str] = frozenset()): ...
    @classmethod
    def validate(cls, mode, drafts, confirmed, parent_only: frozenset[str] = frozenset()): ...
    # is_parent_only(t, parent_only) = 기존 목록 OR wiki_ 접두사 OR t in parent_only
```

```python
# domain/agent_builder/schemas.py ToolMeta
args_summary: str | None = None   # 신규(카탈로그 투영 전용, TOOL_REGISTRY 는 채우지 않음)

# domain/tool_catalog/entity.py ToolCatalogEntry
args_summary: str | None = None   # 신규 — sync 소유(관리자 값 아님) → UPDATE 에도 SET
```

```python
# domain/tool_catalog/args_summary.py (신규)
MAX_ARGS = 6
MAX_CHARS = 300
def summarize_input_schema(schema: Mapping | None) -> str | None:
    """JSON Schema properties → "symbol — 6자리 종목코드 (필수); start_date — 시작일" .
    properties 없음/비정형 → None. 설명 없는 인자는 이름과 type 만."""
```

```python
# domain/agent_composer/policies.py ComposePolicy (추가)
REMOVAL_INTENT = re.compile(r"빼|제거|삭제|없애|지워|remove|delete", re.I)

@staticmethod
def restore_kept_tools(current_ids, workers, candidates_by_id, user_request)
    -> tuple[list[WorkerDefinition], list[str], list[str]]:   # (워커, 유지한 도구 이름, 빠진 도구 이름)
```

### 3.3 Database Schema

```sql
-- db/migration/V120__tool_catalog_args_summary.sql
ALTER TABLE tool_catalog ADD COLUMN args_summary TEXT NULL;
```

- 배포 후 MCP 동기화 1회가 있어야 값이 찬다(없으면 지금처럼 — 무회귀).
- 로컬: Do 에서 적용 후 "로컬 V120 적용됨(재적용 금지)" 메모리 기록.

---

## 4. API Specification

새 엔드포인트 없음. 응답 필드 1개 추가.

| 위치 | 변경 |
|---|---|
| 역할 분담 응답(`RolePlan` 직렬화, agent_create_pipeline 라우터 스키마) | `direct_tool_ids: list[str]` 추가(기본 `[]`) — 기존 클라이언트 무영향 |
| compose 응답 `notes` | 문자열에 "유지한 도구: X" / "빠진 도구: X" 가 더해질 수 있음(형식 변경 없음) |

프론트 타입 동기화: `idt_front/src/types/` 의 RolePlan 타입에 `direct_tool_ids?: string[]` (CLAUDE.md §4-1).

---

## 5. UI/UX Design

### 5.1 역할 카드 (RolesStep)

```
┌ 이 에이전트 (결과 정리) ─────────────────────┐
│ 각 담당의 결과를 모아 최종 결과물을 만듭니다    │
│ [문서 생성] [엑셀 내보내기]                    │
│ 직접 사용: [기업 개요]                          │  ← direct_tool_ids 가 있을 때만
└──────────────────────────────────────────────┘
```

- `parentTools` 칩 줄은 `parent_tool_ids − direct_tool_ids` (+ 사용자가 뺀 담당의 도구)
- `direct_tool_ids` 가 비면 "직접 사용" 줄을 그리지 않는다(기존 화면과 동일)

### 5.4 Page UI Checklist

#### RolesStep
- [ ] direct_tool_ids 있으면 "직접 사용:" 라벨 + 칩
- [ ] 없으면 줄 자체 없음
- [ ] 담당 "빼기" 시 그 담당 도구는 기존처럼 위 칩 줄로 합류

Fix 탭 안내는 기존 notes 표시 영역을 그대로 쓴다(UI 변경 없음).

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| LLM 이 없는 번호(`t99`) 출력 | 원문 유지 → 기존 drop 이 버리고 경고 로그(지금과 같음) |
| 이름이 두 서버에 있음 | 보정 안 함 → 버림(SC-8) |
| `inputSchema` 가 비정형 | `summarize_input_schema` None → 저장 None |
| 되살릴 도구가 후보에 없음(비활성·삭제) | 되살리지 않고 "빠진 도구: X" |
| 되살린 뒤 MAX_TOOLS 초과 | 기존 clamp 안내 그대로 |
| 카탈로그 action 조회 실패 | 빈 집합으로 진행(기존 목록만으로 판정), 경고 로그 |

---

## 7. Security Considerations

- 인자 요약은 MCP 서버가 공개한 스키마 설명만 담는다(비밀값 없음). 300자 상한.
- 내부 LLM 호출 태그·PII 경계는 기존 호출 경로를 그대로 써서 바뀌지 않는다.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|---|---|---|
| 단위 | aliasing 이름 보정·렌더, args_summary, restore_kept_tools, RoleSplitPolicy parent_only/direct | pytest |
| 통합(어댑터) | composer·planner·role_planner·prompt adapter 가 별칭 프롬프트를 만들고 번호 출력을 해석 | pytest (FakeLLM) |
| 동기화 | SyncMcpToolsUseCase 가 args_summary 를 저장·갱신 | pytest |
| 프론트 | RolesStep 직접 사용 줄 | Vitest + RTL |
| 실측 | SC-1(위저드 도구 단계 5회), SC-2(실행 보고서), SC-4·5(Fix 탭), SC-6(역할 실런), SC-7(프롬프트) | scratchpad 스크립트 + 화면 |

### 8.2 테스트 목록 (T-n)

| ID | 내용 | SC |
|---|---|---|
| T-1 | 번호 → id, `[T3]`·`t3 ` 표기 허용 | — |
| T-2 | 서버 UUID 틀린 `mcp:{wrong}:get_financials` → 이름 유일하면 DART id | SC-1 |
| T-3 | 같은 이름이 두 서버에 있으면 원문 유지 | SC-8 |
| T-4 | `internal:excel_export` / `excel_export` 둘 다 후보 표기로 해석 | 회귀(builder-doc-type-guard) |
| T-5 | composer 프롬프트에 원래 UUID 가 나오지 않고 번호만 나온다 | — |
| T-6 | composer 가 번호 출력 workers·matched·tool_hints 를 원래 id 로 바꾼다 | — |
| T-7 | role_planner 번호 출력 → RoleDraft.tool_ids 원래 id | — |
| T-8 | prompt adapter 번호 출력 → 원래 id, unknown 관측 0 | — |
| T-9 | prompt adapter 도구 블록에 args_summary 줄 포함(있을 때만) | SC-7 |
| T-10 | summarize_input_schema: required 표시·상한·비정형 None | SC-7 |
| T-11 | sync 가 신규·기존 행 모두 args_summary 를 갱신 | — |
| T-12 | Fix: 제거 의도 없음 → 되살림 + "유지한 도구" | SC-4 |
| T-13 | Fix: "X 빼줘" → 되살리지 않음 + "빠진 도구: X" | SC-5 |
| T-14 | Fix: current_config 없음(새 초안) → 보정 안 함 | 회귀 |
| T-15 | RoleSplitPolicy: parent_only 의 도구는 담당에 있어도 부모로 | SC-6 |
| T-16 | RolePlan.direct_tool_ids = 부모 도구 중 결과물·parent_only 아닌 것 | FR-09 |
| T-17 | RolesStep direct 줄 표시/미표시 | FR-09 |

---

## 9. Clean Architecture — Layer Assignment

| Component | Layer | Location |
|---|---|---|
| 이름 보정·렌더 | Domain | `src/domain/tool_selection/aliasing.py` |
| args_summary 요약 | Domain | `src/domain/tool_catalog/args_summary.py` (신규) |
| restore_kept_tools | Domain | `src/domain/agent_composer/policies.py` |
| RoleSplitPolicy parent_only·direct | Domain | `src/domain/agent_create_pipeline/roles.py` |
| composer·planner 별칭 | Application | `src/application/agent_composer/composer.py`·`planner.py` |
| Fix 보정 호출 | Application | `src/application/agent_composer/compose_agent_use_case.py` |
| 카탈로그 action 조회·전달 | Application | `src/application/agent_create_pipeline/use_case.py` |
| 인자 요약 저장 | Application | `src/application/tool_catalog/sync_mcp_tools_use_case.py` |
| role_planner·prompt adapter | Infrastructure | `src/infrastructure/agent_create_pipeline/role_planner.py`, `src/infrastructure/prompt_composer/adapter.py` |
| 카탈로그 모델·리포지토리·meta reader | Infrastructure | `src/infrastructure/tool_catalog/*`, `src/infrastructure/prompt_composer/repository.py` |
| 역할 카드 | Front | `idt_front/src/pages/AgentCreateEntryPage/components/RolesStep.tsx` |

domain 은 infrastructure 를 참조하지 않는다. `CandidateTool → ToolCandidate` 변환은 application(composer.py)에 둔다.

---

## 10. Coding Convention

- 함수 40줄 이하, if 중첩 2단계 이하(idt/CLAUDE.md).
- 내부 LLM 호출 태그 기존 유지(새 LLM 호출 없음).
- 코드 주석: `# Design Ref: wizard-tool-dependencies §n` / `# Plan SC-n`.
- idt_front: prettier 실행 금지(메모리), 런타임 상수는 컴포넌트 파일에서 export 하지 않는다.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  db/migration/V120__tool_catalog_args_summary.sql                    (신규)
  src/domain/tool_selection/aliasing.py                               (수정: resolve_with_name_fallback·resolve_one·render_alias_lines)
  src/domain/tool_catalog/args_summary.py                             (신규)
  src/domain/tool_catalog/entity.py                                   (수정: args_summary)
  src/domain/agent_builder/schemas.py                                 (수정: ToolMeta.args_summary)
  src/domain/agent_composer/policies.py                               (수정: restore_kept_tools)
  src/domain/agent_create_pipeline/roles.py                           (수정: parent_only·direct_tool_ids)
  src/application/agent_composer/composer.py, planner.py              (수정: 별칭 블록·출력 해석)
  src/application/agent_composer/compose_agent_use_case.py            (수정: Fix 보정 호출)
  src/application/agent_create_pipeline/use_case.py                   (수정: action 도구 조회·전달)
  src/application/tool_catalog/sync_mcp_tools_use_case.py             (수정: args_summary)
  src/infrastructure/tool_catalog/(models·repository)                 (수정: 컬럼·upsert SET)
  src/infrastructure/prompt_composer/repository.py, adapter.py        (수정: args_summary 투영·별칭)
  src/infrastructure/agent_create_pipeline/role_planner.py            (수정: 별칭)
  (역할 분담 API 스키마)                                               (수정: direct_tool_ids)
idt_front/
  src/types/(RolePlan 타입)                                           (수정)
  src/pages/AgentCreateEntryPage/components/RolesStep.tsx (+test)     (수정)
```

### 11.2 Implementation Order

1. [ ] aliasing 이름 보정·렌더 (T-1~4) — 선별기 기존 테스트 회귀 확인
2. [ ] composer·planner 별칭화 (T-5·6) + Fix 보정 (T-12~14)
3. [ ] role_planner 별칭 + RoleSplitPolicy parent_only·direct + use_case 전달 + API 필드 (T-7·15·16)
4. [ ] V120 + args_summary 요약·동기화·meta reader + prompt adapter 별칭·인자 줄 (T-8~11)
5. [ ] 프론트 RolesStep (T-17)
6. [ ] 실측 SC-1~7 (로컬 V120 적용, MCP 동기화 1회, 진단 스크립트 재실행, 화면)

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 별칭 이름 보정 | `module-1` | aliasing.py 확장 + 단위 테스트 | 10-15 |
| composer·Fix | `module-2` | composer·planner 별칭, restore_kept_tools | 20-25 |
| 역할 분담 | `module-3` | role_planner 별칭, parent_only·direct, API·프론트 | 20-25 |
| 인자 요약 | `module-4` | V120, args_summary, 동기화, prompt adapter | 20-25 |
| 실측 | `module-5` | SC-1~7 실런·화면 | 15-20 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 30-40 |
| Session 2 | Do | `--scope module-3,module-4` | 40-50 |
| Session 3 | Do + Check | `--scope module-5` → analyze | 30-40 |

worktree: `../wt/wizard-tool-dependencies` (branch `feat/wizard-tool-dependencies`, base master 1aef2d5d). module-3 프론트 작업 전 `idt_front/node_modules` junction.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-08 | 초안 — C안(aliasing 이름 보정·공용 렌더), 인자 요약 V120 카탈로그 저장, auto_agent_builder 제외(고정 짧은 id), 결과물 판정은 기존 목록+category=action, RolePlan.direct_tool_ids | 배상규 |
