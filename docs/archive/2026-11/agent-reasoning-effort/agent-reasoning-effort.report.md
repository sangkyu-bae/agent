# agent-reasoning-effort 완료 보고서

> **요약**: 에이전트별 추론 강도(effort) 저장, 에이전트 채팅의 메시지별 선택, 모델 이름 기반 지원 판정, provider 별 전달을 구현했다. SC-5(시장 분석 회차 비용 실측)는 평일 장중으로 이월했다.
>
> **프로젝트**: sangplusbot (Agent Builder)
> **작성자**: 배상규
> **작성일**: 2026-11-29
> **상태**: 완료 (SC-5 이월)
> **브랜치**: `feature/agent-reasoning-effort` (worktree `../wt/agent-reasoning-effort`, base 7a498bf, 미커밋)

---

## Executive Summary

### 1.1 개요

| 항목 | 내용 |
|------|------|
| 기능 | 에이전트 추론 강도(reasoning effort) 설정 |
| 기간 | 2026-11-27 ~ 2026-11-29 |
| 설계안 | C(절충) — domain 정책 모듈 + 공용 해석 헬퍼 + `ai_run` 기록 |
| 모듈 | 6개 (백엔드 3, 프론트 2, 시장 분석 1) |

### 1.2 결과 요약

| 항목 | 값 |
|------|----|
| Match Rate | 95.6% → Act-1 후 **97.4%** (정적) |
| Critical | 0 |
| 성공 기준 | 5개 중 4개 충족, 1개 이월(SC-5) |
| 백엔드 전체 회귀 | 실패 55건 = master 상시 실패(새 실패 0) |
| 프론트 전체 회귀 | 실패 15건 = 상시 10 + 부하 일시 실패 5(단독 재실행 전부 통과) |
| tsc / eslint | 211 = master / 수정 파일 경고 수 무변동 |

### 1.3 제공한 가치

| 관점 | 내용 |
|------|------|
| **문제** | 플랫폼이 추론 강도를 보내지 않아, 사고가 기본으로 켜진 신형 모델(Sonnet 5.5 등)이 항상 모델 기본값 `high` 로 돌았다. 정해진 틀을 채우는 작업에도 사고 토큰을 썼다. |
| **해결** | `agent_definition.reasoning_effort`(V105)에 저장하고, 실행 요청에서 덮어쓸 수 있게 했다. 모델이 받는 단계는 domain 정책이 모델 이름으로 판정한다. Claude 는 `output_config.effort`, OpenAI 는 `reasoning_effort` 로 보낸다. 받지 않는 값은 저장 시 422, 실행 시 재판정, 팩토리 최종 필터의 세 겹으로 막는다. |
| **기능·UX 효과** | 빌더 모델 설정 모달에서 '추론 강도'를 고른다(지원 모델만 표시). 에이전트 채팅 입력창에서 메시지마다 고르고, 바꿀 때까지 유지되며, 에이전트를 바꾸면 '에이전트 기본'으로 돌아간다. qwen 같은 로컬 모델과 gpt-4o 에서는 메뉴가 없다. |
| **핵심 가치** | 같은 모델로 작업마다 비용과 깊이를 맞출 수 있다. 실호출로 Sonnet 5.5(effort low)·gpt-5.1(effort low) 모두 400 없이 동작하고 `ai_run` 에 실제 적용값이 남는 것을 확인했다. 시장 분석 에이전트 11개에 역할별 기본값(섹션·요약 low, 판단·시나리오·복기 medium)을 넣었다. |

## 1.4 성공 기준 최종 상태

| SC | 결과 | 근거 |
|----|------|------|
| SC-1 effort 미설정 에이전트의 LLM 생성 인자 무변경 | ✅ | effort None 이면 `create(model, temperature)` 호출 형태 유지(`workflow_compiler.py`), 모델 추가 조회 없음(`run_agent_use_case.py` `_resolve_reasoning_effort`). 팩토리 동등성 테스트, 백엔드 회귀 새 실패 0 |
| SC-2 저장값·덮어쓰기 값이 실제 요청에 실림 | ✅ | 2026-11-27 실호출: Sonnet 5.5 → `output_config={effort:"low", format:{SupervisorDecision}}`·thinking 없음, gpt-5.1 → `reasoning_effort:"low"`·temperature 생략, 둘 다 200·`ai_run.reasoning_effort=low` |
| SC-3 미지원 모델은 메뉴 없음·값 무시 | ✅ | 정책 빈 튜플(ollama·self-host·gpt-4o·haiku-4-5 등), 모달·채팅 메뉴 숨김 테스트, 무효 덮어쓰기는 경고 로그 후 저장값으로 낙하 |
| SC-4 선택 유지·에이전트 전환 시 초기화 | ✅ | Act-1 에서 A→B→A 되살아남(I-1) 수정 — 에이전트가 바뀌면 렌더 중 선택을 비움. 테스트 통과 |
| SC-5 시장 분석 회차 비용 감소·6섹션 완료 | ⏳ 이월 | 수동 회차도 휴장 판정(09:10 이후 오늘 지수 봉 없음)을 받아 주말엔 측정 불가. 스크립트 준비 완료, 평일 장중 1회 측정 예정(기준 회차 #69: gpt-5.1, 3종목, $0.58) |

**충족률: 4/5 (SC-5 이월)**

## 1.5 결정 기록

| 단계 | 결정 | 따랐는가 | 결과 |
|------|------|----------|------|
| Plan | 저장은 에이전트마다(`agent_definition`) | ✅ | V105 컬럼 + 생성·수정·상세·포크 경로 |
| Plan | 지원 판정은 모델 이름 정책(관리자 체크 없음) | ✅ | `domain/llm/reasoning_effort_policy.py`, 새 모델은 표 수정 절차(설계 §10.4) |
| Plan | 단계는 모델이 받는 전부 | ✅ | Sonnet 4.6 에 xhigh 없음 등 모델별 노출 |
| Plan | 에이전트 채팅만(일반 채팅 제외) | ✅ | 일반 채팅은 다음 사이클 후보 |
| Plan | 채팅 선택은 바꿀 때까지 유지, 기본값 NULL | ✅ | Act-1 로 초기화 범위 보정 |
| Design | 설계안 C | ✅ | 해석 헬퍼는 공용 모듈 `resolve_run_effort` 로 뽑음(최상위·서브·승인 재개 공용) |
| Design | Claude 는 `reasoning_effort` 필드 대신 `output_config` | ✅ | langchain 필드는 xhigh 지원 모델에서 thinking 을 자동으로 켬 → 실호출에서 thinking 없음 확인 |
| Design | OpenAI temperature 분기 | 변경 | langchain-openai `validate_temperature` 가 이미 처리 → 분기 제거, 설계 v0.2 반영 |
| Do | 채팅 메뉴 첫 항목은 '에이전트 기본'만 | ✅(사용자 결정) | 목록 API 에 effort 가 없어 저장값 표시 생략 |
| Do | 시장 분석 실측은 평일 effort 적용 1회 | ✅(사용자 결정) | SC-5 이월 |

---

## 2. 관련 문서

| 단계 | 문서 |
|------|------|
| Plan | `docs/01-plan/features/agent-reasoning-effort.plan.md` |
| Design | `docs/02-design/features/agent-reasoning-effort.design.md` (v0.2) |
| Check | `docs/03-analysis/agent-reasoning-effort.analysis.md` (Act-1 포함) |

---

## 3. 완료 항목

### 3.1 기능 요구사항

| ID | 내용 | 상태 |
|----|------|------|
| FR-01 | 모델 이름 → 받는 단계 정책 | ✅ |
| FR-02 | V105 `agent_definition.reasoning_effort` + ORM | ✅ |
| FR-03 | 생성·수정·상세 API + 422 `REASONING_EFFORT_NOT_SUPPORTED`(supported 포함), PATCH 생략=무변경·null=해제 | ✅ |
| FR-04 | 모델 목록 `reasoning_efforts` | ✅ |
| FR-05 | 팩토리 provider 별 전달 | ✅ |
| FR-06 | `reasoning_effort_override` + 실행 시 재판정(무효 → 경고 후 낙하) | ✅ |
| FR-07 | WS subscribe `reasoning_effort` | ✅ |
| FR-08 | 빌더 모달 '추론 강도' | ✅ |
| FR-09 | 채팅 툴바 메뉴 | ✅ |
| FR-10 | 빌더 테스트 채팅은 저장값으로 동작 | ✅ |
| FR-11 | 시장 분석 역할별 기본 effort(bootstrap + 로컬 11개 데이터) | ✅ |
| FR-12 | `ai_run.reasoning_effort` 기록 | ✅ |

### 3.2 비기능 요구사항

| 구분 | 결과 |
|------|------|
| 호환성 | effort 미설정 시 요청 무변경(테스트·회귀) |
| 안정성 | 받지 않는 값은 API 로 나가지 않음(세 겹 방어 + 실호출) |
| 보안 | 덮어쓰기는 Literal 7종만, REST 노출은 의도된 것이며 `reference_context` 는 계속 숨김(계약 테스트) |
| 아키텍처 | 판정 domain, 변환 infrastructure, domain 에 외부 의존 없음 |

### 3.3 산출물

| 구분 | 주요 파일 |
|------|-----------|
| 백엔드 신규 | `db/migration/V105__add_reasoning_effort.sql`, `src/domain/llm/reasoning_effort_policy.py`, `src/application/agent_builder/reasoning_effort.py` |
| 백엔드 수정 | `llm_factory.py`, `interfaces.py`, `domain/agent_builder/schemas.py`, `agent_builder` schemas·create·update·get·fork·auto_fork, `run_agent_use_case.py`, `workflow_compiler.py`, `tracker.py`, `agent_run` 엔티티·저장소·ORM, `llm_model/schemas.py`, `ws_schemas.py`·`ws_router.py`, `agent_builder_router.py`, 시장 분석 `default_prompts`·`bootstrap_agents`·`ports`·`agent_creator` |
| 프론트 신규 | `types/reasoningEffort.ts`, `utils/reasoningEffort.ts`, `components/chat/EffortMenu.tsx` |
| 프론트 수정 | `types`(llmModel·agentBuilder·agentStore·websocket·chat), `agentDetailMapping.ts`, `ModelSettingsModal.tsx`, `LeftConfigPanel.tsx`, `AgentBuilderPage`, `ChatInput.tsx`, `ChatPage`, `useAgentRunStream.ts`, 테스트 MSW 핸들러 |
| 테스트 | 백엔드 신규 9개 파일 + 기존 10개 파일 보강, 프론트 신규 4개 파일 + 기존 5개 파일 보강 |

---

## 4. 미완료 항목

### 4.1 다음으로 넘김

| 항목 | 이유 | 다음 조치 |
|------|------|-----------|
| SC-5 시장 분석 회차 실측 | 주말엔 휴장 판정으로 회차가 건너뜀 | 평일 09:10 이후 scratchpad `effort_round.py` 실행(worktree idt cwd, 메인 venv, `OUT=`), #69 와 비교. 8000 서버에 회차가 돌지 않을 때 실행(인프로세스 앱 기동 시 recover() 가 running 회차를 회수) |
| M-3 | 프론트가 PATCH 에 effort 를 항상 보내므로, DB 에서 무효가 된 저장값이 있으면 이름만 고쳐도 422 | 422 응답의 `supported` 로 안내하거나 변경 시에만 전송 |
| M-4 | DB 에 Literal 밖 문자열이 있으면 에이전트 로드 실패 | 로드 시 모르는 값은 None 으로 낮추기 |
| M-7 | gpt-5.1 변형(`-chat-latest`·`-codex`)의 실제 단계 미확인 | 등록 시 §10.4 절차 |
| M-8 | 백그라운드 전송에는 채팅에서 고른 effort 가 실리지 않음 | 백그라운드 잡 요청에 덮어쓰기 전달 |
| M-9 | 422 의 `supported` 목록을 화면이 쓰지 않음 | 저장 실패 안내에 표시 |
| 일반 채팅 effort | Plan 범위 밖(사용자 결정) | 다음 사이클 후보 |

### 4.2 보류

없음.

---

## 5. 품질 지표

### 5.1 최종 분석

| 축 | 점수 |
|----|------|
| 구조 | 96% |
| 기능 | 96% (Act-1 후) |
| API 계약 | 99% (Act-1 후) |
| **Match Rate(정적)** | **97.4%** |

### 5.2 해결한 문제

| 문제 | 해결 |
|------|------|
| I-1 채팅 선택이 A→B→A 로 되살아남 | 에이전트가 바뀌면 렌더 중 `{agentId, null}` 로 비움 |
| M-1 테스트 MSW 목에 지원 단계 없음 | 모델 3개에 `reasoning_efforts` 추가 |
| M-2 모델 목록을 못 읽을 때 저장하면 effort 가 조용히 해제 | 목록·현재 모델이 없으면 저장값 유지 |
| M-6 WS docstring 누락 | wire protocol 에 추가 |
| 설계와 코드 어긋남(temperature 분기·헬퍼 이름·컴포넌트) | 설계 v0.2 로 코드에 맞춤 |

---

## 6. 회고

### 6.1 잘된 점

- 기존 temperature·token_limit 경로를 그대로 따라가 영향 범위를 예측하기 쉬웠다(저장값 + 덮어쓰기 + 단일 해석 지점).
- 공급사 SDK 의 `create` 를 감싸 실제 요청 인자를 기록하는 실호출 스크립트로, 단위 테스트가 못 잡는 "format 과 effort 가 한 `output_config` 로 합쳐지는지"를 확인했다.
- 라이브러리 코드를 먼저 읽어서 두 가지 함정을 설계 전에 피했다(langchain-anthropic 의 thinking 자동 켜짐, langchain-openai 의 temperature 자동 제거).

### 6.2 아쉬운 점

- 기존 테스트가 "모델 조회 정확히 1회"를 단언하고 있어, 조회를 조건부로 바꾸는 설계를 뒤늦게 좁혔다.
- 스크립트로 import 줄을 넣다가 여러 줄 import 블록 안에 끼워 넣는 사고가 2번 있었다.
- 프론트 전체 회귀가 PC 절전으로 수천만 ms 짜리 허위 실패를 내고 1시간 제한에 걸려 다시 돌렸다.
- gap-detector 보고서 본문이 두 번 유실돼 하위 에이전트 기록 파일에서 꺼냈다.

### 6.3 다음에 해 볼 것

- 실행 경로를 바꿀 때는 기존 테스트의 호출 횟수 단언을 먼저 검색한다.
- import 삽입 같은 코드 편집은 스크립트 대신 Edit 도구로 한다.
- 긴 회귀는 시작 전에 절전 설정을 확인하거나, 파일 묶음 단위로 나눠 돌린다.

---

## 7. 프로세스 개선 제안

| 대상 | 제안 |
|------|------|
| 휴장 판정 | `is_holiday` 가 평일 여부를 보지 않고 날짜만 비교한다. 수동 회차의 주말 동작을 정할 때 함께 검토(이번 범위 밖, 보고만) |
| 비용 집계 | 회차 #71 이 3종목 분석인데 토큰 0 으로 기록된 이력이 있다(미조사) |
| 배포 | V105 는 두 컬럼 모두 ORM 매핑 — 미적용 배포 시 에이전트 조회·실행 전부 SQL 에러. 운영 순서는 V103·V104(document-theme) 다음 |

---

## 8. 다음 단계

### 8.1 바로 할 일

1. 커밋·PR(`feature/agent-reasoning-effort` → master). PR 설명에 V105 배포 순서와 SC-5 이월을 적는다.
2. 평일 장중 SC-5 실측 → 이 보고서 §1.4 갱신.
3. 머지 확인(`gh pr view` MERGED) 후 archive, worktree 정리(`idt_front/node_modules` junction 먼저 제거).

### 8.2 다음 사이클 후보

- 일반 채팅(에이전트 없음) effort 선택
- 백그라운드 전송·422 안내(M-8·M-9)
- 에이전트 목록 API 에 effort 를 넣어 채팅 메뉴에 저장값 표시

---

## 9. 변경 기록

### v1.0.0 (2026-11-29)

- 추가: 에이전트별 추론 강도 저장(V105), 채팅 메시지별 추론 강도 선택, 모델별 지원 단계 노출, `ai_run` 적용값 기록, 시장 분석 역할별 기본값
- 수정: WS subscribe 타입의 `attachments` 누락

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 1.0 | 2026-11-29 | 최초 작성(SC-5 이월) | 배상규 |
