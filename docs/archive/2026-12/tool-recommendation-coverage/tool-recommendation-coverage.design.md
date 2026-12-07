# tool-recommendation-coverage Design Document

> **Summary**: 공용 도구 셀렉터가 후보를 서버별로 묶고(서버 이름·설명 머리말) 짧은 번호(t1…)로 보여주게 하고, 응답 번호를 실제 tool_id 로 되돌린 뒤 기존 검증·병합을 그대로 탄다. 위저드 파이프라인 후보에는 MCP 서버 이름·설명을 채우고 추천 상한을 12로 올린다. 위저드 도구 카드에는 추천된 MCP 서버의 나머지 도구를 접힌 묶음으로 제안한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft
> **Planning Doc**: [tool-recommendation-coverage.plan.md](tool-recommendation-coverage.plan.md)
> **Base**: master `42c55b9a`

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드 도구 추천이 id 형식 오류와 누락으로 복합 요청의 핵심 도구를 빠뜨려, 뒤 단계(역할 분담·실행)가 빈손으로 진행됨 |
| **WHO** | P2 에이전트 소유자(위저드로 업무 에이전트를 만드는 사람). 일반 채팅 도구 선별(같은 셀렉터)도 간접 수혜 |
| **RISK** | ① 번호 매핑 오류로 엉뚱한 도구가 붙음 ② 서버 묶음으로 프롬프트 토큰·지연 증가 ③ 상한 12 로 과잉 추천 ④ 일반 채팅 선별 회귀 ⑤ 특정 서버(DART 등) 하드코딩 유혹 |
| **SUCCESS** | 4종 × 10회 프로브에서 id 형식 때문에 버려지는 추천 0건, 4종 평균 재현율 ≥ 0.9, ③ 재현율 ≥ 0.8(대체 도구 인정, Plan v0.2), 추천 수 ≤ 12, 화면 위저드 ③ 1회 확인 |
| **SCOPE** | 공용 셀렉터(번호 id·서버 묶음) + 파이프라인 후보 서버 이름·설명 + 빌더 top_k 12 + 위저드 도구 카드 같은 서버 접힌 묶음. 생성 프롬프트 인자 안내·Fix 탭 도구 제거는 제외 |

---

## 1. Overview

### 1.1 Design Goals

- 모델이 tool_id 를 베껴 쓰지 않게 해서 형식 오류를 구조적으로 없앤다.
- 같은 서버 도구끼리의 관계(식별자 조회 → 사용)를 모델이 보게 한다. 특정 서버 규칙은 넣지 않는다.
- 기존 계약(화이트리스트 검증, 필수 도구 보존, 실패 시 강하)을 그대로 둔다.
- 일반 채팅 선별도 같은 개선을 받되 동작 계약은 바꾸지 않는다.

### 1.2 Design Principles

- 규칙은 domain 순수 함수(번호 부여·묶기·해석), LLM 호출은 infrastructure.
- 번호는 한 요청 안에서만 만들고 버린다(저장·캐시하지 않음). 캐시는 해석된 실제 id 만 저장.
- 프롬프트 길이는 실측으로 정한 상한(도구 설명 200자, 서버 설명 120자)을 지킨다.

### 1.3 Prototype Evidence (2026-12-07, gpt-4o-mini, 후보 69개, 4종 × 6회, scratchpad `selector_proto.py`)

| 변형 | ① | ② | ③ 재현율 | ④ | 형식 오류 | 입력 토큰 |
|------|:-:|:-:|:-:|:-:|:-:|:-:|
| V0 현행(top_k 8) | 6/6 | 0/6 | 0.17 | 4/6 | 18 | 7.9k |
| V1 번호 id(top_k 12) | 6/6 | 0/6 | 0.67 | 6/6 | 0 | 6.4k |
| **V2 번호 + 서버 묶음** | 6/6 | 0/6 | **0.83** | 6/6 | 0 | 7.1k |
| V3 V2 + 설명 400자 | 6/6 | 0/6 | 0.81 | 6/6 | 0 | 9.7k |

V2 를 채택한다. V2 ③ 샘플: `document_generator·find_corp·get_financials·get_price_history·list_disclosures(+tavily_search)`. 남은 차이(③ get_quote, ② data_analysis)는 대체 도구로 판단해 Plan v0.2 에서 기대 집합을 조정했다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | A: 최소 변경 | B: 포트 분리 | **C: 순수 함수 + 셀렉터 확장** |
|----------|:-:|:-:|:-:|
| 새 파일 | 0 | 4+ | 2(domain 1, front 1) |
| 규칙 위치 | infrastructure 에 섞임 | 포트·어댑터 | domain 순수 함수 |
| 테스트 용이성 | 중 | 높음 | 높음 |
| 위험 | 셀렉터 비대 | 결선 증가 | 낮음 |

**Selected**: C — 사용자 결정(2026-12-07).

### 2.1 Component Diagram

```
[위저드 파이프라인]                         [일반 채팅]
CatalogCandidateReader ─┐                 LangChainToolFilter ─┐
  (+ MCP 서버 이름·설명)   │                   (server_name 있으면) │
                         ▼                                       ▼
                    LLMToolSelector.select(query, candidates)
                         │ build_alias_book(candidates)   ← domain/tool_selection/aliasing.py
                         │ build_user_prompt(query, book) ← infrastructure prompts.py (묶음 렌더)
                         │ LLM → {"tool_ids": ["t3","t7"]}
                         │ book.resolve(ids) → 실제 tool_id (모르는 번호는 그대로 → sanitize 가 버림)
                         ▼
                 sanitize → 상한 자르기 → merge(required) (기존 그대로)
```

### 2.2 Data Flow

1. 셀렉터가 후보를 받아 `build_alias_book` 으로 묶음·번호를 만든다(내부 도구 묶음 먼저, MCP 묶음은 제목순, 묶음 안은 후보 원순서, 번호는 렌더 순서대로 t1…).
2. 프롬프트에 묶음 머리말 `[제목] 서버 설명` 과 `- tN | 도구명 | 설명 요약` 줄을 쓴다.
3. 모델 응답 배열을 `book.resolve` 로 실제 id 로 바꾼다. 번호가 아닌 값(모델이 실제 id 를 직접 쓴 경우 등)은 그대로 둔다.
4. 이후 `sanitize`(화이트리스트) → `kept[:top_k]` → `merge(required)` 는 지금과 같다. dropped 에는 해석 못 한 원본 값이 남는다.

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| `aliasing.py` (domain) | `schemas.ToolCandidate`, `policies.effective_description` | 순수 함수 |
| `prompts.py` | `aliasing.AliasBook` | 렌더 |
| `LLMToolSelector` | `aliasing`, `prompts`, 기존 policies | 해석 후 검증 |
| `CatalogCandidateReader` | `ToolCatalogRepository`, `MCPServerRepositoryInterface`(선택) | 서버 이름·설명 |

---

## 3. Data Model

### 3.1 domain `src/domain/tool_selection/aliasing.py` (신규)

```python
@dataclass(frozen=True)
class CandidateGroup:
    key: str                 # "internal" | "mcp:{server_id}"
    title: str               # 서버 이름, 없으면 "MCP 도구 {n}", 내부는 "내부 도구"
    description: str         # 서버 설명 요약(≤120자), 없으면 ""
    members: tuple[tuple[str, ToolCandidate], ...]   # (alias, candidate)

@dataclass(frozen=True)
class AliasBook:
    groups: tuple[CandidateGroup, ...]
    def resolve(self, raw_ids: Iterable[object]) -> list[object]: ...
        # "t3"(앞뒤 공백·대소문자 무시) → 실제 tool_id, 그 외 값은 그대로

def group_key(tool_id: str) -> str            # "mcp:{server}" 또는 "internal"
def display_name(candidate) -> str            # MCP 는 tool_id 마지막 조각, 내부는 candidate.name
def build_alias_book(candidates) -> AliasBook
```

규칙:
- 묶음 순서: `internal` 먼저, 이후 MCP 묶음을 `(title, key)` 순으로(결정적).
- 같은 후보 집합이면 같은 번호 배정(결정성, NFR).
- 중복 tool_id 는 첫 번째만.

### 3.2 `ToolCandidate` (additive)

```python
server_description: str | None = None   # MCP 서버 설명(사람이 쓴 것). 없으면 None
```

### 3.3 프롬프트 (`prompts.py`)

- `SELECTOR_SYSTEM_PROMPT` 교체:
  - 최대 `{top_k}` 개, 요청을 끝까지 수행하는 데 필요한 도구를 빠뜨리지 않되 관련 없는 도구는 고르지 않는다.
  - 다른 도구의 입력값(식별자·코드)을 먼저 얻어야 하는 도구가 있으면 그 조회 도구도 함께 고른다(일반 규칙, 서버 이름 언급 없음).
  - 목록의 번호(t1, t2 …)만 출력, JSON 만.
- `build_user_prompt(query, book)`:
  ```
  질의: …

  사용 가능한 도구:
  [내부 도구]
  - t1 | internal_document_search | …
  [mcp-dart-server] 금융감독원 DART 공시·재무 …
  - t12 | find_corp | …
  ```
- 도구 설명 요약 상한 `MAX_DESCRIPTION_CHARS = 200` 유지, 서버 설명 상한 `MAX_SERVER_DESCRIPTION_CHARS = 120`.

### 3.4 `LLMToolSelector`

- `select` 에서 `book = build_alias_book(candidates)` 를 만들어 `_ask_llm(query, book, ctx)` 에 넘긴다.
- `_ask_llm` 성공 시 `book.resolve(parse_tool_ids(raw))` 를 반환.
- 나머지(sanitize·top_k·merge·캐시·로그) 그대로. 캐시 키·값은 실제 id 기준이라 변경 없음.

### 3.5 `CatalogCandidateReader`

- 생성자에 `server_repository: MCPServerRepositoryInterface | None = None` 추가.
- `list_active` 에서 카탈로그 행과 함께 `server_repository.find_all_active(request_id)` 결과로 `{mcp:{id}: (name, description)}` 맵을 만들어 MCP 후보의 `server_name`·`server_description` 을 채운다.
- 서버 조회 실패: warning 후 이름 없이 진행(포트 계약 "예외 금지" 유지).
- main.py 파이프라인 조립에서 같은 세션의 `MCPServerRepository` 를 넘긴다.

### 3.6 설정

- `AgentPipelineConfig.AGENT_PIPELINE_SELECTOR_TOP_K` 기본 8 → 12.
- 일반 채팅 `tool_selector_top_k` 는 그대로.

---

## 4. API Specification

API·응답 필드 변경 없음. 위저드 `recommended_tool_ids`·`final_tool_ids` 형식 그대로.

---

## 5. UI/UX Design (idt_front)

### 5.1 `SameServerSuggestions` (신규 `pages/AgentCreateEntryPage/components/SameServerSuggestions.tsx`)

Props: `visibleIds: string[]`, `selectedIds: string[]`, `catalogTools: ToolCatalogItem[]`, `locked: boolean`, `onToggle(toolId)`.

- 대상 서버: 도구 카드에 보이는 도구 중 `source === 'mcp'` 인 것들의 `mcp_server_id` (중복 제거, 카드 순서).
- 서버마다 형제 도구 = 같은 `mcp_server_id` 인 카탈로그 도구 중 카드에 없는 것.
- 형제가 0개인 서버는 표시하지 않는다.
- 접힌 버튼: `{서버 이름} 도구 {N}개 더 보기` (`aria-expanded`). 펼치면 해제 상태 체크박스 목록(이름 + 한 줄 설명). 켜면 `onToggle` → 선택되어 카드 본문으로 올라가고 묶음에서 빠진다.
- 내부 도구 묶음은 제안하지 않는다. `locked`(도구 확정 후)면 렌더하지 않는다.

```
┌ 이 도구들을 사용할까요? ───────────────────┐
│ ☑ find_corp  ☑ get_financials …            │
│ ▸ mcp-kis-server 도구 13개 더 보기          │
│ ▸ mcp-dart-server 도구 0개 → 표시 안 함     │
│ [처음부터] [도구 더 추가]     [이 도구로 진행] │
└────────────────────────────────────────────┘
```

### 5.2 `ToolsStep`

- 본문 목록 아래에 `SameServerSuggestions` 를 둔다. 기존 `[도구 더 추가]`(전체 카탈로그) 동작 그대로.

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 모델이 목록 밖 번호(t999)·지어낸 id | resolve 가 그대로 두고 sanitize 가 버림, dropped 기록 |
| 모델이 실제 tool_id 를 직접 출력 | 그대로 통과(하위호환) |
| 전부 버려짐 | 기존 EMPTY_SELECTION 강하 |
| 서버 조회 실패 | 이름 없이 묶음(`MCP 도구 n`) — 선별은 진행 |
| 프론트 카탈로그 로딩 실패 | 묶음 미표시(기존 에러 처리 그대로) |

---

## 7. Security Considerations

- 화이트리스트 검증은 해석 뒤에 그대로 적용 — 번호 체계가 목록 밖 도구를 만들 수 없다.
- 서버 설명은 관리자가 등록한 텍스트이며 120자로 자른다. 프롬프트 인젝션 시도가 있어도 출력은 sanitize 를 통과해야 한다.

---

## 8. Test Plan

### 8.1 Scope

| Type | Target | Tool |
|------|--------|------|
| Unit | `aliasing.py` | pytest |
| Unit | `prompts.build_user_prompt` 묶음 렌더 | pytest |
| Unit | `LLMToolSelector` 번호 해석 경로 | pytest + fake LLM |
| Unit | `CatalogCandidateReader` 서버 이름·설명 | pytest + fake repo |
| 회귀 | 일반 채팅 선별·파이프라인·모듈 경계 | pytest |
| Front | `SameServerSuggestions`, `ToolsStep` | Vitest + RTL |
| 실측 | 프로브 4종 × 10회, 화면 ③ | 스크립트 + 브라우저 |

### 8.2 Unit — aliasing

| # | 시나리오 | 기대 |
|---|---------|------|
| A-1 | 내부 2 + MCP 서버 2개 후보 | 묶음 순서 internal → 제목순, 번호 t1… 렌더 순서 |
| A-2 | 같은 후보 두 번 | 같은 번호 배정 |
| A-3 | resolve `["t2", " T3 ", "t99", "internal:a"]` | t2·t3 실제 id, t99·internal:a 그대로 |
| A-4 | 서버 이름 없음 | title "MCP 도구 1" 등 결정적 |
| A-5 | 중복 tool_id | 첫 번째만 |
| A-6 | display_name | MCP 는 마지막 조각, 내부는 name |

### 8.3 Unit — prompts·selector·reader

| # | 시나리오 | 기대 |
|---|---------|------|
| P-1 | 묶음 렌더 | `[제목] 설명` 머리말, `- tN | 이름 | 요약` 줄, 서버 설명 120자 절단 |
| P-2 | 시스템 프롬프트 | 번호만 출력·조회 도구 규칙 포함, 서버 이름 하드코딩 없음 |
| S-1 | fake LLM `{"tool_ids":["t1","t3"]}` | 실제 id 로 kept, reason None |
| S-2 | fake LLM 실제 id 출력 | 그대로 kept |
| S-3 | fake LLM `["t99"]` | EMPTY_SELECTION, dropped=["t99"] |
| S-4 | required + 번호 | merge 계약 유지 |
| R-1 | 서버 repo 있음 | MCP 후보에 server_name·server_description |
| R-2 | 서버 repo 예외 | warning, 이름 없이 후보 반환 |
| C-1 | config 기본값 | top_k 12 |

### 8.4 Front

| # | 시나리오 |
|---|---------|
| F-1 | MCP 도구가 카드에 있으면 그 서버 형제 수가 버튼에 보이고 처음엔 접혀 있다 |
| F-2 | 펼쳐서 체크하면 onToggle(toolId) |
| F-3 | 형제 0개·내부 도구만·locked 면 렌더 안 함 |
| F-4 | ToolsStep 통합: 추천 도구 아래 묶음 표시 |

### 8.5 실측

- 프로브(scratchpad `selector_baseline.py` 를 새 셀렉터로) 4종 × 10회: 형식 오류 0, 평균 재현율 ≥ 0.9, ③ ≥ 0.8, 추천 ≤ 12, ①④ 추천 수 기준선 +2 이내. 입력 토큰 +50% 이내.
- 화면 위저드 ③ 1회: 추천 카드 + 같은 서버 묶음 펼쳐 get_quote 켜기.

---

## 9. Clean Architecture

| Component | Layer | Location |
|-----------|-------|----------|
| AliasBook·build_alias_book | Domain | `src/domain/tool_selection/aliasing.py` |
| ToolCandidate.server_description | Domain | `src/domain/tool_selection/schemas.py` |
| 프롬프트 렌더 | Infrastructure | `src/infrastructure/tool_selection/prompts.py` |
| 번호 해석 결선 | Infrastructure | `src/infrastructure/tool_selection/llm_tool_selector.py` |
| 서버 이름 채움 | Infrastructure | `src/infrastructure/agent_create_pipeline/adapters.py` |
| 조립 | API | `src/api/main.py` |
| 같은 서버 묶음 | Front | `idt_front/src/pages/AgentCreateEntryPage/components/SameServerSuggestions.tsx` |

`adapters.py` 가 `src/domain/mcp_registry` 인터페이스를 새로 import 한다 — tool_selection 모듈 경계 테스트에 영향 없음(소비자 쪽 import). `aliasing.py` 는 tool_selection 도메인 내부 파일.

---

## 10. Coding Convention Reference

- 백엔드: 함수 40줄·if 2단 이하, logger 사용, 설정값 하드코딩 금지, ruff 는 바뀐 파일만.
- 프론트: 런타임 상수 export 는 `src/types/*.ts`, prettier 금지, 테스트 `--no-file-parallelism`.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/tool_selection/aliasing.py            (신규)
idt/src/domain/tool_selection/schemas.py             (server_description)
idt/src/infrastructure/tool_selection/prompts.py     (시스템 프롬프트·묶음 렌더)
idt/src/infrastructure/tool_selection/llm_tool_selector.py (번호 해석)
idt/src/infrastructure/agent_create_pipeline/adapters.py   (서버 이름·설명)
idt/src/infrastructure/config/agent_create_pipeline_config.py (top_k 12)
idt/src/api/main.py                                   (server_repository 결선)
idt/tests/domain/tool_selection/test_aliasing.py      (신규)
idt/tests/infrastructure/tool_selection/…             (prompts·selector 보강)
idt/tests/infrastructure/agent_create_pipeline/…      (reader)
idt_front/src/pages/AgentCreateEntryPage/components/SameServerSuggestions.tsx (+test)
idt_front/src/pages/AgentCreateEntryPage/components/ToolsStep.tsx
```

### 11.2 Implementation Order

1. aliasing(domain) + ToolCandidate 필드 → 2. prompts + selector → 3. reader + main + config → 4. 프론트 묶음 → 5. 실측·회귀.

### 11.3 Session Guide

| Module | Scope key | 내용 | 예상 |
|--------|-----------|------|------|
| 도메인 번호·묶음 | `module-1` | aliasing.py, ToolCandidate.server_description, A-1~6 | 10-15 |
| 셀렉터 | `module-2` | prompts 묶음 렌더·시스템 프롬프트, selector 해석, P·S 테스트, 일반 채팅 회귀 | 15-20 |
| 파이프라인 후보 | `module-3` | reader 서버 이름·설명, main 결선, top_k 12, R·C 테스트 | 10-15 |
| 프론트 | `module-4` | SameServerSuggestions + ToolsStep, F-1~4 | 15-20 |
| 실측 | `module-5` | 프로브 4종 × 10, 화면 ③, 전체 회귀 | 15-20 |

Recommended sessions: ① module-1·2 ② module-3·4 ③ module-5 + analyze.

---

## 12. v0.2 구현 반영 (Do·Check 결과)

구현과 다른 부분은 아래가 우선한다.

| 항목 | v0.1 | v0.2 (구현) | 이유 |
|------|------|-------------|------|
| §5.1 props | `selectedIds`·`locked` 포함 | `visibleIds`·`catalogTools`·`onToggle` 만, locked 는 부모 ToolsStep 이 `!locked` 로 숨김 | 선택된 도구는 visibleIds 에 있어 형제에서 빠짐 — 체크박스는 항상 해제 상태 |
| §3.5 서버 저장소 | cipher 없이 | `cipher=_mcp_cipher()` | 없으면 신원 헤더 서버마다 위저드 호출 때 "identity_config unreadable" ERROR(module-5 실측) |
| §3.5 request_id | `find_all_active(request_id)` | 리더 상수 request_id | 후보 리더 포트에 request_id 없음 |
| §4 API | 변경 없음 | `GET /api/v1/tool-catalog` 응답 항목에 `mcp_server_name: str \| None` 추가(ListToolCatalogUseCase 선택 인자 server_repository) | module-5 화면에서 묶음 제목이 UUID — 프론트 타입에만 있고 백엔드가 채우지 않던 기존 계약 어긋남 해소. 조회 실패 시 이름 없이 응답 |

이월: 비활성 서버에 속한 도구가 카탈로그에 남은 경우 이름 없는 묶음으로 표시(G-7).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 초안 — C안, 시제품 V2(번호 + 서버 묶음, 설명 200자) 채택, top_k 12, 같은 서버 접힌 묶음 | 배상규 |
| 0.2 | 2026-12-07 | §12 구현 반영 — props 축소·cipher 전달·도구 목록 응답 mcp_server_name | 배상규 |
