# direct-answer-grounding-policy Completion Report

> **Summary**: 시장 분석 직답 실행의 근거 판정(gpt-4o)을 매수·매도 판단에만 남기고, 판정 결과를 실행 기록에 남겼다.
>
> **Project**: sangplusbot (idt 백엔드)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Completed (Static Match 97.2%, SC 6/6)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|------|------|
| Feature | direct-answer-grounding-policy |
| 기간 | 2026-11-30 ~ 2026-12-01 (Plan → Design → Do module-1~4 → Check → 회차 실측) |
| 브랜치 | `feature/direct-answer-grounding-policy` (worktree `wt/direct-answer-grounding-policy`) |
| 출발점 | reference-direct-answer(#167) 회차 실측: 판정이 회차 비용의 53%, 회차 비용 +43% |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Static Match | 97.2% (Structural 100 / Functional 96 / Contract 97) |
| Success Criteria | 6/6 |
| 회귀 | 전체 14,723 passed, 실패 61건 = 기준 목록과 동일(신규 0) |
| 회차 실측 | 272: 판정 3회(매수 판단만), 회차 LLM 비용 **$0.904** |

### 1.3 Value Delivered

| 관점 | 내용 |
|------|------|
| **Problem** | 직답 경로 도입 후 시장 분석 역할 실행 28건이 모두 근거 판정(gpt-4o)을 탔다. 판정이 회차 비용의 53%($0.88)였고 효용은 기록되지 않았다. |
| **Solution** | 내부 전용 `direct_answer_grounding` 필드와 필수 포트 인자 `grounding` 으로 실행 단위 판정을 켜고 끈다. 역할 표 `AgentRole.grounding_roles()` = 매수·매도 판단. 판정 결과는 `direct_answer` step 요약 첫 줄에 남긴다. |
| **Function/UX Effect** | 회차 LLM 비용 $1.66 → **$0.904(−45%)**, 직답 이전(214, $1.12)보다도 −19%. 판정 호출 28 → 3. 섹션 토큰 중앙값 9.6k~12.6k → 5.4k~8.0k. |
| **Core Value** | 판정 효용을 처음으로 실측했다 — 매수 판단 3건 모두 지적 1건씩이었지만 JSON 블록 안이라 출력은 바뀌지 않았다. 다음 결정(판정 활용 방식)을 데이터로 내릴 수 있다. |

## 1.4 Success Criteria Final Status

| SC | 기준 | 결과 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 호출이 매수·매도 실행에만 | ✅ | 회차 272 hallucination_check 3회 = 매수 판단 3건, 나머지 25건 `reason=off` |
| SC-2 | 3종목 회차 LLM 비용 ≤ $0.95 | ✅ | $0.904 |
| SC-3 | 판정 결과가 실행 기록에 | ✅ | 28/28 direct_answer step 요약이 `grounding=` 으로 시작 |
| SC-4 | 매수 판단 파싱 실패 0 | ✅ | 3/3 정상 |
| SC-5 | 판정 옵션 외부 차단 | ✅ | HTTP 드롭·OpenAPI 미노출·호출자 AST 계약(어댑터 1곳) |
| SC-6 | 플래그 미사용 경로 회귀 0 | ✅ | 전체 스위트 신규 실패 0, 채팅 final_answer 의미 동일 |

**Overall: 6/6**

## 1.5 Decision Record Summary

| 결정 | 단계 | 결과 |
|------|------|------|
| 판단 역할만 판정 + 효용 기록 | Plan | 따름 — 비용 −45%, 효용 첫 실측 |
| 대상 = 매수·매도 | Plan | 따름 — 회차 272 에는 보유 종목이 없어 매도 판단 실행 0 |
| 역할 표는 코드 기본값 | Plan | 따름 — DB·화면 변경 0 |
| C안(bool 필드 + 도메인 역할 표 + 필수 포트 키워드) | Design | 따름 — 호출 지점 누락이 TypeError 로 드러남(Red 84건으로 확인) |
| 판정 결과는 step 요약 첫 줄 | Design | 따름 — 1024자 절단에도 남음 |
| Minor 정리 후 실측 | Check | G1·G2 수정, G3 문서화 |

---

## 2. Related Documents

| Phase | Document |
|-------|----------|
| Plan | direct-answer-grounding-policy.plan.md |
| Design | direct-answer-grounding-policy.design.md v0.2 |
| Check | direct-answer-grounding-policy.analysis.md v0.3 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|----|------|:----:|
| FR-01 | 내부 전용 판정 옵션(기본 on) | ✅ |
| FR-02 | 옵션 off ⇒ 생성 1회, 판정 0 | ✅ |
| FR-03 | 앱 설정 off ⇒ 옵션과 무관하게 판정 없음 | ✅ |
| FR-04 | HTTP·OpenAPI·WS 차단, 어댑터 1곳 | ✅ |
| FR-05 | step 요약에 판정 결과 | ✅ |
| FR-06 | 매수·매도만 on | ✅ |
| FR-07 | 포트 인자·호출 지점 5곳 명시 | ✅ (필수 키워드) |
| FR-08 | off 도 기록 | ✅ |

### 3.3 Deliverables

| 구분 | 파일 |
|------|------|
| 신규 | `domain/hallucination/grounding_outcome.py` |
| 수정(코어) | `schemas.py`, `run_agent_use_case.py`, `workflow_compiler.py`(`_generate_direct_answer`·`_direct_grounding_skip`·`_run_grounded` 공용 추출·`_grounding_outcome`), `direct_answer_node.py` |
| 수정(시장 분석) | `value_objects.py`(`grounding_roles`), `ports.py`, `pipeline.py`·`judgement.py`·`positions.py`·`journal.py`·`macro_brief.py`, `adapters/agent_runner.py` |
| 테스트 | T1~T14 + G1·G2 회귀 + FakeRunner 필수 `grounding` |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 내용 |
|------|------|
| **매수 판단 판정 효용** | 회차 272 매수 3건 모두 `high=1 stripped=0` — 판정이 지적한 주장이 전부 ```json 블록 안이라 출력이 바뀌지 않음. 회차당 $0.13 이 출력에 반영되지 않는다. 후보: ① 지적을 판단 기록(근거 품질 플래그)에 남겨 활용 ② 표본 누적 후 판정도 끔 ③ JSON 필드 단위 재작성 |
| 매도 판단 실측 | 회차 272 에 보유 종목이 없어 매도 판단 미실행 — 보유 종목이 생긴 회차에서 확인 |
| G4·G5 | 판정 생략 경로 생성 호출 INTERNAL_LLM_TAG 없음(관찰), 추적기 경유 끝단 테스트 없음(실측으로 확인됨) |
| master 상시 실패 2건 | pii `test_boundary_contract`, tool_selection `test_module_boundaries`(이 변경 무관, 이월 유지) |

---

## 5. Quality Metrics

| 지표 | 값 |
|------|----|
| Static Match | 97.2% |
| Critical / Important | 0 / 0 |
| Minor | 5 (G1·G2 수정, G3 문서화, G4·G5 기록) |
| 회차 비용 | $1.66 → $0.904 |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 지난 사이클의 이월 항목을 실측 수치로 시작해 범위가 명확했다(비용 53% → 판정 대상 축소).
- 포트 인자를 필수 키워드로 둬서 호출 지점 5곳이 빠짐없이 바뀌었다 — 누락은 테스트 Red(84건)로 드러났다.
- 판정 결과를 기록하자 "판정이 지적은 하지만 출력은 안 바꾼다"는 사실이 첫 회차에서 바로 보였다.

### 6.2 What Needs Improvement (Problem)

- 첫 회차 실측(271)이 브랜치 서버가 아닌 master 서버에서 돌아 한 번 더 돌려야 했다 — 실측 전 서버의 코드 출처를 확인할 것.
- 전체 스위트가 한 번 42%에서 멈췄다(재실행 시 정상, 원인 미확인).

### 6.3 What to Try Next (Try)

- 실측 요청 전에 8000 포트 프로세스의 실행 경로(worktree 여부)를 먼저 확인한다.
- 판정 같은 품질 장치는 "지적 수"와 "실제 반영 수"를 함께 기록한다 — 둘이 다르면 비용만 드는 장치다.

---

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR·머지
- [ ] 메인 dev 서버 복귀(worktree 서버 종료)
- [ ] `/wiki update` 후보: 근거 판정 루프(판정 대상 역할·결과 기록·효용 관찰), 시장 분석 개요(역할별 판정)

### 8.2 Next PDCA Cycle

| 항목 | 우선 |
|------|------|
| 매수 판단 판정 효용 활용 또는 제거 | Medium |
| 매도 판단 판정 실측(보유 종목 회차) | Low |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-01 | 완료 보고 — Static 97.2%, SC 6/6, 회차 272 $0.904, 판정 효용 관찰 | 배상규 |
