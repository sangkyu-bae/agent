# llm-routing-hardcoded-openai Completion Report

> **Feature**: 에이전트 초안·계획, 대화 LLM·요약기를 관리자 설정 모델(보조 LLM 공급자) 경유로 전환
> **Date**: 2026-12-07 · **Author**: 배상규 · **Status**: Completed (Match Rate 99.2%)
> **코드 위치**: worktree `wt/llm-routing-hardcoded-openai`, 브랜치 `fix/llm-routing-hardcoded-openai` (base `42c55b9a`, 백엔드만)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기간 | 2026-12-07 (Plan → Design → Do 2회 → Check → Act-1) |
| 범위 | idt 백엔드: composer·planner, 대화 LLM·요약기, main 배선, PII 경계 계약 테스트 |
| 설계안 | Option C — 공용 해석 도우미 `UtilityLLMResolver` 1개를 새 소비자 4곳이 사용 |

### 1.2 Results Summary

| 지표 | 값 |
|---|---|
| Match Rate | 97.6% → 99.2% (Act-1) |
| Success Criteria | 7 / 7 |
| 변경 | 신규 2(resolver·테스트) · 수정 9 · 마이그레이션 0 · API 변경 0 · 환경 변수 추가 0 |
| 테스트 | resolver 11, composer·planner C-1·C-2, 대화 S-1~S-3·지연 생성, 계약 K-2·K-3 신규 / 경계 계약 master 실패 1건 해소 |
| 전체 회귀 | 16,205 passed / 60 failed — master 와 같은 54 + worktree 에 gitignore 시험 PDF 가 없는 blueprint 6 = 신규 0 |
| 실측 | `UTILITY_LLM_MODEL_NAME=claude-sonnet-5-5`(프로세스 env) — 계획·초안·요약·대화 모두 Claude, 폴백 0 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 에이전트 자연어 초안·Fix 탭 계획과 대화 LLM·요약기(일반 채팅·에이전트 실행·스케줄·승인 재개)는 `ChatOpenAI` 고정이었다. OpenAI 크레딧이 떨어지면 관리자가 기본 모델을 Claude 로 바꿔도 이 경로가 계속 실패했다. |
| **Solution** | `UtilityLLMResolver` 가 호출 시점에 보조 LLM 공급자에서 모델을 받고, 못 받으면 OpenAI 폴백(지연 생성, PII 가드) + warning. composer·planner 는 `ChatOpenAI` import 를 없앴고, 구조화 출력 체인은 모델·스키마별로 재사용한다. |
| **Function/UX Effect** | 보조 LLM 설정 한 곳을 Claude 로 두자 계획(confidence 0.85)·초안("최신 금리 뉴스 요약 에이전트", tavily_search)·요약·대화가 모두 `claude-sonnet-5-5` 로 동작했다. 재시작 없이 관리자 변경이 반영된다(공급자 캐시 TTL 60초). |
| **Core Value** | 공급자 장애·크레딧 소진 때 설정 한 곳으로 전환된다. composer 폴백에도 PII 가드가 생겨 보조 LLM 4개가 같은 경계를 지난다. master 에서 실패하던 PII 경계 계약 테스트도 고쳤다. |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 공급자 모델로 compose·plan, ChatOpenAI 미생성 | ✅ | C-1·C-2, application 에 `langchain_openai` import 없음 |
| SC-2 공급자 None → 폴백 + warning | ✅ | R-2·R-4·S-2 |
| SC-3 모델 교체 시 체인 재생성 | ✅ | R-5·R-6, Act-1 교차 스키마 테스트 |
| SC-4 공급자 경로 PII 가드 1회 | ✅ | S-1, 폴백에만 llm_guard (guard 는 이미 GuardedLlm 이면 그대로 반환) |
| SC-5 로컬 실측 Claude 전환 | ✅ | 4경로 `JsonSchemaStructuredChatAnthropic claude-sonnet-5-5`, 폴백 0 |
| SC-6 경계 계약 전체 통과 | ✅ | 12/12 |
| SC-7 신규 회귀 0 | ✅ | 60 실패 = master 54 + 환경 6 |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 준수 | 결과 |
|---|---|:-:|---|
| Plan | 범위 2묶음(composer·planner + 대화 LLM·요약기) | ✅ | 운영 경로에서 항상 OpenAI 이던 곳 모두 전환. 나머지 22곳 중 10곳은 이미 공급자 우선 |
| Plan | 공급자 None → OpenAI 폴백 + warning | ✅ | 기존 10곳과 같은 동작, 관측 가능 |
| Plan | `.env UTILITY_LLM_MODEL_NAME` 우선 유지, 로그만 | ✅ | 부팅 로그 `configured_source`·`configured_model_name` |
| Plan | 경계 계약 master 실패 함께 정정 | ✅ | hallucination 3 + 배선 계약 2건 추가 |
| Design | Option C 공용 도우미 | ✅ | 새 소비자 4곳 같은 규칙, 중복 없음 |
| Design | composer 배선을 module-4 에서 | 변경 | 생성자를 바꾸면 main 이 즉시 깨져 module-2 에서 함께 함(Design v0.2) |
| Check | G-1~G-3 수정 + Design v0.2 | ✅ | 스키마별 체인 캐시, 지역 변수 반환, 로그 필드명 |

## 2. Related Documents

- Plan: `idt/docs/01-plan/features/llm-routing-hardcoded-openai.plan.md`
- Design (v0.2): `idt/docs/02-design/features/llm-routing-hardcoded-openai.design.md`
- Analysis (v0.2): `idt/docs/03-analysis/llm-routing-hardcoded-openai.analysis.md`
- 선행: admin-default-llm-routing(UtilityLLMProvider), pii-masking-integration(경계 계약)

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|:-:|
| FR-01 | composer·planner 호출 시점 해석 + 구조화 체인 재사용 | ✅ |
| FR-02 | 대화 LLM·요약기 호출 시점 해석 | ✅ |
| FR-03 | 공급자 None → 폴백(지연 생성) + warning | ✅ |
| FR-04 | 공급자 모델에 llm_guard 재적용 안 함 | ✅ |
| FR-05 | 경계 계약 allow-list 정정·통과 | ✅ |
| FR-06 | 부팅 시 보조 LLM 설정 출처 로그 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 호환성 | 공급자가 OpenAI 모델이면 출력 스키마 동일(기존 composer·planner 72건 통과) |
| 성능 | 공급자 L1·L2 캐시 적중, 체인은 모델·스키마별 1회 생성 |
| 안정성 | 해석·폴백 실패가 기존 except 경로로 감, 생성자에서 OpenAI 를 만들지 않아 키 없는 배포도 부팅 |

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `src/application/llm_model/utility_llm_resolver.py`, `tests/application/llm_model/test_utility_llm_resolver.py` |
| 수정 | `application/agent_composer/composer.py`·`planner.py`, `infrastructure/conversation/langchain_summarizer.py`·`langchain_llm.py`, `api/main.py` |
| 테스트 수정 | `test_agent_composer.py`·`test_agent_planner.py`, `test_llm_guard_injection.py`, `test_boundary_contract.py` |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| ID | 내용 | 우선순위 |
|---|---|---|
| 운영 영향 | 배포 전 `UTILITY_LLM_MODEL_NAME` 확인 — `/api/v1/conversation/chat` 답변과 대화·실행 요약 모델이 `OPENAI_LLM_MODEL` 에서 보조 LLM 설정으로 바뀐다. 비어 있으면 관리자 기본 모델(로컬 DB 기준 gpt-5.1)을 써서 비용·지연이 달라질 수 있다 | High |
| G-5 | infrastructure 대화 어댑터가 application 구체 클래스 `UtilityLLMResolver` 를 import — 공용 위치로 옮길지 | Low |
| 범위 밖 | 공급자 우선 10곳의 폴백 정리, 평가 도구(RAGAS) 공급자 경유, 죽은 어댑터 5개 삭제, 도구 추천·근거 판정 env 모델 경로 | Low |
| 로컬 | 로컬 `.env UTILITY_LLM_MODEL_NAME=gpt-4o-mini` 가 관리자 기본 모델을 가림 — 유지할지 사용자 결정 | Low |

### 4.2 Cancelled/On Hold Items

- `.env` 우선순위 변경 — 사용자 결정으로 유지.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 98 | 100 |
| Functional | 96 | 99 |
| Contract | 97 | 97 |
| Intent | 100 | 100 |
| Behavioral | 95 | 97 |
| **종합** | **97.6** | **99.2** |

### 5.2 Resolved Issues

| 이슈 | 해결 |
|---|---|
| composer·planner·대화 LLM·요약기 OpenAI 고정 | `UtilityLLMResolver` 경유 |
| composer 폴백에 PII 가드 없음 | `_pii_llm_factory.guard(ChatOpenAI)` |
| 경계 계약 테스트 master 실패(hallucination 2↔3) | allow-list 정정 |
| 공유 resolver 체인 캐시 1칸(G-1)·필드 반환(G-2) | 스키마별 dict·지역 변수 |
| 부팅 로그 의미 오해 소지(G-3) | `configured_*` 필드 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- Plan 단계 인벤토리로 22곳을 분류해 실제로 고칠 곳이 2묶음뿐임을 확인했고, 범위를 작게 유지했다.
- Design 전에 PII 가드 동작을 코드로 확인해, Plan 의 "이중 가드" 위험이 실제로는 없음을 알고 설계를 단순하게 했다.
- 실측을 `.env` 파일 변경 없이 프로세스 환경변수로 해 로컬 설정을 건드리지 않았다.

### 6.2 What Needs Improvement (Problem)

- Design 의 모듈 순서가 생성자 변경의 즉시 파급(main 깨짐)을 반영하지 못했다.
- worktree 전체 회귀에서 gitignore 시험 파일 부재로 6건이 실패해 master 대조가 필요했다.

### 6.3 What to Try Next (Try)

- 생성자 시그니처를 바꾸는 모듈은 같은 모듈에 DI 배선을 포함한다.
- worktree 회귀 전에 `samples/` 같은 gitignore 시험 자산을 복사하거나, 실패 목록을 master 에서 재실행해 대조한다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- gap-detector 는 Write 권한이 없고 최종 본문이 비는 일이 잦다. 처음부터 "본문에 전부" 를 요구하고, 비면 같은 에이전트에 재요청한다.

### 7.2 Tools/Environment

- worktree 에서 `uv run` 대신 메인 `.venv` python + `PYTHONPATH=.`.

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR (`fix/llm-routing-hardcoded-openai`)
- [ ] 배포 전 운영 `UTILITY_LLM_MODEL_NAME` 값 확인(4.1 운영 영향)
- [ ] 머지 후 `/pdca archive`

### 8.2 Next PDCA Cycle

- 공급자 우선 10곳 폴백 정리·평가 도구 공급자 경유(범위 밖 이월)

## 9. Changelog

### v1.0.0 (2026-12-07)

- feat(llm): `UtilityLLMResolver` — 보조 LLM 호출 시점 해석, 지연 폴백 + warning, 모델·스키마별 구조화 체인 캐시
- fix(agent-composer): 초안·계획이 관리자 설정 모델을 사용, 폴백에 PII 가드
- fix(conversation): 대화 LLM·요약기가 관리자 설정 모델을 사용, OpenAI 지연 생성
- test(pii): 경계 계약 allow-list 정정, 공급자 배선 계약 2건 추가
- chore(main): 보조 LLM 설정 출처 부팅 로그

## Version History

| Version | Date | Changes |
|---|---|---|
| 1.0 | 2026-12-07 | 완료 보고 |
