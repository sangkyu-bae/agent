# reference-direct-answer Completion Report

> **Summary**: 참고 자료를 모두 받은 내부 호출(시장 분석 역할 11개)이 supervisor 라우팅 없이 에이전트 지침으로 바로 답을 쓰게 했다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Completed (Match Rate 96.0%, SC 7/8)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| Feature | reference-direct-answer |
| 기간 | 2026-11-30 (Plan → Design → Do module-1~3 → Check → 회차 실측) |
| 브랜치 | `feature/reference-direct-answer` (worktree `wt/reference-direct-answer`) |
| 변경 | 소스 13개(신규 2), 테스트 17개(신규 8), 문서 4개 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 96.0% (Structural 100 / Functional 93 / Contract 97) |
| Success Criteria | 7/8 충족 (SC-3 토큰 30% 절감 미달 — −20%) |
| 회귀 | 백엔드 전체 14,579 passed, 실패 61건은 기존 실패와 동일(신규 0) |
| 회차 실측 | 회차 270: 역할 실행 27/27 직답 경로, 섹션 18/18 done, 매수 판단 3/3 파싱 |

### 1.3 Value Delivered

| 관점 | 내용 |
|------|------|
| **Problem** | 시장 분석 역할 에이전트가 근거를 다 받고도 채팅용 supervisor 그래프로 돌았다. 런의 90~100%가 워커 0회 FINISH 였고, 답은 범용 final_answer 폴백이 썼다. 11-30 오전에는 아무도 답을 쓰지 않아 요청문이 답으로 저장됐다(섹션 24%). |
| **Solution** | 내부 전용 opt-in 플래그 `direct_answer` 로 compile 초입에서 노드 1개 그래프(`direct_answer → END`)를 돌려준다. 워커·MCP·supervisor 를 만들지 않고, 근거 판정은 참고 자료를 근거로 1회 한다. |
| **Function/UX Effect** | 회차의 모든 역할 실행이 한 경로로 고정됐다(27/27). 답변 생성 비용 −34%($1.12→$0.75), 섹션 토큰 −20%. 대신 처음 켜진 근거 판정(gpt-4o)이 $0.86 을 더해 회차 비용은 +43% 다. |
| **Core Value** | "자료를 다 받은 작성자"와 "무엇을 조회할지 고르는 에이전트"를 분리했다. 같은 에이전트를 채팅·빌더에서 부르면 기존대로 도구를 쓴다. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 결과 | 근거 |
|----|------|:----:|------|
| SC-1 | 직답 경로 1종 | ✅ | 회차 270 역할 실행 27/27 `prompt_guard → direct_answer → pii_masking` |
| SC-2 | 섹션 EMPTY 0건 | ✅ | 회차 270 섹션 18/18 done |
| SC-3 | 섹션 토큰 30%↓ | ❌ | −20%(258k→206k). 판정 호출 토큰이 절감분을 일부 상쇄 |
| SC-4 | 근거 판정 실제 실행 | ✅ | 회차 270 hallucination_check 27회 |
| SC-5 | 판단 파싱 실패율 같거나 낮음 | ✅ | 매수 판단 3/3 정상(이전 회차와 같음) |
| SC-6 | False 경로 회귀 0 | ✅ | 전체 스위트 신규 실패 0 |
| SC-7 | 플래그 외부 차단 | ✅ | 계약 테스트 + E3(HTTP 플래그 무시) |
| SC-8 | 답변 호출 purpose 분리 | ✅ | final_answer / hallucination_check 로 기록 |

**Overall: 7/8 (87.5%)**

## 1.5 Decision Record Summary

| 결정 | 단계 | 결과 |
|------|------|------|
| 호출자 opt-in 플래그(기본 False, HTTP 드롭, AST 계약) | Plan | 따름 — 외부 노출 0 |
| 역할 11개 전부 직답 | Plan | 따름 — 회차 27/27 |
| 근거 판정 유지 | Plan | 따름 — 그러나 이것이 비용 증가의 원인이 됨(§4) |
| C안 compile 조기 분기 | Design | 따름 — Check 에서 권한 필터 누수(G1) 발견·수정 |
| 코드 펜스 안 문장 제거 금지 | Design | 따름 — 실런에서 판단 JSON 보존 확인 |
| 판정 1회·재작성 없음 | Do(module-3 실측 후) | 재작성 시 토큰 +59% 실측 → 0회로 변경 |
| 판정 비용은 기록만 | Check(회차 실측 후) | 이번 사이클 범위 밖, 후속 후보 3건 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | [reference-direct-answer.plan.md](../01-plan/features/reference-direct-answer.plan.md) v0.2 |
| Design | [reference-direct-answer.design.md](../02-design/features/reference-direct-answer.design.md) v0.3 |
| Check | [reference-direct-answer.analysis.md](../03-analysis/reference-direct-answer.analysis.md) v0.3 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|----|------|:----:|
| FR-01 | `RunAgentRequest.direct_answer` 기본 False, False 면 기존 그래프 | ✅ |
| FR-02 | HTTP·WS 로 켤 수 없음 | ✅ |
| FR-03 | supervisor·워커 step 없이 답변 노드에서 종료 | ✅ |
| FR-04 | 지침 + 참고 자료로 작성, 폴백 블록 없음 | ✅ |
| FR-05 | 참고 자료를 근거로 판정 1회(v0.2) | ✅ |
| FR-06 | 판단 JSON 보존 — 펜스 보호 | ✅ |
| FR-07 | 플래그 호출자 1곳 AST 계약 | ✅ |
| FR-08 | 역할 11개 직답 | ✅ |
| FR-09 | 답변 호출 purpose 분리 | ✅ |
| FR-10 | 섹션 중복 도구 제거(신규 생성분) | ✅ |
| FR-11 | 토큰 상한·effort·모델은 에이전트 설정 | ⚠️ 모델·effort 는 따름, token_limit 검사 지점 없음(G2) |

### 3.3 Deliverables

| 구분 | 파일 |
|------|------|
| 신규 | `application/agent_builder/direct_answer_node.py`, `application/agent_run/purpose_scope.py` |
| 수정 | `workflow_compiler.py`(조기 분기·`_step_wrapper`·`_compile_direct`·final_answer purpose), `schemas.py`, `run_agent_use_case.py`, `grounded_generation.py`, `grounding_edit.py`, `value_objects.py`, `usage_callback.py`, `agent_runner.py`, `default_prompts.py` |
| 테스트 | T1~T17 + G1 회귀 테스트 + purpose_scope·판정 purpose·current_purpose |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 내용 |
|------|------|
| 근거 판정 비용 | 회차 비용 +43%($1.12→$1.61), 판정(gpt-4o)이 53%. 후보: ① 직답 판정 끄기(예상 −34%) ② 판단 역할만 판정 ③ 판정 효용(문장 제거 횟수) 측정 후 결정 |
| SC-3 | 섹션 토큰 −20% — 판정 정책 결정에 따라 재측정 |
| G2 | 직답 그래프 token_limit 검사 |
| G3 | `_collect_node_names` 에 direct_answer 추가(스트림 NODE 이벤트) |
| G6·G9·G10 | purpose 복원 경합(현재 실발생 경로 없음), 프롬프트 바이트 동일 테스트, 계약 테스트 우회 탐지 |
| 기존 매핑 에이전트 도구 | 로컬 섹션 에이전트 6개는 도구를 그대로 가짐(직답에선 영향 없음, 빌더 시험 시만) |

### 4.2 이번 변경과 무관하게 발견한 것

- master 상시 실패 2건 추가: `tests/application/pii_masking/test_boundary_contract.py::test_direct_chat_model_construction_matches_allowlist`(`hallucination/adapter.py` 3곳), `tests/infrastructure/tool_selection/test_module_boundaries.py`(`llm_tool_selector.py` → `domain.llm.message_content`). 원인 커밋 후보 `11d71fe`, `7cd0a00`.

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 지표 | 값 |
|------|----|
| Match Rate | 96.0% |
| Critical / Important | 0 / 0 (G1 수정) |
| Minor 남음 | 5 |
| 회차 경로 고정 | 27/27 |

### 5.2 Resolved Issues

| 이슈 | 해결 |
|------|------|
| 재작성 루프로 토큰 +59%(E1 14.5k→23.0k) | 직답 판정 1회(`DIRECT_ANSWER_GROUNDING_RETRIES=0`) → 11.1k |
| 판정 호출이 final_answer purpose 로 기록 | `purpose_scope(HALLUCINATION_CHECK)` |
| G1 권한 필터 안내가 직답 프롬프트에 누수 | 직답이면 필터 생략 + 테스트 |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 실측으로 시작했다: 역할별 30런 경로 집계가 "supervisor 판단은 맞지만 답 쓸 주체가 없다"는 원인을 바로 보여줬다.
- 인프로세스 실런(E1~E3)을 Do 안에서 돌려 재작성 루프 비용 문제를 머지 전에 잡았다.
- 저장된 근거(ma_evidence)로 참고 자료를 재조립해 유료 prefetch 없이 실런했다.

### 6.2 What Needs Improvement (Problem)

- Plan 에서 "근거 판정 유지"를 고를 때, 기존 경로에서 판정이 꺼져 있었다는 사실과 판정 모델 단가를 비용 추정에 넣지 않았다. 그래서 "유지"가 실제로는 "새로 켬"이었고 비용이 늘었다.
- SC-3 을 토큰으로만 정해 비용(모델 단가 차이)을 놓쳤다. gpt-4o 판정은 토큰보다 비용 비중이 크다.

### 6.3 What to Try Next (Try)

- 비용 SC 는 토큰과 달러를 함께 정하고, 모델별 단가를 Plan 에 적는다.
- "기존 기능 유지" 결정 전에 그 기능이 지금 실제로 도는지 실측한다.

---

## 8. Next Steps

### 8.1 Immediate

- [ ] PR 리뷰·머지
- [ ] 머지 후 메인 dev 서버 재기동(브랜치 확인용 worktree 서버 종료)
- [ ] `/wiki update` — 직답 경로·펜스 보호·판정 purpose 반영 후보(시장 분석 개요, supervisor 그래프 계약, 근거 판정 루프)

### 8.2 Next PDCA Cycle

| 항목 | 우선 |
|------|------|
| 직답 근거 판정 정책(끄기 / 판단 역할만 / 효용 측정) | High |
| master 상시 실패 2건 원인 확인 | Medium |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-11-30 | 완료 보고 — Match 96.0%, SC 7/8, 회차 270 실측, 판정 비용 이월 | 배상규 |
