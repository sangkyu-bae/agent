# agent-reasoning-effort 계획 문서

> **요약**: 에이전트마다 추론 강도(reasoning effort)를 저장하고, 에이전트 채팅에서 메시지마다 바꿀 수 있게 한다. 모델이 지원할 때만 노출한다.
>
> **프로젝트**: sangplusbot (Agent Builder)
> **작성자**: 배상규
> **작성일**: 2026-11-27
> **상태**: 초안 (v0.1)
> **worktree**: `../wt/agent-reasoning-effort` (브랜치 `feature/agent-reasoning-effort`)

---

## 핵심 요약

| 관점 | 내용 |
|------|------|
| **문제** | 플랫폼이 LLM에 추론 강도를 보내지 않아, 사고가 기본으로 켜진 신형 모델(Claude Sonnet 5.5 등)이 항상 모델 기본값(`high`)으로 돈다. 정해진 섹션을 쓰는 단순 작업에도 사고 토큰을 많이 써서 비용이 커지고, 사용자가 질문의 난이도에 맞춰 조절할 방법도 없다. |
| **해결** | `agent_definition` 에 `reasoning_effort` 를 저장한다(V105). 실행 요청에는 temperature 와 같은 방식으로 덮어쓰기 값을 둔다. 모델이 받는 단계는 모델 이름으로 판정하는 domain 정책이 정한다. LLMFactory 는 provider 에 맞게 Claude `output_config.effort`, OpenAI `reasoning_effort` 로 바꿔 보낸다. |
| **기능·UX 효과** | 빌더 모델 설정 모달에서 에이전트 기본 effort 를 고른다. 에이전트 채팅 입력창 툴바에서 메시지마다 effort 를 고르고, 바꿀 때까지 유지된다. 지원하지 않는 모델(qwen 같은 Ollama 로컬 모델, gpt-4o)에서는 메뉴가 보이지 않는다. |
| **핵심 가치** | 같은 모델로도 작업 성격에 맞춰 비용과 품질을 맞출 수 있다. 첫 적용 대상은 시장 분석 에이전트 11개이며 섹션 low, 판단 medium 으로 설정한다. |

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 추론 강도를 못 정해서 신형 모델이 항상 기본 `high` 로 돌고, 비용을 줄일 가장 큰 수단을 쓰지 못한다 |
| **WHO** | P2 에이전트 소유자(빌더에서 기본값 설정), 채팅 사용자(메시지마다 조절), 시장 분석 운영자 |
| **RISK** | 모델이 받지 않는 값을 보내면 400 으로 실행이 실패한다. 판정 규칙이 실제 API 와 어긋나면 안 된다 |
| **SUCCESS** | 미설정 에이전트는 요청 본문이 이전과 같다. 설정·덮어쓰기 값이 실제 요청에 실린다. 미지원 모델은 메뉴가 숨고 값도 보내지 않는다. 시장 분석 회차 실측에서 비용이 줄어든다 |
| **SCOPE** | 백엔드(정책·스키마·V105·팩토리·실행 경로·WS) → 프론트(타입·빌더 모달·채팅 툴바) → 시장 분석 기본값과 실측 |

---

## 1. 개요

### 1.1 목적

에이전트별 추론 강도를 저장하고 실행할 때 덮어쓸 수 있게 한다. 모델이 받는 단계만 고를 수 있게 해서 잘못된 값으로 인한 400 실패를 막는다.

### 1.2 배경

- 2026-11-27 시장 분석 에이전트 11개를 claude-sonnet-5-5 로 바꿨다(로컬 DB). Sonnet 5.5 는 사고가 기본으로 켜져 있고 effort 기본값이 `high` 다.
- 공개 자료 기준으로 같은 모델에서도 effort 에 따라 작업당 비용이 수 배~수십 배 차이 난다(Artificial Analysis 인용 $0.41 low ~ $7.60 max, 2차 출처).
- 이미 같은 구조의 선례가 있다. temperature 는 `agent_definition.temperature` 에 저장하고, `RunAgentRequest.temperature_override` 로 덮어쓰고, `_effective_temperature` 로 최종값을 정한다(`run_agent_use_case.py:223`). 모델별 파라미터 허용 판정은 `domain/llm/sampling_policy.py`(temperature·강제 tool_choice)가 모델 이름으로 한다.

### 1.3 관련 문서

- 위키: [백엔드 아키텍처 조감도](../../wiki/backend/architecture-overview.md), [Supervisor 그래프 계약](../../wiki/backend/patterns/supervisor-graph-contracts.md), [마이그레이션 배포 의존성](../../wiki/ops/migration-deploy-deps.md)
- 선례: claude-agent-e2e-fixes(강제 tool_choice·max_output_tokens 정책), stock-analysis-agents 중간 점검 C1(내부 전용 필드가 HTTP 본문으로 새는 구멍)

---

## 2. 범위

### 2.1 포함

- [ ] domain 정책: 모델 이름 → 받는 effort 단계 목록 (미지원이면 빈 목록)
- [ ] V105: `agent_definition.reasoning_effort` (NULL 허용, NULL = 모델 기본값)
- [ ] 에이전트 생성·수정·상세 API 에 `reasoning_effort` 추가 (모델이 받지 않는 값은 422)
- [ ] LLM 모델 목록 API 응답에 `reasoning_efforts`(받는 단계 목록) 추가. 저장값이 아니라 정책 계산값이다
- [ ] LLMFactory: provider 별 전달 (Claude `output_config.effort`, OpenAI `reasoning_effort`, Ollama·미지원은 미전달)
- [ ] 실행 경로: `RunAgentRequest.reasoning_effort_override` → 최종값 해석 → 컴파일러의 LLM 생성까지 전달
- [ ] 에이전트 WebSocket subscribe 에 `reasoning_effort` 추가
- [ ] 프론트: 빌더 모델 설정 모달의 effort 선택, 채팅 입력창 툴바 선택 메뉴(바꿀 때까지 유지, 에이전트를 바꾸면 '에이전트 기본'으로 초기화)
- [ ] 프론트 `SubscribeAgentRunPayload` 에 빠진 `attachments` 정리
- [ ] 시장 분석 기본 effort: bootstrap 이 역할별 값(섹션·요약 low, 판단·시나리오·복기 medium)을 넣고, 로컬 기존 11개 에이전트는 데이터로 갱신
- [ ] 시장 분석 회차 실측 (effort 적용 전후 토큰·비용 비교)

### 2.2 제외

- 일반 채팅(에이전트 없음) 경로의 effort 선택 — 다음 사이클 후보
- 관리자 모델 화면의 지원 여부 체크박스 — 이름 판정으로 대체(사용자 결정)
- Ollama 계열의 사고 on/off(`reasoning` bool) — 단계 개념이 없어 미지원으로 둔다
- 대화방·세션 단위로 서버에 effort 를 저장하는 일 — 프론트 상태로만 유지

---

## 3. 요구사항

### 3.1 기능 요구사항

| ID | 요구사항 | 우선순위 | 상태 |
|----|----------|----------|------|
| FR-01 | domain 정책 `supported_reasoning_efforts(provider, model_name, base_url)` 가 모델이 받는 단계 목록을 돌려준다. Ollama·self-host(base_url 있음)·이름을 모르는 모델·추론 미지원 모델(gpt-4o, claude-haiku-4-5 등)은 빈 목록이다 | High | Pending |
| FR-02 | `agent_definition.reasoning_effort` 컬럼(V105, NULL 허용, 테이블·컬럼 COMMENT 포함)과 ORM 매핑을 추가한다 | High | Pending |
| FR-03 | 에이전트 생성·수정 API 가 `reasoning_effort` 를 받고 상세 응답에 돌려준다. 그 에이전트 모델이 받지 않는 값이면 422 다. 모델을 바꿔서 저장값이 새 모델에서 무효가 되면 저장 시 422 로 알린다 | High | Pending |
| FR-04 | LLM 모델 목록 응답의 각 모델에 `reasoning_efforts: string[]` 를 넣는다 | High | Pending |
| FR-05 | LLMFactory 가 effort 를 provider 형식으로 바꿔 보낸다. 값이 없으면 지금과 같이 아무것도 보내지 않는다 | High | Pending |
| FR-06 | `RunAgentRequest.reasoning_effort_override` 를 추가한다. 최종값은 덮어쓰기 → 에이전트 저장값 → 없음 순서로 정한다. 실행 모델이 받지 않는 덮어쓰기 값은 무시하고 경고 로그를 남긴다(실행은 계속) | High | Pending |
| FR-07 | 에이전트 WebSocket subscribe 메시지가 `reasoning_effort` 를 받아 FR-06 의 덮어쓰기 값으로 넘긴다 | High | Pending |
| FR-08 | 빌더 모델 설정 모달에 effort 선택을 둔다. 선택한 모델의 `reasoning_efforts` 가 비어 있으면 숨긴다. 첫 항목은 '모델 기본값'(NULL)이다. 모델을 바꿔 현재 값이 목록에 없으면 '모델 기본값'으로 되돌린다 | High | Pending |
| FR-09 | 채팅 입력창 툴바에 effort 메뉴를 둔다. 에이전트 채팅이고 모델이 지원할 때만 보인다. 첫 항목은 '에이전트 기본'이고, 고른 값은 바꿀 때까지 유지하며, 에이전트를 바꾸면 초기화한다 | High | Pending |
| FR-10 | 빌더 테스트 채팅(TestChatView)은 같은 훅을 쓰므로 덮어쓰기 없이 에이전트 저장값으로 동작한다 | Low | Pending |
| FR-11 | 시장 분석 bootstrap 이 역할별 기본 effort 를 넣는다(섹션 6·요약 low, 매수·매도 판단·시나리오·복기 medium). 모델이 받지 않으면 넣지 않는다 | Medium | Pending |
| FR-12 | `ai_run` 에서 실제 적용 effort 를 확인할 수 있어야 한다(기록 위치는 Design 에서 정함) | Medium | Pending |

### 3.2 비기능 요구사항

| 구분 | 기준 | 측정 방법 |
|------|------|-----------|
| 호환성 | effort 미설정 에이전트의 LLM 요청 kwargs 가 변경 전과 같다 | 팩토리 단위 테스트(kwargs 동등 비교) |
| 안정성 | 모델이 받지 않는 effort 는 API 에 절대 나가지 않는다 | 정책·팩토리 테스트 + 실호출 1회씩(Claude·OpenAI) |
| 보안 | 덮어쓰기 값은 허용 단계 문자열만 받는다(임의 문자열 주입 불가) | 스키마 Literal·422 테스트 |
| 아키텍처 | 판정은 domain, provider 변환은 infrastructure | verify-architecture |

---

## 4. 성공 기준

### 4.1 완료 정의

- [ ] SC-1: effort 미설정 에이전트 실행의 LLM 생성 인자가 변경 전과 같다(회귀 0)
- [ ] SC-2: 에이전트 저장값과 채팅 덮어쓰기 값이 실제 API 요청에 실린다(Claude·OpenAI 실호출 각 1회)
- [ ] SC-3: Ollama·gpt-4o 모델 에이전트는 빌더·채팅에 메뉴가 없고, 덮어쓰기를 보내도 무시된다
- [ ] SC-4: 채팅에서 고른 값이 다음 메시지에도 유지되고, 에이전트를 바꾸면 '에이전트 기본'으로 돌아간다
- [ ] SC-5: 시장 분석 회차 실측에서 종목당 비용이 effort 미설정(Sonnet 5.5 기본 high)보다 낮고, 리포트 6섹션이 정상 완료된다
- [ ] 백엔드·프론트 단위 테스트 통과, master 상시 실패 목록 외 새 실패 0

### 4.2 품질 기준

- [ ] 백엔드 TDD(Red → Green), 프론트 Vitest + RTL + MSW
- [ ] 수정 파일 ruff·eslint 새 오류 0
- [ ] api-contract-sync 체크리스트 통과

---

## 5. 위험과 대응

| 위험 | 영향 | 가능성 | 대응 |
|------|------|--------|------|
| 모델별 허용 단계가 공식 API 와 다르다(예: gpt-5.1 `none`, gpt-5 `minimal`, Sonnet 4.6 에 `xhigh` 없음) | High | Medium | Design 에서 공식 문서로 표를 확정하고 출처를 정책 docstring 에 남긴다. 모델별 실호출 확인을 DoD 에 넣는다 |
| langchain 의 전달 방식이 기대와 다르다(`output_config` 가 그대로 실리는지) | High | Low | langchain-anthropic 1.6.1 에 `output_config` 필드가 있다. 요청 본문을 가로채 확인하는 테스트와 실호출 1회 |
| 저장값과 모델이 어긋난다(모델 교체 후 남은 값, DB 직접 수정) | Medium | Medium | 실행 시점에 다시 판정해 무효 값은 보내지 않는다(실패 대신 기본값) |
| 덮어쓰기 필드가 HTTP 본문으로 노출된다(C1 선례) | Medium | Low | 이 필드는 사용자 노출이 의도된 값이다. 허용 문자열만 받고 실행 모델 기준으로 다시 걸러서 위험을 없앤다. 노출 경로(WS·REST)를 Design 에 명시한다 |
| effort `max`·`xhigh` 선택으로 비용이 크게 늘어난다 | Medium | Medium | 메뉴에 비용 안내 문구를 둔다. 토큰 상한은 기존 에이전트 토큰 상한 기능을 따른다 |
| 서브 에이전트·supervisor 의 적용 범위가 모호하다 | Medium | Medium | Design 에서 결정한다(실행 1건 안의 모든 LLM 호출에 적용할지, 선택한 에이전트 자신에게만 적용할지) |

---

## 6. 영향 분석

### 6.1 바뀌는 자원

| 자원 | 유형 | 변경 내용 |
|------|------|-----------|
| `agent_definition` | DB(V105) / ORM | `reasoning_effort VARCHAR(16) NULL` 추가 |
| 에이전트 생성·수정·상세 스키마 | API | `reasoning_effort` 필드 추가(선택) |
| LLM 모델 목록 응답 | API | `reasoning_efforts` 계산 필드 추가 |
| `RunAgentRequest` | 내부 스키마 | `reasoning_effort_override` 추가 |
| `/ws/agent/{room}` subscribe | WS 계약 | `reasoning_effort` 선택 필드 |
| `LLMFactory.create` | 인프라 | effort 인자 추가(기본 None) |
| `LLMFactoryInterface` | domain 포트 | 시그니처 확장(기본값으로 기존 호출자 무변경) |

### 6.2 현재 사용처

| 자원 | 작업 | 코드 경로 | 영향 |
|------|------|-----------|------|
| agent_definition | READ/WRITE | 에이전트 저장소, `/agents/my`, 상세, 생성, 수정 | ORM 매핑 컬럼이라 **V105 미적용 시 전 경로 SQL 에러** → 배포 순서 문서화 |
| LLMFactory.create | CALL | workflow_compiler(:734, :2139), blueprint·graph_rag·grounding 등 | 기본값 None 이면 무변경 — 호출자 전수 확인 |
| RunAgentRequest | CREATE | 에이전트 REST·WS, 웹훅·스케줄·백그라운드, eval_sweep, ragas, 시장 분석 어댑터 | 새 필드 기본 None — 무변경 |
| LLM 모델 목록 | READ | 빌더, 관리자 모델 화면, ChatPage(vision 판정) | 필드 추가만 |
| WS subscribe | READ | ChatPage, TestChatView | 선택 필드 |

### 6.3 확인

- [ ] 위 사용처 전부 변경 후 동작 확인
- [ ] 권한 변경 없음
- [ ] 필드 추가만 있고 제거·이름 변경 없음

---

## 7. 아키텍처 고려사항

### 7.1 프로젝트 수준

Enterprise(엄격한 레이어 분리 Thin DDD — `idt/CLAUDE.md`)를 따른다.

### 7.2 핵심 결정

| 결정 | 선택지 | 선택 | 근거 |
|------|--------|------|------|
| 저장 위치 | llm_model / agent_definition | agent_definition | 사용자 결정 — 에이전트마다 다른 값 |
| 지원 판정 | 모델 이름 정책 / 관리자 체크 | 모델 이름 정책 | 사용자 결정. sampling_policy 선례 |
| 노출 단계 | 모델이 받는 전부 / 공통 3단계 | 모델이 받는 전부 | 사용자 결정 |
| 일반 채팅 | 포함 / 제외 | 제외 | 사용자 결정 — 다음 사이클 |
| 채팅 선택 유지 | 바꿀 때까지 / 1건 | 바꿀 때까지 | 사용자 결정 — 에이전트 전환 시 초기화 |
| 기본값 | 모델 기본(NULL) | NULL | 사용자 결정 — 기존 동작 보존 |
| 프론트 상태 | ChatPage state(useRag 패턴) | useRag 와 같은 경로 | 조사: ChatInput prop → ActiveStream → useAgentRunStream subscribe |

### 7.3 데이터 흐름

```
빌더 모달 ─ PATCH /agents/{id} {reasoning_effort} ─▶ agent_definition.reasoning_effort
채팅 툴바 ─ WS subscribe {reasoning_effort} ─▶ RunAgentRequest.reasoning_effort_override
                                                     │
                     최종값 = override ?? agent 저장값 ?? None
                                                     │
                   domain 정책으로 실행 모델 기준 재판정(무효 → None)
                                                     │
LLMFactory.create(model, temperature, effort) ─▶ Claude output_config.effort / OpenAI reasoning_effort
```

---

## 8. 규칙 전제

- `idt/CLAUDE.md`: DDL 테이블·컬럼 COMMENT 필수, 함수 40줄·if 중첩 2단계 제한, print 금지
- `idt_front/CLAUDE.md`: 런타임 상수는 컴포넌트 파일에서 export 금지(`as const` 는 `src/types/*.ts`)
- 마이그레이션 번호: V103·V104 는 document-theme 예약 → **V105**
- 로컬 DB 는 flyway 이력이 없다 — SQL 직접 적용 후 메모리에 '적용됨(재적용 금지)' 기록

---

## 9. 다음 단계

1. `/pdca design agent-reasoning-effort` — 모델별 허용 단계 표(공식 문서 근거), 서브 에이전트 적용 범위, ai_run 기록 위치, 설계안 3개 비교
2. 모듈 단위 구현(`/pdca do --scope module-N`)
3. 시장 분석 회차 실측(SC-5)

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-11-27 | 최초 작성 (사용자 결정: 에이전트별 저장·이름 판정·모델별 전체 단계·에이전트 채팅만·바꿀 때까지 유지·기본 NULL) | 배상규 |
