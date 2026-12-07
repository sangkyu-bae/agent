# llm-routing-hardcoded-openai Gap Analysis

> **Date**: 2026-12-07 · **Phase**: Check · **Design**: [design](../02-design/features/llm-routing-hardcoded-openai.design.md)
> **Match Rate**: 97.6% → Act-1 후 99.2% (백엔드 공식, 런타임 = 단위·계약 테스트 + 로컬 실측 SC-5) · 정적 3축 공식 96.8%

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 관리자 모델 설정을 바꿔도 초안·계획·대화·요약은 OpenAI 고정이라 크레딧 소진·장애 때 전환되지 않는다 |
| **WHO** | P2 에이전트 소유자(빌더 초안·Fix 탭), 관리자(모델 설정), 대화·에이전트 실행 사용자(요약) |
| **RISK** | Claude 등 다른 공급자에서 `with_structured_output` 스키마 동작 차이 / PII 가드 이중 적용 / 요약 실패가 실행을 막음 |
| **SUCCESS** | 관리자 기본 모델을 Claude 로 바꾸면 compose·plan·요약이 Claude 로 호출됨, 공급자 None 시 OpenAI 폴백+warning, 경계 계약 테스트 통과 |
| **SCOPE** | composer·planner → 대화 LLM·요약기(3개 생성 지점) → 경계 계약 allow-list 정리 → 부팅 로그 |

## 1. 점수

| 축 | 점수 | 메모 |
|---|:-:|---|
| Structural | 98 | Design §11.1 파일 11개 모두 존재, Design 표류(G-4) 감점 |
| Functional | 96 | 자리표시 없음, 예외 경로 기존 try 안. 체인 캐시 1칸(G-1) 감점 |
| Contract | 97 | API·스키마 무변경, 배선 계약 K-2·K-3 |
| Intent | 100 | SC-5 실측: 설정 한 곳으로 보조 LLM 4개 전환 |
| Behavioral | 95 | None·예외·폴백 없음·온도까지 테스트, 스레드 경합 방어 없음(G-2) |
| **종합** | **97.6%** | 98×0.10 + 96×0.20 + 97×0.20 + 100×0.35 + 95×0.15 |

## 2. Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 공급자 모델로 compose·plan, ChatOpenAI 미생성 | ✅ | `composer.py`·`planner.py` 가 `resolver.structured()` 경유, application 에 `langchain_openai` import 없음, C-1·C-2 |
| SC-2 공급자 None → 폴백 + warning | ✅ | `utility_llm_resolver.py` `_use_fallback`, R-2·R-4·S-2 |
| SC-3 모델 교체 시 체인 재생성 | ✅ | identity 비교, R-5·R-6 |
| SC-4 공급자 경로 PII 가드 1회 | ✅ | 폴백에만 llm_guard, S-1(공급자 모델의 ainvoke 직접 호출 확인) |
| SC-5 로컬 실측 Claude 전환 | ✅ | `UTILITY_LLM_MODEL_NAME=claude-sonnet-5-5`(프로세스 env) — plan(confidence 0.85)·compose("최신 금리 뉴스 요약 에이전트", tavily_search)·요약·대화 모두 `JsonSchemaStructuredChatAnthropic claude-sonnet-5-5`, 폴백 0 |
| SC-6 경계 계약 전체 통과 | ✅ | 12/12 (master 실패 1건 포함 해소) |
| SC-7 신규 회귀 0 | ✅ | 16,205 passed / 60 failed. 같은 60건을 master(3f227009)에서 돌리면 54 failed. 차이 6건은 blueprint 테스트가 gitignore 된 `samples/golden_sample_report.pdf` 를 worktree 에서 못 찾는 환경 문제 |

FR-01~06 모두 충족. 배선: composer 팩토리 1, 요약기 3(`main.py` conversation·general chat·run summarizer), 대화 LLM 1, 부팅 로그 1.

## 3. Gap 목록

| ID | 심각도 | 확신도 | 내용 | 조치 |
|---|---|:-:|---|---|
| G-1 | Minor | 90% | composer·planner 가 resolver 하나를 공유하는데 체인 캐시가 1칸 → plan·compose 가 번갈아 오면 매번 `with_structured_output` 재생성(결과 정확, ms 비용) | ✅ Act-1 스키마별 캐시 + 교차 스키마 테스트 |
| G-2 | Minor | 25% | `structured()` 가 `self._chain` 을 반환 — 지금은 단일 이벤트 루프라 안전, 스레드 호출 시 다른 스키마 체인을 돌려줄 여지 | ✅ Act-1 지역 변수 반환 |
| G-3 | Minor | 80% | 부팅 로그 `source="env"` 는 env 이름이 활성 모델에 없어 기본 모델로 내려가는 경우에도 env 로 찍힘(실제 내려감 warning 은 공급자가 따로 남김) | ✅ Act-1 `configured_source`·`configured_model_name` |
| G-4 | Minor | 95% | Design 과 다른 점 3건: `warn_on_fallback` 키워드, 어댑터는 공급자 없을 때 경고 안 함, composer 배선을 module-2 에서 | ✅ Design v0.2 |
| G-5 | Minor | 60% | infrastructure(대화 어댑터)가 application 구체 클래스 `UtilityLLMResolver` 를 import — Design §2.1 이 명시, 기존 선례 있음 | 유지, 다음 후보 |
| G-6 | Minor | 70% | 변경 파일 ruff 결과가 분석 근거에 없음 | Report 에 기록(Do 중 확인: 신규 경고 0, 남은 E501 은 기존 줄) |

## 3.1 Act-1 (2026-12-07)

- resolver 체인 캐시를 스키마별 dict 로(교차 스키마 테스트 `test_g1_alternating_schemas_reuse_chain_per_schema` Red→Green), 지역 변수 반환, 부팅 로그 필드 `configured_source`·`configured_model_name`, Design v0.2.
- 재검증: resolver·agent_composer·conversation·경계 계약 112 passed, 변경 파일 ruff 신규 경고 0, 부팅 로그·composer 팩토리 조립 확인.
- 점수: Functional 96→99, Structural 98→100, Behavioral 95→97 → 종합 99.2%(10.0+19.8+19.4+35.0+14.55).

## 4. 확인했지만 문제없던 항목

- 공유 resolver 정확성: `structured()` 의 비교→생성→대입→반환 구간에 await 가 없어 단일 루프에서 끼어들기 불가. `ComposeAgentUseCase` 는 한 요청에 plan 또는 compose 하나만 부른다.
- 예외 경로: 4개 소비자 모두 해석 호출이 기존 try 안. 폴백 생성 실패도 같은 except.
- PII: 공급자 경로는 GuardedLlm 그대로, composer 폴백은 새로 guard 를 씌움(개선), 요약·대화 폴백은 기존 llm_guard.
- 레이어: application 은 `langchain_openai` 를 import 하지 않음.
- 지연 생성: OpenAI 키 없는 배포에서도 생성자 실패 없음.

## 5. 동작 변화(갭 아님, Report 에 사용자 영향으로 기록)

- `/api/v1/conversation/chat` 답변 모델과 대화·실행 요약 모델이 `OPENAI_LLM_MODEL` 에서 **보조 LLM 설정**(`.env UTILITY_LLM_MODEL_NAME`, 없으면 관리자 기본 모델)으로 바뀐다. 운영에서 `UTILITY_LLM_MODEL_NAME` 이 비어 있으면 관리자 기본 모델(로컬 DB 기준 gpt-5.1)을 쓰게 되어 비용·지연이 달라질 수 있다.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-07 | 최초 분석 97.6% |
| 0.2 | 2026-12-07 | Act-1 G-1~G-4 해결, 99.2% |
