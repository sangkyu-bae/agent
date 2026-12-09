# wizard-tool-dependencies Analysis Report

> **Analysis Type**: Gap Analysis (정적 + 실측)
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-09 (v0.2 Act-1 반영)
> **Design Doc**: [wizard-tool-dependencies.design.md](../02-design/features/wizard-tool-dependencies.design.md) (v0.1)
> **Plan Doc**: [wizard-tool-dependencies.plan.md](../01-plan/features/wizard-tool-dependencies.plan.md) (v0.2)
> **Implementation**: worktree `../wt/wizard-tool-dependencies` (feat/wizard-tool-dependencies, base 24bd5805, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 선별기 LLM 이 정답 도구를 고르고도 서버 UUID 를 틀리게 옮겨 적어(실측 3/3) 추천이 버려지고, 보고서 재무 장이 빈다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오·Fix 탭으로 에이전트를 만드는 사람) |
| **RISK** | 별칭 도입으로 기존 선별·초안 경로가 깨짐 / 이름 보정이 다른 도구로 잘못 연결 / Fix 탭 되살리기가 사용자의 제거 의도를 무시 |
| **SUCCESS** | E2E ③ 요청 위저드 도구 단계 5회 모두 `get_financials` 포함·버려진 id 0 / 실행 보고서 재무 장에 수치 / Fix "프롬프트만" 요청 후 도구 수 유지 / 역할 카드에서 결과물·변환 도구가 하위에 없음 |
| **SCOPE** | 백엔드: aliasing 이름 보정 + 4곳 별칭화 + Fix 유실 보정 + V120 args_summary + 역할 배정 규칙 / 프론트: 역할 카드 "직접 사용" |

---

## 1. 점수

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 95% | 설계 항목 31개 중 29개 일치. Fix 보정이 도메인 함수 1개가 아니라 domain 2개 + application 1개로 나뉨(M-1), 설계 문서의 `ToolMeta` 위치 오기(M-9) |
| Functional | 90% | 별칭 왕복·이름 보정·Fix 보정·parent_only/direct·인자 요약 저장 모두 실제 로직. 인자 요약이 대상 MCP 에서 타입만 나와 설계 목표 4 미달(I-1) |
| Contract | 100% | `RolePlan.direct_tool_ids` → `RolePlanOut` → 라우터 → `PipelineRolePlan.direct_tool_ids?` → RolesStep, V120 ↔ ORM ↔ 엔티티 ↔ 저장소(INSERT/UPDATE) ↔ ToolMeta 일치 |
| Runtime | 85.7% | 실측 가능한 SC 7개 중 충족 5, 부분 2(부분은 0.5) |

**Match Rate (v0.1)** = 95×0.15 + 90×0.25 + 100×0.25 + 85.7×0.35 = **91.75%**

### Act-1 이후 (v0.2)

| 축 | v0.1 | v0.2 | 변화 |
|---|:-:|:-:|---|
| Structural | 95% | 95% | — |
| Functional | 90% | 97% | I-1 해소(인자 설명 보충), M-5 해소 |
| Contract | 100% | 100% | — |
| Runtime | 85.7% | 92.9% | SC-7 ⚠️→✅ (충족 6, 부분 1) |

**Match Rate (v0.2)** = 95×0.15 + 97×0.25 + 100×0.25 + 92.9×0.35 = **96.0%**

---

## 2. Success Criteria

| SC | 판정 | 근거 |
|---|:-:|---|
| SC-1 도구 단계 5회 `get_financials`·버려진 id 0 | ✅ | 인프로세스 실측 5/5 포함, `unknown_tool_ids` 0 |
| SC-2 저장→실행 보고서 재무 수치 | ⚠️ | "삼성전자(005930)" 실행 보고서 표에 매출 333.6조·영업이익 43.6조. 종목명만이면 DART `find_corp` 가 6자리 코드만 받아 CORP_NOT_FOUND → 코드 되묻기(이름→코드 도구 부재, 범위 밖). 실측 에이전트는 담당 없는 평면 구성(위저드 실제 저장 경로는 빌더 화면) |
| SC-3 선별기 A/B | — | tool-recommendation-coverage 로 이관(Plan FR-03) |
| SC-4 Fix "프롬프트만" 후 도구 수 유지 | ✅ | 실측 7→7. 되살림 경로는 실런 미발동, T-12 로 검증 |
| SC-5 "X 빼줘" → 빠짐 + 안내 | ✅ | 실측 notes "빠진 도구: get_price_history", T-13 |
| SC-6 결과물·변환 도구 하위 없음 | ✅ | T-15 + 실런 4회: 문서생성기 상위, `direct_tool_ids`=find_corp·collect_price_history |
| SC-7 프롬프트가 "6자리 종목코드" 안내 | ✅ (Act-1) | v0.1 ⚠️(요약이 타입뿐) → Act-1 후 재동기화: get_financials 요약 `symbol — 국내 6자리 종목코드 (예: "005930") (필수); year — 사업연도 …`, 생성 지침 입력 안내가 `symbol — 국내 6자리 종목코드 (예: "005930")` |
| SC-8 같은 이름 두 서버면 보정 안 함 | ✅ | T-3 |

**Success Rate**: 충족 6 / 부분 1(SC-2) / 이관 1

---

## 3. 설계 결정 준수

| 결정 | 준수 | 근거 |
|---|:-:|---|
| C안: `aliasing.py` 확장, 새 별칭 모듈 없음 | ✅ | composer·planner·role_planner·prompt adapter 모두 같은 모듈 |
| auto_agent_builder 제외 | ✅ | 변경 없음 |
| V120, sync 소유 UPDATE SET(category 등 관리자 값은 SET 제외 유지) | ✅ | `tool_catalog_repository.py:69-76` |
| `_OUTPUT_TOOL_IDS` 유지 + `category=="action"` parent_only, 도구명 하드코딩 추가 없음 | ✅ | `roles.py:58-69, 106-119`, `use_case.py:344-347` |
| `direct_tool_ids` = 미배정 수집 도구 | ✅ | `roles.py:158-166` |
| 경계 계약 테스트 소비자 선언 | ✅ | `test_module_boundaries.py:118-119` (+ prompt adapter·prompts) |

---

## 4. 갭 목록

### Critical
없음.

### Important

| ID | 갭 | 근거 | 권장 |
|---|---|---|---|
| I-1 ✅ Act-1 | 인자 요약이 대상 MCP(KIS·DART)에서 타입만 나옴 — 설계 목표 4 미달 | `domain/tool_catalog/args_summary.py:37-43` 는 inputSchema `description` 이 없으면 type 만 쓴다. KIS·DART 는 인자 설명을 docstring `Args:` 절에만 둬 FastMCP inputSchema 에 description 이 없다. 동기화 후 MCP 60개 중 54개 저장, 내용은 타입뿐. 생성 지침에 "symbol — string (필수)" 가 그대로 붙는 노이즈도 관측 | (a) `summarize_input_schema` 가 도구 설명의 `Args:` 절로 빈 설명을 보충(코드, 이 저장소 안에서 해결) / (b) agent_mcp 인자에 `Annotated[..., Field(description=)]` 추가 후 재동기화(데이터, 별도 저장소) |

### Minor

| ID | 갭 | 근거 |
|---|---|---|
| M-1 | Fix 보정이 domain `has_removal_intent`·`find_lost_tools` + application `_restore_lost_tools` 로 분리(설계는 도메인 단일 함수) | `policies.py:66-84`, `compose_agent_use_case.py:370-409` |
| M-2 | 상한 여유만큼만 되살리고 나머지는 "빠진 도구" 안내 — clamp 안내와 겹쳐 두 번 안내될 수 있음 | `compose_agent_use_case.py:356-363, 393-408` |
| M-3 | composer·planner 묶음 머리말이 "MCP 도구 N"(server_name 미전달) | `composer.py:32-39` |
| M-4 | prompt adapter 머리말에 서버 설명 없음 | `prompt_composer/adapter.py:396-409` |
| M-5 ✅ Act-1 | 번호 치환이 planner 출력(`plan_summary`·`requirement_summary`·`tool_hints[].note`)엔 미적용 — `plan_summary` 는 사용자에게 노출 | `planner.py:144-148` |
| M-6 | 제거 의도 정규식이 넓음("빼곡히" 등) — 오탐 시 되살리지 않고 안내(보수적) | `policies.py:10` |
| M-7 | 한글 바로 뒤 `t2` 도 번호로 치환(후보 범위 안 번호만) | `aliasing.py:236-238` |
| M-8 | `render_alias_lines` 시그니처가 설계와 다름(`header_description` 추가, `extra` 인자 형) | `aliasing.py:138-144` |
| M-9 | 설계 문서 오기: `ToolMeta` 는 `domain/prompt_composer/schemas.py` | 문서 갱신 |
| M-10 | ROLES 단계가 확정 에코 경로에서도 `list_active()` 1회 추가 조회 | `use_case.py:344-349` |

### 설계 밖 추가 (결함 수정)

| 항목 | 위치 | 비고 |
|---|---|---|
| 출력 문장 속 번호 → 도구 이름(`rename_aliases_in_text`·`rename_aliases_in`) | `aliasing.py:231-291`, 적용 `role_planner.py`·`composer.py._resolve_output`·`prompt_composer/adapter.py._resolve_guides` | module-5 실측에서 역할 지침에 "t6 도구" 가 남는 결함 발견 → 수정, 재실측 누출 0. 테스트 4개 파일. 설계 v0.2 에 반영 필요 |
| `ToolCandidate.category` + 파이프라인 어댑터 투영 | `tool_selection/schemas.py:37-41`, `adapters.py:63` | parent_only 판정 배선 |

---

## 4.1 Act-1 (2026-12-09)

| 갭 | 수정 | 근거 |
|---|---|---|
| I-1 | `summarize_input_schema(schema, doc)` — 스키마 설명이 없는 인자는 도구 설명의 Google 형식 `Args:` 절(`name:` / `name (type):`, 이어지는 줄 합침, `Returns:` 등에서 끝)로 보충, 인자당 80자. 우선순위 스키마 → Args → type. sync 가 `tool.description` 을 넘김 | `domain/tool_catalog/args_summary.py`, `sync_mcp_tools_use_case.py`; 테스트 4건(+sync 1). 재동기화 58건, KIS·DART 요약에 실제 설명 |
| M-5 | planner 출력에 `rename_aliases_in(book, output)` | `planner.py`; `TestPlannerAliasText` |

재실측(`wtd_m5b.py`): 역할 제안 3회 번호 누출 0·direct 동일, 프롬프트 번호 누출 0, Fix 도구 7→7.

## 5. 테스트

- T-1~T-17 17/17 존재·통과.
- 회귀: 관련 묶음 502 passed + API 131 passed(module-5 수정 후) → Act-1 후 관련 658 passed(실패 1 = master 상시 경계 테스트) + API 131 passed. module-4 시점 전체: api 1380 passed / 24 failed(모두 master 상시), 비 api 14,779 passed / 36 failed(master 30 + blueprint 샘플 부재 6).
- 프론트: RolesStep 10 passed, eslint·tsc 신규 오류 0.

## 6. 남은 일

1. ~~I-1 처리~~ → Act-1 완료.
2. 화면 확인 2건 — RolesStep "직접 사용:" 줄, Fix 탭 notes(서버를 worktree 코드로 재기동 필요).
3. 설계 문서 v0.2: 번호 치환 결함 수정·ToolMeta 위치·Fix 보정 분리 반영.
4. 이월 후보: 종목명→코드 도구(SC-2 조건), M-3·M-4(묶음 머리말 서버 이름·설명), M-2·M-6.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-09 | 최초 분석(gap-detector + module-5 실측), 91.75% |
| 0.2 | 2026-12-09 | Act-1: I-1(Args: 절 보충)·M-5(planner 번호 치환), 96.0% |
