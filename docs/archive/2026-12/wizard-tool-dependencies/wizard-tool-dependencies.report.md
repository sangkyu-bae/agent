# wizard-tool-dependencies Completion Report

> **Status**: Complete (화면 확인 2건 이월)
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Completion Date**: 2026-12-09
> **PDCA Cycle**: Plan v0.2 → Design v0.1(C안) → Do module-1~5 → Check 91.75% → Act-1 96.0%
> **Implementation**: worktree `../wt/wizard-tool-dependencies` (feat/wizard-tool-dependencies, base 24bd5805, 미커밋)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 위저드·Fix 탭·역할 분담·프롬프트 생성기의 도구 id 왕복과 도구 의존성 보완 |
| Start Date | 2026-12-08 |
| End Date | 2026-12-09 |
| Duration | 2일 |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 96.0% (v0.1 91.75% → Act-1)     │
├─────────────────────────────────────────────┤
│  ✅ Success Criteria: 6 / 7 (SC-3 이관 제외)   │
│  ⚠️ Partial:          1 (SC-2 종목코드 입력)   │
│  ❌ Not met:          0                       │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | LLM 이 도구 id(`mcp:{서버UUID}:{도구}`)를 옮겨 적다 서버 UUID 를 틀려 추천·초안이 버려졌고, Fix 탭은 도구를 말없이 뺐으며, 프롬프트 생성기는 도구 인자를 몰라 "종목명으로 조회" 같은 틀린 지침을 썼다. 역할 분담은 결과물 도구를 하위에 배정할 수 있었다 |
| **Solution** | 도구 id 대신 짧은 번호(t1…)를 composer·planner·역할 계획기·프롬프트 생성기 4곳에 보이고 서버가 원래 id 로 되돌린다. 번호 대신 틀린 id 를 써도 도구 이름이 후보 중 하나뿐이면 보정한다. Fix 탭 유실 보정, 카탈로그 인자 요약(V120), action 분류 도구 상위 고정과 "직접 사용" 표시를 더했다 |
| **Function/UX Effect** | E2E ③ 요청 도구 단계 5회 모두 `get_financials` 포함·버려진 id 0. Fix "프롬프트만" 요청 후 도구 7→7, "X 빼줘" 는 "빠진 도구: X" 안내. 역할 제안 4회 모두 문서생성기 상위. 생성 지침 입력 안내가 `symbol — 국내 6자리 종목코드 (예: "005930")`. 실행 보고서 재무 표에 매출 333.6조·영업이익 43.6조 |
| **Core Value** | 에이전트 소유자가 고른 도구가 저장·실행까지 그대로 이어진다. 모델이 긴 id 를 정확히 베끼는 능력에 기대지 않는다 |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---------|:------:|----------|
| SC-1 | E2E ③ 위저드 도구 단계 5회 `get_financials`·버려진 id 0 | ✅ | 인프로세스 실측 5/5, `unknown_tool_ids` 0 |
| SC-2 | 위저드 → 저장 → 실행 보고서 재무 장에 매출·영업이익 수치 | ⚠️ | "삼성전자(005930)" 실행 보고서 표에 3개년 매출·영업이익. 종목명만이면 DART `find_corp` 가 6자리 코드만 받아 코드 되묻기(이름→코드 도구 부재, 범위 밖) |
| SC-3 | 선별기 A/B | — | tool-recommendation-coverage 로 이관(Plan FR-03) |
| SC-4 | Fix "프롬프트만" 후 도구 수 유지 | ✅ | 실측 7→7 2회, 되살림 경로는 T-12 |
| SC-5 | Fix "X 빼줘" → 빠짐 + "빠진 도구: X" | ✅ | 실측 notes "빠진 도구: get_price_history", T-13 |
| SC-6 | 역할 분담에서 결과물·변환 도구가 하위에 없음 | ✅ | T-15 + 실런 7회 모두 문서생성기 상위, `direct_tool_ids`=find_corp·collect_price_history |
| SC-7 | 프롬프트가 "6자리 종목코드" 안내 | ✅ | Act-1 후 재동기화, 지침 입력 안내가 인자 요약 그대로 |
| SC-8 | 같은 이름 두 서버면 보정 안 함 | ✅ | T-3 |

**Success Rate**: 6/7 충족 + 1 부분(SC-3 이관 제외)

## 1.5 Decision Record Summary

| Source | Decision | Followed | Outcome |
|--------|----------|:--------:|---------|
| [Plan v0.2] | 새 별칭 모듈 없이 `aliasing.py` 재사용·확장 | ✅ | 4곳이 같은 모듈. 출력 문장 번호 치환도 같은 모듈에 추가 |
| [Plan] | 이름 보정은 후보 중 이름이 하나뿐일 때만 | ✅ | T-2·T-3, 실측 보정 경고 0건(번호 사용이 정착) |
| [Design] | C안(균형안) | ✅ | 구조 일치 95% |
| [Design] | auto_agent_builder 제외(고정 내부 도구 4개) | ✅ | 변경 없음 |
| [Design] | 인자 요약은 동기화 때 카탈로그 저장(V120), sync 소유 값이라 UPDATE 도 SET | ✅ | MCP 60개 중 54개 저장. 단 inputSchema 에 설명이 없는 서버가 있어 Act-1 로 docstring `Args:` 보충 추가 |
| [Design] | 결과물 판정 = 기존 `_OUTPUT_TOOL_IDS` + 카탈로그 `category=="action"`, 도구명 하드코딩 추가 없음 | ✅ | T-15, 실런 |
| [Design] | `RolePlan.direct_tool_ids` → 역할 카드 "직접 사용" | ✅ | API·타입·RolesStep 연결, 화면 확인은 이월 |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [wizard-tool-dependencies.plan.md](../../01-plan/features/wizard-tool-dependencies.plan.md) | ✅ v0.2 |
| Design | [wizard-tool-dependencies.design.md](../../02-design/features/wizard-tool-dependencies.design.md) | ✅ v0.1 (v0.2 반영 항목 §8.1) |
| Check | [wizard-tool-dependencies.analysis.md](../../03-analysis/wizard-tool-dependencies.analysis.md) | ✅ v0.2 |
| 출발점 | [nl-agent-builder-issues-2026-12-07.md](../../03-analysis/nl-agent-builder-issues-2026-12-07.md) | A-4·A-5·A-6 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|----|-------------|:------:|-------|
| FR-01 | 후보 → 결정적 번호표 | ✅ | 기존 `build_alias_book` 재사용 |
| FR-02 | 해석 순서 ① 번호 ② 후보 id ③ 이름 유일 보정 ④ 원문 | ✅ | `AliasBook.resolve_with_name_fallback` |
| FR-03 | 선별기 별칭 | — | 이전 사이클로 이관 |
| FR-04 | composer·planner 번호 표기·해석 | ✅ | workers·matched_tool_ids·tool_hints·현재 설정·계획 힌트 |
| FR-05 | 역할 계획기·프롬프트 생성기 번호 표기 | ✅ | auto_agent_builder 는 Design 에서 제외 |
| FR-06 | Fix 탭 유실 보정 + 제거 의도 판정 | ✅ | "유지한 도구"/"빠진 도구" 안내 |
| FR-07 | 프롬프트 생성기 인자 요약 | ✅ | V120 + 동기화 저장 + docstring `Args:` 보충(Act-1) |
| FR-08 | 결과물·변환 도구 상위 고정 | ✅ | category=="action" parent_only |
| FR-09 | 미배정 수집 도구 "직접 사용" 표시 | ✅ | RolesStep, 화면 확인 이월 |

### 3.2 Non-Functional

| Item | Target | Achieved | Status |
|------|--------|----------|:------:|
| 기존 경로 회귀 | 신규 실패 0 | api 1380/24(전부 master 상시), 비 api 14,779/36(master 30 + 샘플 부재 6), Act-1 후 관련 658 + API 131 passed | ✅ |
| 경계 계약 | 선언된 소비자만 tool_selection import | composer·planner·prompt adapter·prompts 선언 | ✅ |
| 프론트 | lint·tsc 신규 오류 0 | RolesStep 10 passed | ✅ |

### 3.3 Deliverables

| Deliverable | Location |
|-------------|----------|
| 별칭 확장(이름 보정·공용 렌더·문장 번호 치환) | `idt/src/domain/tool_selection/aliasing.py` |
| composer·planner | `idt/src/application/agent_composer/composer.py`, `planner.py` |
| Fix 보정 | `idt/src/domain/agent_composer/policies.py`, `compose_agent_use_case.py` |
| 역할 규칙 | `idt/src/domain/agent_create_pipeline/roles.py`, `application/agent_create_pipeline/use_case.py`, `infrastructure/agent_create_pipeline/role_planner.py`·`adapters.py` |
| 인자 요약 | `idt/db/migration/V120__tool_catalog_args_summary.sql`, `domain/tool_catalog/args_summary.py`, 카탈로그 entity·model·repository, `sync_mcp_tools_use_case.py` |
| 프롬프트 생성기 | `domain/prompt_composer/schemas.py`, `infrastructure/prompt_composer/repository.py`·`prompts.py`·`adapter.py` |
| API·프론트 | `interfaces/schemas/agent_pipeline.py`, `agent_pipeline_router.py`, `idt_front/src/types/agentPipeline.ts`, `RolesStep.tsx` |
| 테스트 | 신규 13개 파일 + 기존 6개 수정(T-1~17 + 문장 번호 치환 + Act-1) |

변경 규모: 추적 파일 29개(+674/−110) + 신규 파일.

---

## 4. Incomplete Items

### 4.1 Carried Over

| Item | Reason | Priority |
|------|--------|----------|
| 화면 확인: 역할 카드 "직접 사용:" 줄, Fix 탭 notes | 서버를 worktree 코드로 재기동해야 함 | Medium |
| 종목명 → 6자리 코드 도구 | SC-2 조건. 등록 도구 중 이름 검색 없음(DART `find_corp` 는 코드만) | High(별도 사이클) |
| M-3·M-4 묶음 머리말 서버 이름·설명 | composer·prompt adapter 가 server_name/description 미전달("MCP 도구 N") | Low |
| M-2 되살림 상한 안내 중복, M-6 제거 의도 정규식 넓음 | 보수적 방향이라 손실 없음 | Low |
| 설계 문서 v0.2 갱신 | 번호 치환 결함 수정·Args 보충·ToolMeta 위치·Fix 보정 분리 반영 | Low |
| 배포 | V120 → 백엔드 → 프론트, 배포 후 MCP 전체 동기화 1회(인자 요약 채움) | — |

### 4.2 Cancelled

| Item | Reason |
|------|--------|
| auto_agent_builder 별칭화 | 고정 내부 도구 4개·짧은 이름뿐이라 효과 없음(Design 결정) |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Metric | v0.1 | Final |
|--------|:----:|:-----:|
| Structural | 95% | 95% |
| Functional | 90% | 97% |
| Contract | 100% | 100% |
| Runtime | 85.7% | 92.9% |
| **Match Rate** | 91.75% | **96.0%** |

### 5.2 Resolved Issues

| Issue | Resolution | Result |
|-------|------------|:------:|
| 출력 문장에 번호 누출("현재가는 t6 도구를 사용하여", 번호도 틀림) — module-5 실측 발견 | `rename_aliases_in_text`/`rename_aliases_in` 를 역할 계획기·composer·프롬프트 생성기 출력에 적용 | ✅ 재실측 누출 0 |
| I-1 인자 요약이 타입뿐(KIS·DART 는 설명을 docstring 에만 둠) | 도구 설명의 `Args:` 절로 빈 설명 보충 | ✅ SC-7 충족 |
| M-5 planner `plan_summary` 번호 노출 가능 | planner 출력에도 번호 치환 | ✅ |

---

## 6. Lessons Learned

### 6.1 What Went Well
- 인프로세스 실측(TestClient + 실 DB·LLM·MCP)을 Do 마지막 모듈로 둔 덕에 단위 테스트가 못 잡은 결함 2건(문장 번호 누출, 인자 설명 부재)을 Check 전에 찾았다.
- 결과물 판정을 도구명이 아닌 카탈로그 `category` 로 둬서 코드에 새 도구명을 적지 않았다.

### 6.2 What Needs Improvement
- 번호 표기를 도입할 때 "id 필드만 되돌리면 된다"고 봤는데, LLM 은 자유 문장에도 번호를 쓴다. 별칭을 보여 주는 곳에서는 구조화 출력 전체를 되돌리는 것이 기본값이어야 한다.
- 인자 요약 설계가 "inputSchema 에 설명이 있다"는 가정에 기댔다. 대상 서버 실데이터를 Design 단계에서 한 번 덤프해 봤으면 Act 없이 끝났다.
- SC-2 실측을 파이프라인 논스톱 생성으로 했는데, 위저드 실제 저장은 빌더 화면 경로였다. 실측 경로를 Plan 단계에서 화면 흐름과 맞춰 둘 것.

### 6.3 What to Try Next
- 별칭을 쓰는 새 LLM 호출은 `resolve_*` + `rename_aliases_in` 두 단계를 한 헬퍼로 묶어 빠뜨리지 않게 한다.

---

## 7. Next Steps

1. 화면 확인 2건(서버 재기동 후).
2. ~~커밋·PR~~ PR #275 머지(66ee5caa, 2026-12-09). 설계 문서 v0.2 갱신은 이월.
3. ~~`/pdca archive wizard-tool-dependencies`~~ 완료(`docs/archive/2026-12/wizard-tool-dependencies/`).
4. 다음 사이클 후보: 종목명→코드 도구(SC-2), nl-agent-builder-issues 의 남은 항목.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-09 | 완료 보고서 | 배상규 |
| 1.1 | 2026-12-09 | PR #275 머지·아카이브 반영 | 배상규 |
