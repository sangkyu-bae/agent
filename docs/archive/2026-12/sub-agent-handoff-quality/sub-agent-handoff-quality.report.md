# sub-agent-handoff-quality Completion Report

> **Status**: Complete (E2E 재실측 1건 이월)
>
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Completion Date**: 2026-12-11
> **PDCA Cycle**: sub-agent-handoff-quality
> **출처**: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` 순서 3순위 (C-1·C-2·B-1/2)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 역할 분담(하위 에이전트) 경로의 전달 품질 — 참고자료 절단·하위 결과 무상한·없는 담당 |
| Start Date | 2026-12-10 |
| End Date | 2026-12-11 |
| Duration | 2일 (Plan → Design → Do module-1~5 → Check → Act-1) |
| 범위 | 백엔드(domain·application·infrastructure·main 배선) + 프론트(Fix 탭 타입·전송) |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 92.3% → 96.1% (Act-1)          │
├─────────────────────────────────────────────┤
│  ✅ Success Criteria:  7 / 7                 │
│  ✅ FR:               10 / 10                │
│  ⏸️ 이월:              E2E 재실측(R-2·R-3) 1건 │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 역할 분담 에이전트에서 하위에 넘기는 참고자료가 4,000자에서 잘려 재무 산출이 통째로 빠지고, 하위 결과가 상한 없이 부모에 쌓이며, 생성 프롬프트가 실제로 없는 "재무 담당"·"보고서 담당"을 적었다. |
| **Solution** | 참고자료는 근거 예산 정책(12,000자, 담당별 앞·뒤 보존)으로, 하위 결과는 12,000자 초과 때만 보조 LLM 요약 + 수치 대조 + 결정적 대체로, 프롬프트 생성(위저드·Fix 탭)은 실제 하위 목록을 입력으로 받게 했다. |
| **Function/UX Effect** | 실데이터(삼성전자 DART 공시 23k + 재무 7k자)에서 당기순이익·영업이익·매출액이 하위 입력에 남는다(수정 전 0개). E2E ③ 실행 비용 $0.660 → $0.493(−25%), 입력 토큰 164.8k → 124.3k, 최종 보고서에 순이익 포함(수정 전 없음). 위저드는 넘겨준 2개 담당만 쓰고, Fix 탭은 없는 담당을 "두지 않음"으로 고친다. 하위 답변 요약은 실제 답변 2건 모두 채택(19,817→3,479자, 12,191→4,209자, 지어낸 숫자 0). |
| **Core Value** | 역할 분담을 켜도 보고서의 수치가 빠지지 않고 비용이 늘지 않아, P2 에이전트 소유자가 역할 분담 구성을 믿고 쓸 수 있다. |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---------|:------:|----------|
| SC-1 | 4,000자 뒤의 당기순이익이 하위 입력에 남는다 | ✅ Met | 테스트 P-1, 실측 D(실 DART 출력, master 유실 → worktree 유지) |
| SC-2 | 상한 이하 하위 결과는 수정 전과 같은 문자열 | ✅ Met | 테스트 D-1·W-2·P-3 |
| SC-3 | 초과 시 요약 사용, 원문에 없는 수치면 결정적 대체 | ✅ Met | 테스트 D-2·D-3·N-1~N-9, 실 LLM 재요약 2/2 채택(Act-1 이후) |
| SC-4 | 요약 예외·타임아웃 시 결정적 대체 + warning, 실행 계속 | ✅ Met | 테스트 D-4·D-5 |
| SC-5 | 위저드·Fix 탭 담당 이름이 실제 구성과 일치 | ✅ Met | 테스트 G-1~G-3·sub_agents block·F3/F4, 실측 B·C |
| SC-6 | E2E ③ 전·후 — 당기순이익 포함, 부모 입력 비용 이하, 담당 일치 | ✅ Met | 실측 A(run 9e7263e3): $0.660→$0.493, 순이익 포함 |
| SC-7 | 백엔드·프론트 회귀 신규 실패 0 | ✅ Met | 백엔드 16,359 passed(실패 60·오류 21 전부 master 동일), Act-1 후 관련 묶음 2,565 passed, 프론트 662 passed |

**Success Rate**: 7/7 criteria met (100%)

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|--------|----------|:---------:|---------|
| [Plan] | C-1 근거 예산 정책 재사용, 12,000자 설정 키 | ✅ | 별도 절단 로직 없이 EvidenceBudgetPolicy 하위 클래스로 해결, 상한 이하는 기존 문자열 그대로 |
| [Plan] | C-2 초과 때만 LLM 요약 + 수치 대조 + 결정적 대체 | ✅ | 첫 실측에서 대조 규칙의 날짜 조각 오판으로 0/2 채택 → Act-1 로 2/2. 안전 쪽(대체)으로만 실패해 품질 손실은 없었다 |
| [Plan] | 요약 모델은 UtilityLLMResolver(보조 LLM) | ✅ | 폴백 팩토리 None — OpenAI 하드코딩 제거 방향(llm-routing-hardcoded-openai)과 일치 |
| [Plan] | B 는 생성 입력으로 해결, 후처리 없음 | ✅ | 실측 B·C 에서 모델이 목록 지시를 따름 — 후처리 불필요 확인 |
| [Plan] | B Fix 탭 풀스택(선택 필드) | ✅ | `current_config.sub_agents` 선택 필드, 기존 클라이언트 호환 |
| [Design] | Option C — 순수 도메인 규칙(numeric_fidelity) + application condenser 1개 | ✅ | condenser 는 LangChain 메시지를 모르고 `parts` 만 받음(Design v0.2 반영) |
| [Plan] | 실측은 master 코드 인프로세스 기준선 vs worktree | ✅ | 같은 DART 데이터·같은 에이전트로 전후 비교 |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [sub-agent-handoff-quality.plan.md](../../01-plan/features/sub-agent-handoff-quality.plan.md) | ✅ v0.1 |
| Design | [sub-agent-handoff-quality.design.md](../../02-design/features/sub-agent-handoff-quality.design.md) | ✅ v0.2 |
| Check | [sub-agent-handoff-quality.analysis.md](../../03-analysis/sub-agent-handoff-quality.analysis.md) | ✅ v0.2 (96.1%) |
| Report | 현재 문서 | ✅ |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|----|-------------|--------|-------|
| FR-01 | 참고자료 전 담당 포함, 초과 시 항목별 앞·뒤 보존 + 생략 표기 | ✅ | `_ReferenceBudget(EvidenceBudgetPolicy)` |
| FR-02 | 참고자료 상한 설정 키(기본 12,000) | ✅ | `sub_agent_reference_max_chars` |
| FR-03 | 하위 결과 상한 이하면 원문 그대로 | ✅ | mode=raw |
| FR-04 | 초과 시 보조 LLM 요약, 숫자·날짜·코드·고유명사·출처 보존 지시 | ✅ | Act-1 에서 '새로 계산 금지' 추가 |
| FR-05 | 원문에 없는 수치면 요약 폐기 → 결정적 대체 | ✅ | NumericFidelityPolicy, Act-1 날짜·% 정규화 |
| FR-06 | 예외·타임아웃 30초 → 결정적 대체 + warning | ✅ | `sub_agent_answer_summary_timeout_seconds` |
| FR-07 | 요약 호출 내부 LLM 태그 | ✅ | INTERNAL_LLM_TAG 계약 테스트에 등록 |
| FR-08 | 위저드가 실제 역할 계획을 받아 없는 담당을 안 씀 | ✅ | 생성기 `roles` 인자 → '실제 담당 구성' 블록 |
| FR-09 | Fix 탭이 하위 구성을 보내고 composer 가 근거로 사용 | ✅ | `ComposeSubAgent`, composer·planner 블록, FixAgentPanel 전송 |
| FR-10 | 글자 수·사유 로그(본문 제외) | ✅ | 하위 결과 쪽 충족. 참고자료 원문 글자 수는 이월(G-8) |

### 3.2 Non-Functional Requirements

| Item | Target | Achieved | Status |
|------|--------|----------|--------|
| 호환성 | 상한 이하 기존 형식 | 기존 문자열 동일성 테스트 통과 | ✅ |
| 비용 | 수정 전 이하 | $0.660 → $0.493 | ✅ |
| 지연 | 초과 때만 요약, 타임아웃 30초 | 실 LLM 요약 1건 수십 초 이내, 초과 시만 호출 | ✅ |
| API | 선택 필드 | `sub_agents` 기본 [] | ✅ |

### 3.3 Deliverables

| Deliverable | Location |
|-------------|----------|
| 수치 대조 규칙(신규) | `idt/src/domain/agent_builder/numeric_fidelity.py` |
| 하위 결과 요약기(신규) | `idt/src/application/agent_builder/sub_agent_answer_condenser.py` |
| 참고자료 예산 | `idt/src/domain/agent_builder/sub_agent_context_policy.py`, `application/agent_builder/sub_agent_context.py` |
| 컴파일러 배선 | `application/agent_builder/workflow_compiler.py`, `sub_agent_result.py`, `api/main.py`, `config.py` |
| 위저드 역할 입력 | `domain/prompt_composer/interfaces.py`, `infrastructure/prompt_composer/{prompts,adapter}.py`, `application/prompt_composer/compose_prompt_use_case.py`, `application/agent_create_pipeline/use_case.py` |
| Fix 탭 | `application/agent_composer/{schemas,composer,planner}.py`, `idt_front/src/types/agentComposer.ts`, `FixAgentPanel.tsx` |
| 테스트 | 신규 4파일(numeric_fidelity·condenser·sub_agents_block 등) + 기존 9파일 보강 |
| 실측 스크립트 | scratchpad `sahq_measure.py`·`sahq_r1_live.py` (커밋 안 함) |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| Item | Reason | Priority |
|------|--------|----------|
| R-2·R-3 E2E 재실측(요약 채택 로그, `ai_llm_call.purpose=summarizer`) | OpenAI 크레딧 소진(429 insufficient_quota) — 측정 에이전트 모델 gpt-5.1. 크레딧 충전 후 `sahq_measure.py wt run` 1회 | High |
| G-4 단독 `POST /prompt-composer/compose` 에도 '하위 담당 없음' 규칙이 붙음 | 위저드 밖 직접 호출만 영향, 사용자 결정으로 이월 | Low |
| G-8 참고자료 절단 시 원문 글자 수 로그 | 관측성 보강 | Low |
| 기존 에이전트 저장 프롬프트의 옛 담당 이름 | 이번 수정은 새로 생성·수정하는 프롬프트에만 적용 — 기존 에이전트는 Fix 탭으로 한 번 다듬어야 정리됨 | Low |

### 4.2 Cancelled/On Hold Items

없음.

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Metric | Check(v0.1) | Act-1(v0.2) |
|--------|:-----------:|:-----------:|
| Structural | 97% | 97% |
| Functional | 88% | 96% |
| Contract | 97% | 97% |
| Runtime | 90% | 95% |
| **Overall** | **92.3%** | **96.1%** |

### 5.2 Resolved Issues

| Issue | Resolution | Result |
|-------|------------|--------|
| G-1 수치 대조가 날짜 조각·`%` 표기를 지어낸 숫자로 오판(실데이터 요약 0/2 채택) | 날짜 `YYYY-MM-DD` 통일(`-./`·8자리), 원문 날짜 연·월·일 조각 인정, `%` 동치 | 위반 17·28 → 4·0, 실 LLM 재요약 2/2 채택 |
| G-2 요약기가 건수를 직접 세어 씀 | 지침에 '개수·합계·비율·기간 새로 계산 금지' | 재요약에서 위반 0 |
| G-3 요약 비용이 supervisor 로 기록 | `purpose_scope(RunPurpose.SUMMARIZER)` | 단위 테스트 D-7 |
| G-5~G-7·G-9 설계 편차 | Design v0.2 반영, 테스트 이름 정정 | — |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 실 DART 출력을 측정 경로에 그대로 넣은 결정적 확인(D)이, 에이전트 실런의 무작위성 없이 C-1 효과를 명확히 보여 줬다.
- 측정 스크립트에서만 condenser 를 감싸 요약 입력·출력을 파일로 남긴 덕분에, 제품 코드를 건드리지 않고 거부 원인(날짜 조각)을 한 번에 찾았다.
- 요약 실패를 결정적 대체로 받는 설계라, 대조 규칙이 틀린 상태에서도 품질·실행에는 손해가 없었다.

### 6.2 What Needs Improvement (Problem)

- 수치 대조 단위 테스트가 손으로 만든 문자열만 써서, 실데이터의 날짜 표기 변환(원문 `2026-12-09` → 요약 `12-09`)을 놓쳤다. 첫 테스트 N-3 은 오히려 잘못된 동작을 정답으로 고정했다.
- 첫 실런 측정 스크립트가 응답 직후 TestClient 를 닫아 실행 기록이 RUNNING·$0 으로 남았다(1회 재실행 비용 발생).
- 키워드 개수만 센 Fix 탭 판정이 부정문("재무 담당은 두지 않음")을 위반으로 집계했다 — 결과 문장을 읽어야 했다.

### 6.3 What to Try Next (Try)

- LLM 출력 검증 규칙은 설계 단계에서 실데이터 1건으로 먼저 돌려 본다(요약·판정류 공통).
- 실측 스크립트는 실행 기록 상태가 끝날 때까지 기다린 뒤 컨텍스트를 닫는다(이번 스크립트에 반영).
- 측정 에이전트 모델 공급자의 크레딧·한도를 실측 전에 확인한다.

---

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

| Phase | Current | Improvement Suggestion |
|-------|---------|------------------------|
| Design | 검증 규칙을 예시 문자열로 정의 | 실데이터 픽스처 1건을 §8 테스트 계획에 포함 |
| Do | 실측을 마지막 모듈에 몰아 둠 | LLM 경로는 module 단위로 소규모 실호출 확인 |

### 7.2 Tools/Environment

| Area | Improvement Suggestion | Expected Benefit |
|------|------------------------|------------------|
| 실측 | `sahq_measure.py` 의 실행 기록 대기·condenser 캡처 패턴을 공용 레시피로 | 다음 LLM 경로 실측 시간 단축 |
| 비용 기록 | 내부 LLM 호출 신설 시 `purpose_scope` 적용을 계약 테스트로 묶는 것 검토 | purpose 누락 방지 |

---

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR (worktree `wt/sub-agent-handoff-quality`, 브랜치 `fix/sub-agent-handoff-quality`)
- [ ] OpenAI 크레딧 충전 후 R-2·R-3 E2E 재실측 1회
- [ ] 배포: 백엔드 → 프론트(마이그레이션 없음, 새 설정 3개는 기본값 있음)

### 8.2 Next PDCA Cycle

| Item | Priority |
|------|----------|
| G-4 단독 prompt-composer roles 세 상태 구분 | Low |
| `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` 다음 순서 항목 | 사용자 결정 |

---

## 9. Changelog

### v1.0.0 (2026-12-11)

**Added:**
- 하위 결과 요약기(SubAgentAnswerCondenser): 12,000자 초과 시 보조 LLM 요약, 수치 대조, 결정적 대체
- 수치 대조 규칙(NumericFidelityPolicy): 날짜·% 정규화
- 설정 3개: `sub_agent_reference_max_chars`, `sub_agent_answer_max_chars`, `sub_agent_answer_summary_timeout_seconds`
- Fix 탭 compose 요청 `current_config.sub_agents`(선택)

**Changed:**
- 하위 참고자료: 4,000자 단일 절단 → 근거 예산 정책(12,000자, 담당별 앞·뒤 보존)
- 위저드 프롬프트 생성: 실제 역할 목록을 입력으로 받음, 없으면 '하위 담당 없음' 규칙

**Fixed:**
- 역할 분담 보고서에서 재무 수치 누락, 없는 담당이 프롬프트에 적히는 문제

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-11 | Completion report: 96.1%, SC 7/7, E2E 재실측 이월 | 배상규 |
