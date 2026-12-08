---
title: 보조 LLM 모델 해석 — 어느 LLM 호출이 어떤 모델을 쓰는가 (관리자 설정·.env·폴백)
status: approved
reviewer: 배상규
source_type: conversation
source_refs:
  - idt/src/application/llm_model/utility_llm_provider.py (_resolve_model: .env 이름 → 관리자 기본 2단, get()은 예외 대신 None)
  - idt/src/application/llm_model/utility_llm_resolver.py (UtilityLLMResolver: 공급자 우선 → 지연 폴백 + warning, 스키마별 구조화 체인 캐시)
  - idt/src/api/main.py get_utility_llm_provider() (PII llm_factory, 부팅 로그 "Utility LLM source" configured_source) · _build_tool_selector_llm_model()
  - idt/src/config.py (utility_llm_model_name, llm_model_cache_ttl_seconds=60.0, grounding_judge_model="gpt-4o", tool_selector_model_name="gpt-4o-mini")
  - 커밋 b720029e (초안·계획·대화·요약이 관리자 설정 모델을 따르도록 수정, PR #270 머지 eb12713e)
  - idt/docs/archive/2026-12/llm-routing-hardcoded-openai/llm-routing-hardcoded-openai.plan.md (§1.2 ChatOpenAI 직접 생성 22곳 분류표)
  - idt/docs/archive/2026-12/llm-routing-hardcoded-openai/llm-routing-hardcoded-openai.report.md (SC-5 실측, §4.1 운영 영향)
  - docs/archive/2026-12/builder-doc-type-guard/builder-doc-type-guard.report.md (SC-6이 composer OpenAI 고정 때문에 미실행)
confidence: 0.85
version: 1
created: 2026-12-08
updated: 2026-12-08
verified_at: 45569d06
---

# 보조 LLM 모델 해석 — 어느 LLM 호출이 어떤 모델을 쓰는가

> 읽는 시점: **관리자가 기본 모델을 바꿨는데 일부 기능이 계속 OpenAI(또는 옛 모델)를 부를 때**,
> OpenAI 크레딧 소진·장애로 공급자를 전환해야 할 때, **새 기능에서 LLM을 만들 때(`ChatOpenAI(...)` 직접 생성 전 필수)**,
> 배포 전에 운영 `.env`의 `UTILITY_LLM_MODEL_NAME`을 점검할 때.

## 문제

2026-12-06 OpenAI 크레딧이 떨어져 관리자 기본 모델을 Claude로 바꿨지만 **일부만 전환**됐다.
에이전트 실행은 에이전트별 저장 모델이라 Claude로 돌았고, 위저드 문서 유형 초안은 이미 공급자 경유라 전환됐지만,
Fix 탭 composer·planner와 대화 LLM·요약기는 `ChatOpenAI(settings.openai_llm_model)` 고정이라 계속 실패했다
(builder-doc-type-guard SC-6을 이 때문에 실측 못 함). 코드 어디에도 "이 호출은 어떤 모델을 쓰나"의 지도가 없었다.

## 검증된 사실

### 1. 모델 출처는 4갈래다

| 출처 | 쓰는 곳 | 바꾸는 방법 |
|---|---|---|
| **에이전트별 저장 모델** (`agent_definition.llm_model_id`) | 에이전트 실행(supervisor·워커·final_answer) | 빌더에서 에이전트 모델 변경 |
| **보조 LLM 공급자** (`UtilityLLMProvider`) | composer·planner(자연어 초안·Fix 탭), 대화 LLM·요약기(일반 채팅·에이전트 실행·스케줄·승인 재개 요약), 문서 유형 초안, intent·hallucination 3·search_decision·prompt_composer·memory 추출·wiki 3·eval_testset | `.env UTILITY_LLM_MODEL_NAME` 또는 관리자 기본 모델 |
| **전용 env 모델** | 도구 셀렉터(`TOOL_SELECTOR_PROVIDER`·`tool_selector_model_name` 기본 gpt-4o-mini, DB 미등록 인라인 엔티티), 근거 판정(`grounding_judge_model` 기본 gpt-4o — 관리자 판정 모델 설정이 있으면 그것 먼저) | env 변경 + 재시작 |
| **직접 생성/미전환** | RAGAS 평가 도구 2곳, `llm_factory`, 미생성·미마운트 죽은 어댑터 5개 | 코드 변경 필요(범위 밖 이월) |

2026-12-07 인벤토리 기준(`ChatOpenAI(` 22곳): 항상 OpenAI였던 2묶음은 PR #270으로 공급자 경유가 됐고,
"공급자 우선, None이면 OpenAI" 10곳은 그대로다. 따라서 **"공급자 전환 = 모든 보조 호출 전환"은 아니다** — 위 표의 3·4행은 따로 본다.

### 2. 공급자 해석 순서: `.env` 이름 → 관리자 기본 → None

```
UtilityLLMProvider.get()
  ├─ UTILITY_LLM_MODEL_NAME 있음 → 활성 llm_model 중 model_name 일치 1건
  │     └─ 없음/비활성 → warning "Utility LLM model unresolved — falling back to default"
  ├─ 관리자 기본 모델(is_default=1)
  │     └─ 없음 → warning "No default LLM model registered", None
  └─ 어떤 예외도 던지지 않고 None (포트 계약 DR-7)
```

- **`.env` 값이 관리자 기본 모델을 가린다.** 로컬 `.env`의 `UTILITY_LLM_MODEL_NAME=gpt-4o-mini` 때문에 관리자 기본(gpt-5.1)을
  바꿔도 보조 LLM은 4o-mini였다. 의도된 규칙(사용자 결정으로 유지) — 부팅 로그 `Utility LLM source`의
  `configured_source=env|admin_default`로 확인한다.
- 해석 결과는 L1 캐시(TTL `llm_model_cache_ttl_seconds`, 기본 60초) + L2 인스턴스 캐시. 재시작 없이 TTL 안에 반영된다.
- 공급자는 `_pii_llm_factory`로 감싼 모델을 돌려준다 → 공급자 경로에는 PII 가드를 **다시 감싸지 않는다**(폴백 모델만 감쌈).

### 3. 호출 시점 해석 도우미 `UtilityLLMResolver`

생성자에서 LLM을 한 번 만들어 앱 수명 동안 쓰던 소비자(composer·planner 등)는 관리자 변경을 영영 못 본다. 도우미 규칙:
- `await resolver.llm()` — 매 호출 공급자에 묻고, None이면 **폴백을 처음 한 번만 지연 생성** + 매번 warning
  ("Utility LLM unavailable — using fallback model", `purpose=`). 생성자에서 `ChatOpenAI`를 만들지 않으므로 OpenAI 키 없는 배포도 부팅된다.
- `await resolver.structured(schema)` — `with_structured_output` 체인을 **(모델 인스턴스, 스키마)별로 재사용**. 관리자가 모델을 바꾸면
  공급자가 새 인스턴스를 주므로 다음 호출에서 체인이 다시 만들어진다. 캐시가 1칸이면 composer·planner가 같은 resolver를 공유할 때
  서로 체인을 덮어쓴다(Check G-1) → 스키마별 dict, 반환은 지역 변수(G-2).
- application 레이어는 `ChatOpenAI`를 import하지 않는다 — 폴백 생성은 main.py가 `fallback_factory`로 넘긴다.
- 실측(`UTILITY_LLM_MODEL_NAME=claude-sonnet-5-5`, 프로세스 env로만 주입): 계획·초안·요약·대화 4경로 모두
  `JsonSchemaStructuredChatAnthropic claude-sonnet-5-5`, 폴백 0. 기존 composer·planner 출력 스키마 72건 통과.

## 다음에 적용하는 법

1. **새 LLM 소비자는 `ChatOpenAI(...)`를 직접 만들지 않는다.** `UtilityLLMResolver(get_utility_llm_provider(), fallback_factory, logger, purpose=...)`를
   주입받아 호출 시점에 `llm()`/`structured()`로 쓴다. 직접 생성을 늘리면 PII 경계 계약 테스트
   (`tests/application/pii_masking/test_boundary_contract.py`의 allow-list)가 깨진다 — 늘려야 한다면 그 allow-list를 함께 갱신.
2. **"모델을 바꿨는데 안 바뀐다"** 확인 순서: (1) 그 기능이 위 표 몇 행인가 (2) 부팅 로그 `configured_source` (3) 60초 TTL
   (4) 앱 로그의 폴백 warning `purpose=`.
3. **배포 전**: 운영 `UTILITY_LLM_MODEL_NAME` 값을 확인한다. PR #270 이후 `/api/v1/conversation/chat` 답변과 대화·실행 요약 모델이
   `OPENAI_LLM_MODEL`에서 보조 LLM 설정으로 바뀌었다 — 비어 있으면 관리자 기본 모델을 쓰므로 비용·지연이 달라진다.
4. **실측을 위해 로컬 `.env`를 고치지 않는다** — 프로세스 환경변수로 덮어 실행하면 로컬 설정이 남지 않는다.
5. 외부 LLM이 필요한 성공 기준은 Plan에 "크레딧·키 확인"을 사전 조건으로 적는다(builder-doc-type-guard 교훈).
6. 생성자 시그니처를 바꾸는 모듈(예: `llm` → resolver)은 main.py DI 배선을 **같은 모듈 단계에** 넣는다 — 생성자만 바꾸면 main이 즉시 깨진다.

## 관련 문서

- 구조화 출력 스키마 제약(OpenAI strict): [[structured-output-strict-schema]]
- 근거 판정 모델 선택 근거(gpt-4o): [[grounding-rewrite-loop]]
- 공급자·설정을 소비 지점 하나에서 읽기: [[config-single-source-at-consumption]]
