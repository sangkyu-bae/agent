# wizard-role-subagents Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.1 ↔ 구현) + 실측(SC-1~6)
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규 (with Claude)
> **Date**: 2026-12-06
> **Design Doc**: [wizard-role-subagents.design.md](wizard-role-subagents.design.md)
> **Plan Doc**: [wizard-role-subagents.plan.md](wizard-role-subagents.plan.md)
> **구현 위치**: worktree `../wt/wizard-role-subagents` (branch `feat/wizard-role-subagents`, base 161edd81, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 담당을 나눠 달라는 요청이 서브에이전트로 만들어지지 않아 요청대로의 에이전트가 나오지 않음 |
| **WHO** | P2 에이전트 소유자(위저드로 복잡한 업무 에이전트를 만드는 사람) |
| **RISK** | ① 하위 일부만 저장되고 부모 실패(고아) ② 역할 계획이 도구를 잘못 배분 ③ 명시 없는 단순 요청까지 쪼갬 ④ 하위 실행으로 비용·지연 증가 ⑤ 서브에이전트 정책 우회 |
| **SUCCESS** | 삼성전자 요청에서 역할 카드 → 저장 1회로 하위 2개·부모 생성·참조, 실패 시 전부 롤백, 실행 시 위임해 보고서에 재무·시세 수치, 단순 요청 결과 불변, 회귀 0 |
| **SCOPE** | 위저드 `roles` 단계(백엔드) + `new_sub_agents` 같은 트랜잭션 생성 + 위저드 역할 카드·스튜디오 초안 표시(프론트) |

---

## Strategic Alignment Check

### Success Criteria Status

| SC | 결과 | 근거 |
|----|:----:|------|
| SC-1 삼성전자 명시 요청 → 하위 2(공시·재무=DART, 시세=KIS) + 부모 결과물 도구 | ✅ | API 실측 `m5_explicit.json`: role_plan explicit, 하위 2(DART 3·KIS 3), parent_tool_ids=[document_generator]. 화면에서도 역할 카드 렌더 확인 |
| SC-2 저장 1회로 하위 2 + 부모, 실패 주입 시 0건 | ✅ | 정상 저장: 하위 2(private, "부모 · 담당") + 부모 sub_agent 2(DB). 실패 주입: 422, 고아 0. 단위 `test_create_agent_new_sub_agents*.py` |
| SC-3 부모 실행 → 하위 위임, 보고서에 재무·시세 수치 | ✅ (1차 ❌ → 수정 후 ✅) | 1차: 재무 누락(하위가 마지막 메시지 1개만 반환). 수정(`sub_agent_result.py`) 후 run 3517b3c1 SUCCESS — 매출액 333.6조·영업이익 43.6조·자산/부채/자본총계, 시세 일봉. 당기순이익만 절단으로 누락. 6분56초·$0.75 (기준선 단일 $0.58) |
| SC-4 ① 규정 상담 → 역할 단계 생략, 결과 불변 | ✅ | `m5_loan.json`: roles skipped "역할 분담 요청 없음", prompt_ready |
| SC-5 담당 언급 없는 ③ → 제안 카드, [나누지 않기] = 기존과 동일 | ✅ | `m5_implicit.json`: suggested 2담당 → roles=[] → final 7개 그대로, role_plan null |
| SC-6 4담당 → 3개 이하 + 이유 | ✅ | `m5_four.json`: 3담당 + note "요청한 담당 4개 중 3개로 합쳤습니다 …" |

**6/6 충족.** SC-3 은 Do 중 발견한 기존 동작(하위 결과 1개만 반환)을 고친 뒤 충족.

### Decision Record Verification

| 결정 | 지켜졌나 | 비고 |
|------|:-------:|------|
| C안(파이프라인 ROLES 단계 + new_sub_agents 재귀 1단) | ✅ | 구조 그대로 |
| 명시 요청은 계획, 나머지는 제안(결과물 제외 도구 3↑ + 출처 2↑) | ✅ | `roles.py` decide |
| 결과물 도구는 부모 | ✅ (구멍 G-1) | 문서 검색 도구가 부모 전용 목록에 없음 |
| 하위 지침은 계획 LLM 1회 | ✅ (편차 G-3) | 프롬프트 생성기 모델이 아니라 도구 추천용 경량 모델(gpt-4o-mini) |
| 같은 세션 저장·롤백 | ✅ | 세션 경계 테스트 + 실측 고아 0 |
| 논스톱 경로 | ⚠️ 편차(의도) | ROLES 를 논스톱에서 제외(회귀 잠금). Design 은 논스톱 CREATE 도 new_sub_agents 를 채운다고 적음 → v0.2 반영 |

---

## 1. Analysis Overview

- 정적 분석: gap-detector(코드 읽기 전용) + 주요 지적 직접 재확인
- 실측: worktree 백엔드(8000 → 8020)에 위저드 왕복 4종 API, 저장·실패 주입·부모 실행 2회, 화면(`http://[::1]:5175`) 위저드→스튜디오

---

## 2. Gap Analysis

### 2.1 Match Rate Summary

| 항목 | 점수 |
|------|:----:|
| Structural (§11 파일·컴포넌트) | 97% |
| Functional depth (§3·§5·§6 동작) | 92% |
| API contract (§3.3/§4 ↔ 서버 ↔ 프론트) | 97% |
| Runtime (SC-1~6 실측, SC-3 당기순이익 절단 감점) | 95% |
| **Overall** = 97×0.15 + 92×0.25 + 97×0.25 + 95×0.35 | **95.1%** |

### 2.2 Gap List

| # | 심각도 | Design | 내용·근거 | 확인 |
|---|---|---|---|:-:|
| G-1 | **Important** | §3.2 D4 | `internal:internal_document_search` 가 부모 전용 목록(`roles.py:53-62`)에 없어 하위에 배정될 수 있다. 위저드 KB 는 부모에만 붙고(`wizardResultToForm.ts:46`) 하위 생성 요청엔 `tool_configs` 가 없다(`create_agent_use_case.py` `_create_new_sub_agents`) → KB 를 붙인 위저드에서 하위가 KB 없는 검색 도구를 받는다 | 직접 확인 |
| G-6 | Minor(→ 실패 가능) | §3.3 | 검증이 담당별 도구 수를 10개로 자르지 않는다(`roles.py:140-155`, `_clamp` 는 문자열만). 응답 `RoleIn.tool_ids` max 10, 저장 `NewSubAgentRequest.tool_ids` max 10 → 계획 LLM 이 한 담당에 11개↑ 배정하면 응답 직렬화 500 / 저장 422 | 직접 확인 |
| G-8 | Minor | §5.2 | 스튜디오 서브에이전트 선택 창 3개 상한이 "저장 시 생성" 초안을 세지 않는다(`SubAgentManagerModal.tsx:62`). 합계 3 초과는 서버 422 로 막히지만 저장 순간에야 안다 | 직접 확인 |
| G-2 | Minor | §3.4 | 논스톱 CREATE 는 new_sub_agents 를 채우지 않음(ROLES 논스톱 제외, `policies.py`) — 의도된 편차, Design v0.2 반영 | gap-detector |
| G-3 | Minor | §2.3 | 계획 LLM 이 도구 추천용 경량 모델(`main.py` `_build_pipeline_role_planner`) | gap-detector |
| G-4 | Minor | §3.2 D10 | roles=[] 에코 시 Design 은 "mode 유지 + 빈 담당", 코드는 plan None + skipped "나누지 않기". 결과 동일 | gap-detector |
| G-5 | Minor | §3.2 D2 | 출처 판정이 `mcp:{server}:` 접두만 인식(`roles.py:100-107`) | gap-detector |
| G-7 | Minor | §3.4 | 하위 생성 시 `viewer_role` 미전달 — 관리자 KB·그래프 권한이 하위에 적용 안 됨 | gap-detector |
| G-9 | Minor | §5.2 | 초안 필드명 `systemPrompt`(Design `instruction`), 주석 위치 어긋남(`agentBuilder.ts:29`) | gap-detector |
| T-1 | Minor | §8.3 | 롤백 테스트가 TestClient 경유가 아니라 UseCase+sqlite `session.begin()` 경계 테스트. 실측 실패 주입(422·고아 0)으로 보완 | 직접 |
| F-6 | Minor | §8.4 | "편집 저장엔 new_sub_agents 없음" 테스트 없음(생성 저장 테스트만) | gap-detector |

### 2.3 Design 에 없는 추가 (module-5 중 사용자 승인)

| 추가 | 내용 | 영향 |
|------|------|------|
| A-1 하위 결과 전체 전달 | `sub_agent_result.py` collect_sub_agent_answer: 하위 그래프 워커 산출 전부를 워커별 최신·첫 등장 순으로 이어 붙임(`workflow_compiler.py` `_wrap_sub_agent`) | 모든 서브에이전트에 적용, 길이 상한 없음 → 부모 입력 토큰 증가(실측 $0.57→$0.75, 첫 실행은 마지막 단계 실패라 직접 비교 불가) |
| A-2 의도 판정 실패 정지 | 위저드(stop 있음)에서 intent degraded → status `intent_failed`, 화면 "의도를 파악하지 못했어요" + [다시 시도]/[직접 만들기]. 논스톱·재사용 의도는 기존대로 | 새 status 값(additive), 위저드만 받음 |

---

## 3. Code Quality

- ruff: 바뀐 파일의 새 위반 0(남은 E501 1건·workflow_compiler 71건은 기존과 동일). 새 테스트의 한글 함수명 N802 는 기존 테스트 관례.
- tsc 오류 212 = master 동일, eslint 새 위반 0.
- 교훈: `ruff --fix --select I001` 도 workflow_compiler.py import 블록 전체를 재정렬 → 되돌리고 손으로 고침.

---

## 5. Test Coverage

| 그룹 | 상태 |
|------|------|
| R-1~R-12 (RoleSplitPolicy) | ✅ `test_roles.py` |
| P-1~P-6 (파이프라인) | ✅ `test_use_case_roles.py` (+ intent_failed 7건) |
| C-1~C-4 (CreateAgent) | ✅ `test_create_agent_new_sub_agents.py` |
| T-1 (롤백) | ⚠️ 세션 경계 테스트 + 실측 |
| F-1~F-7 (프론트) | ✅ F-6 편집 저장 케이스만 없음 |
| 회귀 | 백엔드 관련 2162·파이프라인 247 passed, 프론트 변경 영역 88파일 941 passed. 백엔드 전체 회귀는 별도 기록 |

---

## 6. 실측 중 발견 (이 사이클 범위 밖, 미수정)

1. 도구 선택기가 전체 tool_id 대신 서버 id/짧은 이름을 돌려 전부 버려짐(`empty_selection`) — 1회 관측
2. 추천 도구가 실행마다 달라 find_corp·get_financials·document_generator 누락 (E2E P1-4)
3. 그 구성에서 계획기가 MCP 변환 도구(html_to_docx)를 "보고서 담당" 하위에 배정, 미배정 수집 도구는 부모에 남음
4. 당기순이익 절단 — 하위 간 참고자료 4000자 절단 등 남은 상한
5. 화면 확인 환경: junction 공유 vite 캐시를 5173·5175 가 서로 재최적화 → 렌더러 멈춤. 런처에 `cacheDir` 분리 + `[::1]` 탭으로 해결

---

## 7. 권장 (Act 후보)

| 우선 | 항목 | 수정안 |
|:---:|------|--------|
| 1 | G-1 | `internal:internal_document_search` 를 부모 전용으로(검색 도구 설정은 에이전트별이라 부모가 갖는 것이 안전) + 테스트 |
| 2 | G-6 | 검증에서 담당별 도구를 10개로 자름 + 테스트 |
| 3 | G-8 | 선택 창 상한에 초안 수 포함 + 테스트 |
| 4 | A-1 | 이어 붙인 하위 결과 길이 상한(선택) |
| — | G-2·G-3·G-4·G-9·T-1 | Design v0.2 에 구현대로 반영 |

---

## 8. Act-1 결과 (2026-12-06, 사용자 선택 "G-1·G-6·G-8 수정")

| Gap | 수정 | 테스트 |
|-----|------|--------|
| G-1 | `roles.py` 부모 전용 목록에 `KNOWLEDGE_TOOL_ID`(`internal:internal_document_search`, `policies.py` 상수 재사용) 추가 → 문서 검색 도구는 항상 부모, 위저드 KB 설정과 함께 저장 | `test_roles.py::TestAct1::test_g1_document_search_stays_with_parent` |
| G-6 | `RoleSplitPolicy.MAX_TOOLS_PER_ROLE = 10`, `_clean_roles` 에서 담당별 도구를 10개로 자르고 넘친 도구는 부모로 | `test_roles.py::TestAct1::test_g6_tools_per_role_clamped_to_ten_rest_to_parent` |
| G-8 | `SubAgentManagerModal` 에 `reservedCount`(저장 시 생성 초안 수) 추가, 상한 = 기존 참조 + 초안, 안내 문구에 "(저장 시 생성할 초안 N개 포함)". `LeftConfigPanel` 이 `form.newSubAgents.length` 전달 | `SubAgentManagerModal.test.tsx` 2건 |

회귀:
- 백엔드 전체 15,943 passed / 56 failed. 같은 11개 파일을 master(36a8afec)에서 돌리면 55건이 똑같이 실패(stream·collection_router_embedding·general_chat·pymupdf4llm·parent_child_retriever·pii 경계 계약 등 기존 결함). **worktree 에만 있던 1건**은 `tool_selection/test_module_boundaries.py::test_only_declared_consumers_depend_on_it` — `role_planner.py` 가 domain VO `ToolCandidate` 를 import 하는 새 소비자 → 선언 목록에 사유와 함께 추가, 통과.
- 파이프라인·역할·저장 관련 215 passed, 프론트 변경 영역 941 passed(+2). 빌더 페이지 테스트는 부하 시 5초 시간 초과가 실행마다 다른 테스트에서 1~2건 → `--testTimeout=20000` 단독 46/46, master 44/44.

Act-1 후 점수: Structural 97 · Functional 96 · Contract 98 · Runtime 95 → **Overall 96.3%**.

남은 Minor(G-2·G-3·G-4·G-5·G-7·G-9·T-1·F-6)와 A-1 길이 상한은 Design v0.2 반영 또는 이월.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-06 | 최초 분석 (정적 + 실측) 95.1% | 배상규 |
| 0.2 | 2026-12-06 | Act-1(G-1·G-6·G-8) + 전체 회귀 비교, 96.3% | 배상규 |
