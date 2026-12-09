# wizard-tool-dependencies Planning Document

> **Summary**: LLM 이 도구 id 를 옮겨 적다 서버 UUID 를 틀려 추천이 버려지는 문제를 짧은 별칭 + 이름 보정으로 막고, Fix 탭 도구 유실·프롬프트 인자 안내·역할 분담 도구 배정을 함께 바로잡는다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-07
> **Status**: Draft (v0.2) — **Design 보류: tool-recommendation-coverage·llm-routing-hardcoded-openai 머지 후 시작**
> **Base**: master `42c55b9a` (Design 시 머지 후 master 로 갱신)
>
> **v0.2 범위 조정**: 선별기 별칭·서버 묶음·top_k 는 다른 세션의 `tool-recommendation-coverage`(module-1~4 완료, `domain/tool_selection/aliasing.py`)가 맡는다. 이 사이클은 그 모듈을 **재사용**해 나머지 4곳(composer·planner, 역할 계획기, 프롬프트 생성기, auto_agent_builder)에 넓히고 A-4·A-5·A-6 을 다룬다. composer·planner 생성부는 `llm-routing-hardcoded-openai`(module-1~4 완료)가 고치므로 그 머지 뒤에 손댄다.
> **출처**: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md` A-1~A-6 (E2E P1-4)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 자연어로 보고서 에이전트를 만들면 재무 도구가 빠져 보고서 재무 장이 빈다. 진단해 보니 선별기 LLM 은 `get_financials` 를 고르지만 `mcp:{서버UUID}:{도구}` 의 서버 UUID 를 다른 서버 것으로 옮겨 적어(3/3) 화이트리스트에서 조용히 버려진다. 같은 긴 id 를 LLM 에 보여 주고 받아 적게 하는 곳이 다섯 군데 더 있다. 이와 함께 Fix 탭이 도구를 말없이 빼고, 프롬프트가 "종목명으로 조회" 같은 틀린 인자를 안내하며, 역할 분담이 변환 도구를 하위에 배정한다. |
| **Solution** | LLM 에는 `t1`·`t2` 같은 짧은 별칭만 보여 주고 서버가 원래 id 로 되돌린다. LLM 이 원래 id 를 쓰더라도 도구 이름이 후보 중 하나뿐이면 올바른 id 로 보정한다. Fix 탭은 제거 요청이 없는데 빠진 도구를 되살리고 안내하며, 프롬프트 생성에 도구 입력 인자 요약을 주고, 역할 분담은 결과물·변환 도구를 부모에 고정한다. |
| **Function/UX Effect** | 같은 요청으로 위저드를 돌리면 재무 도구가 빠지지 않고 보고서에 재무 수치가 들어간다. Fix 탭에서 "프롬프트만 다듬어줘"라고 해도 도구가 사라지지 않고, 빠진 도구는 이름으로 알려 준다. 역할 카드에서 문서·변환 도구는 항상 "이 에이전트"에 있다. |
| **Core Value** | 도구를 추가하면 에이전트가 그 도구로 일한다는 약속이, 도구 id 를 옮겨 적는 단계에서 깨지지 않게 한다. MCP 서버가 늘어 UUID 가 많아질수록 커지는 위험을 구조로 없앤다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 선별기 LLM 이 정답 도구를 고르고도 서버 UUID 를 틀리게 옮겨 적어(실측 3/3) 추천이 버려지고, 보고서 재무 장이 빈다 |
| **WHO** | P2 에이전트 소유자(위저드·스튜디오·Fix 탭으로 에이전트를 만드는 사람) |
| **RISK** | 별칭 도입으로 기존 선별·초안 경로가 깨짐 / 이름 보정이 다른 도구로 잘못 연결 / Fix 탭 되살리기가 사용자의 제거 의도를 무시 |
| **SUCCESS** | E2E ③ 요청 위저드 도구 단계 5회 모두 `get_financials` 포함·버려진 id 0 / 실행 보고서 재무 장에 수치 / Fix "프롬프트만" 요청 후 도구 수 유지 / 역할 카드에서 결과물·변환 도구가 하위에 없음 |
| **SCOPE** | (v0.2) 백엔드: tool-recommendation-coverage 의 별칭 모듈 재사용 + 이름 유일 보정을 LLM 도구 id 출력 4곳(composer·planner, 역할 계획기, 프롬프트 생성기, auto_agent_builder)에 적용 + Fix 탭 유실 보정 + 프롬프트 인자 요약 + 역할 배정 규칙 / 프론트: 안내 표시(필요 시). 선별기는 범위 밖(다른 사이클) |

---

## 1. Overview

### 1.1 Purpose

LLM 이 도구를 고르는 모든 경로에서 "고른 도구가 id 표기 때문에 버려지는" 일을 없애고, 고른 도구가 프롬프트·역할 배정·Fix 탭을 거치며 바르게 유지되게 한다.

### 1.2 Background — 진단 결과 (2026-12-07, master 42c55b9a, 서버 8000)

- 위저드 파이프라인 `stop_after=tools` 5회: 매번 같은 4개(공시 목록·현재가·주가 이력·문서생성기), 단계 상태 ok. 결과가 흔들리지 않고 **항상 재무 도구가 빠진다**.
- 같은 후보 67개(빌트인 제외)·같은 모델(gpt-4o-mini, temperature 0)로 선별기를 직접 호출(3회): 모델은 `get_financials` 를 고르지만 `mcp:de681d81…(KIS):get_financials` 로 출력 — 실제는 `mcp:dab84266…(DART):get_financials`. `sanitize` 가 후보 밖 id 로 버림(3/3).
- 프롬프트만 바꾼 변형("항목마다 빠짐없이")은 더 나빴다: 서버 id 만 출력하거나 `list_disclosures` 서버도 바꿔 적어 3회 중 2회 3개만 남음 → **프롬프트 문구가 아니라 id 표기 문제**.
- `find_corp` 는 6자리 종목코드를 받아 DART 고유번호를 돌려주는 도구라 "종목명 → 코드" 변환기가 아니다. 공시·시세 도구가 6자리 코드를 직접 받고 실행 시 LLM 이 종목명을 코드로 바꿨으므로(12-07 실행 symbol 005930) 필수 의존성으로 다루지 않는다.
- LLM 에 긴 도구 id 를 보여 주고 받아 적게 하는 곳(코드 확인):

| 위치 | 용도 | 지금 처리 |
|---|---|---|
| `infrastructure/tool_selection/llm_tool_selector.py` | 위저드 도구 추천, 일반 채팅 도구 선별(`main.py` 2곳) | 후보 밖 id 버림(`sanitize`) |
| `application/agent_composer/composer.py`·`planner.py` | 스튜디오 자연어 초안·Fix 탭, 빌드 계획 도구 힌트 | 후보 밖 id 버림(`drop_unknown_tools`) — `internal:` 접두사만 보정(builder-doc-type-guard) |
| `infrastructure/agent_create_pipeline/role_planner.py` | 위저드 역할 분담 | 담당별 `tool_ids` |
| `infrastructure/prompt_composer/adapter.py` | 프롬프트 도구별 지침 | `unknown_tool_ids` 로 관측 |
| `application/auto_agent_builder/agent_spec_inference_service.py` | 예전 자동 생성 경로 | `tool_ids` 그대로 |

### 1.3 Related Documents

- 문제 정리: `docs/03-analysis/nl-agent-builder-issues-2026-12-07.md`
- E2E 보고서: `docs/03-analysis/nl-agent-builder-e2e-2026-12-05.md` P1-4
- 선별기 원설계: tool-recommender (archive), agent-create-wizard (archive)
- 관련 종료 사이클: builder-doc-type-guard(Fix 탭 `internal:` 보정), wizard-role-subagents(역할 분담)
- 진단 스크립트: scratchpad `wtd_probe.py`(파이프라인 5회), `wtd_prompt_ab.py`(선별기 A/B), `wtd_catalog.py`(후보 설명)

---

## 2. Scope

### 2.1 In Scope

- [ ] (v0.2) 별칭: tool-recommendation-coverage 의 `aliasing.py`(AliasBook·resolve)를 재사용. 여기에 없으면 "이름 유일 보정"(FR-02 ③)만 그 모듈에 추가 제안 — 새 별칭 모듈을 따로 만들지 않는다
- [ ] 적용 4곳: composer·planner, 역할 분담 계획기, 프롬프트 생성기, auto_agent_builder 사양 추론 (선별기는 tool-recommendation-coverage 가 적용 — 범위 밖)
- [ ] 보정·버림 관측: 보정된 id 와 버린 id 를 로그와 기존 결과 필드(dropped/notes)에 남김
- [ ] A-5 Fix 탭: 현재 설정에 있던 도구가 초안에서 빠졌고 요청에 제거 의도가 없으면 되살리고 "유지한 도구: X" 안내, 제거 의도가 있으면 "빠진 도구: X" 안내
- [ ] A-4 프롬프트 인자 안내: 프롬프트 생성기에 도구 입력 인자 요약(이름·설명, 예: `symbol — 6자리 종목코드`)을 함께 준다. 요약을 얻을 수 없으면 지금처럼
- [ ] A-6 역할 분담: 결과물·변환 도구는 하위에 배정하지 않는다(서버가 강제). 배정되지 않은 수집 도구는 부모에 남기고 카드에 "이 에이전트가 직접 사용"으로 표시
- [ ] 테스트(TDD) + 진단 재실행(5회) + 화면 실런 1회(위저드 → 저장 → 실행, Fix 탭)

### 2.2 Out of Scope

- "요청 키워드 → 필수 도구" 규칙, 도구 의존성 메타데이터(`find_corp` 류 자동 포함)
- 선별 모델 교체·top_k 조정(별칭 적용 후 재측정해 필요 시 별도)
- 하위 에이전트 근거 절단·결과 길이(C 묶음), 프롬프트의 담당 목록 불일치(B 묶음) — sub-agent-handoff-quality
- LLM 공급자 경유(F) — llm-routing-hardcoded-openai
- 일반 채팅 도구 선별의 화면 확인(같은 선별기를 쓰므로 단위 테스트로만 확인)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 도메인 정책이 후보 목록으로 `별칭 ↔ 원래 id` 표를 만든다. 같은 후보 목록이면 같은 별칭(입력 순서 기준, 결정적) | High | Pending |
| FR-02 | LLM 출력 해석 순서: ① 별칭 ② 후보에 있는 원래 id ③ 원래 id 형태(`mcp:{x}:{name}`·`internal:{name}`·`{name}`)에서 도구 이름을 뽑아 후보 중 그 이름이 **하나뿐**이면 그 id ④ 버림. 이름이 둘 이상 서버에 있으면 보정하지 않는다 | High | Pending |
| FR-03 | ~~선별기 별칭~~ → (v0.2) tool-recommendation-coverage 가 구현. 이 사이클은 SC-1 로 통합 결과만 재확인 | — | 이관 |
| FR-04 | composer·planner 도 같은 정책을 쓴다(후보 블록 별칭화, workers·matched_tool_ids·tool_hints 해석). 기존 `internal:` 보정은 이 정책으로 흡수 | High | Pending |
| FR-05 | 역할 분담 계획기·프롬프트 생성기·auto_agent_builder 사양 추론도 같은 정책으로 후보를 보여 주고 해석한다 | Medium | Pending |
| FR-06 | Fix 탭(current_config 있는 compose): 현재 설정의 도구가 초안에 없고 요청 문장에 제거 의도(빼/제거/삭제/없애/remove 등)가 없으면 되살리고 notes 에 "유지한 도구: X". 제거 의도가 있으면 되살리지 않고 "빠진 도구: X" | High | Pending |
| FR-07 | 프롬프트 생성기에 도구별 입력 인자 요약(인자 이름 — 설명, 필수 여부)을 준다. 얻는 경로는 Design 에서 확정(카탈로그 동기화 시 저장 vs 설명의 Args 블록). 없으면 지금처럼 | Medium | Pending |
| FR-08 | 역할 분담 결과에서 결과물·변환 도구(문서·발표·엑셀 생성기, MCP 변환 도구)는 하위에 있으면 부모로 옮긴다(서버 강제). 판정 기준은 Design 에서(카테고리·도구 종류) — 특정 도구명 하드코딩 금지 | Medium | Pending |
| FR-09 | 배정되지 않은 수집 도구는 부모에 남기고 역할 카드에 "이 에이전트가 직접 사용"으로 보인다 | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 별칭으로 프롬프트 길이 감소(후보 67개 × UUID 36자 ≈ 2,400자 절감), LLM 호출 수 변화 없음 | 프롬프트 길이 비교 |
| 호환 | 각 경로의 응답 스키마 변경 없음(필드 추가만) | 기존 테스트 회귀 0 |
| 일반화 | 도구·서버 이름 하드코딩 없음(CLAUDE.md "특화는 데이터로") | 코드 리뷰 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: (통합 확인 — 선별기는 tool-recommendation-coverage) E2E ③ 요청으로 위저드 도구 단계 5회 — 5회 모두 `get_financials` 포함, 버려진 id 0
- [ ] SC-2: 같은 요청으로 위저드 → 저장 → 실행 시 보고서 재무 장에 매출·영업이익 수치가 들어간다
- [ ] SC-3: 선별기 직접 호출 A/B(현재 vs 별칭) 3회씩 — 별칭 쪽 버려진 id 0
- [ ] SC-4: Fix 탭 "도구는 그대로 두고 프롬프트만 간결하게" 후 초안 도구 수가 현재 설정과 같다. 빠졌다 되살린 도구가 있으면 "유지한 도구" 안내
- [ ] SC-5: Fix 탭 "X 도구는 빼줘" 요청이면 X 가 빠지고 "빠진 도구: X" 안내, 되살리지 않음
- [ ] SC-6: 역할 분담 결과에 결과물·변환 도구가 하위에 없다(단위 테스트 + 실런 1회)
- [ ] SC-7: 생성된 프롬프트의 시세·공시 도구 지침이 "6자리 종목코드"를 안내한다(인자 요약을 얻은 경우)
- [ ] SC-8: 이름 보정 — 같은 이름 도구가 두 서버에 있으면 보정하지 않는다(단위 테스트)

### 4.2 Quality Criteria

- [ ] 백엔드 신규·변경 테스트 통과, 전체 회귀 신규 실패 0(master 상시 실패 제외)
- [ ] 프론트 변경 시 테스트·린트 신규 오류 0
- [ ] Gap 분석 90% 이상

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 별칭을 모르는 기존 경로(캐시·로그·테스트 픽스처)가 원래 id 를 기대 | Medium | Medium | 해석은 경계 한 곳에서만, 결과는 항상 원래 id. 해석 ② 로 원래 id 출력도 계속 받음 |
| 이름 보정이 엉뚱한 도구로 연결 | High | Low | 이름이 후보 중 하나뿐일 때만, 그 외엔 버림(SC-8) |
| Fix 탭 되살리기가 제거 의도를 놓침(표현 다양) | Medium | Medium | 제거 의도 판정은 보수적 키워드 + 안내로 사용자가 적용 전에 확인. 되살린 도구는 항상 안내 |
| 입력 스키마를 얻을 경로가 없음(카탈로그에 도구별 스키마 미저장) | Medium | Medium | Design 에서 경로 확인, 없으면 설명의 Args 블록으로 대체(FR-07 "없으면 지금처럼") |
| 결과물·변환 도구 판정이 도구명 하드코딩으로 흐름 | Medium | Medium | 카테고리·도구 종류 같은 데이터 기준으로만 판정(FR-08) |
| 5곳 동시 수정으로 회귀 범위 큼 | Medium | Medium | 정책을 도메인 한 곳에 두고 모듈별로 나눠 적용·테스트 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| 도구 id 별칭·해석 정책 | Domain (신규) | 후보 → 별칭 표, 출력 해석 |
| `LLMToolSelector`·`prompts.py` | Infrastructure | 별칭 나열·해석 |
| `AgentComposer`·`AgentPlanner`·`ComposeAgentUseCase` | Application | 별칭 블록·해석, Fix 탭 유실 보정 |
| `LLMRolePlanner` + 역할 정책 | Infrastructure/Domain | 별칭, 결과물·변환 도구 부모 고정 |
| 프롬프트 생성기 adapter | Infrastructure | 별칭, 인자 요약 |
| auto_agent_builder 사양 추론 | Application | 별칭·해석 |
| (가능성) 도구 카탈로그 동기화 | Infrastructure/DB | 인자 요약 저장 시 컬럼 추가 → 마이그레이션(Design 결정) |
| 위저드 역할 카드 | Front | "이 에이전트가 직접 사용" 표시(FR-09) |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `LLMToolSelector` | READ | 위저드 파이프라인 TOOLS, 일반 채팅 도구 선별(`main.py` 선별기 2곳) | 결과 계약 유지, 두 경로 모두 개선 |
| `ComposeAgentUseCase` | READ | `/agent-composer` 스튜디오 초안·Fix 탭 | notes 문구 추가 |
| `LLMRolePlanner` | READ | 위저드 ROLES 단계 | 배정 결과 변화(의도) |
| prompt_composer | READ | 위저드 PROMPT 단계, 프롬프트 재생성 | 지침 문구 변화(의도) |
| auto_agent_builder | READ | 자동 생성 경로 | 결과 계약 유지 |

### 6.3 Verification

- [ ] 각 경로 기존 테스트 무회귀
- [ ] 일반 채팅 도구 선별 결과가 별칭 적용 후에도 원래 id 로 바인딩됨

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Selected |
|-------|:--------:|
| Enterprise (domain/application/infrastructure 분리) | ☑ |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| id 오류 방지 | 별칭 / 이름 보정 / 둘 다 | 둘 다 (사용자 결정) | 별칭으로 오류 자체를 줄이고 보정으로 남은 경우를 받는다 |
| 적용 범위 | 선별기만 / LLM id 출력 전부 | 전부 5곳 (사용자 결정) | 같은 구조의 위험 |
| Fix 탭 유실 | 안내만 / 되살리고 안내 | 제거 의도 없으면 되살리고 안내 (사용자 결정) | "도구는 그대로"라는 요청이 지켜져야 함 |
| 역할 배정 | 부모 고정 + 미배정 부모 표시 / 강제 배정 | 결과물·변환은 부모, 미배정은 부모 표시 (사용자 결정) | 과잉 배정 방지 |
| 인자 안내 | 스키마 요약 / Args 블록 | 스키마 요약 (사용자 결정, 경로는 Design) | 정확한 인자 형식 |
| 테스트 | pytest / Vitest | TDD | CLAUDE.md 4-4 |

---

## 8. Convention Prerequisites

- [x] idt: 도메인 순수 정책(외부 의존 없음), `uv run python -m pytest`, ruff --fix 는 변경 파일만
- [x] 내부 LLM 호출 `INTERNAL_LLM_TAG`, 보조 LLM 경로 규칙(PII 경계) 유지
- [x] idt_front: 상수는 `src/types/*.ts`, prettier 일괄 금지
- [x] 특화 하드코딩 금지 — 도구·서버 이름으로 분기하지 않음
- 마이그레이션: 기본 없음. FR-07 에서 카탈로그에 인자 요약을 저장하기로 하면 다음 Flyway 번호로 추가(Design 결정)

---

## 9. Next Steps

0. [ ] **선행 조건**: `tool-recommendation-coverage`(별칭 모듈)·`llm-routing-hardcoded-openai`(composer·planner 생성부) 머지 → 메인 pull → 새 base 로 worktree
1. [ ] `/pdca design wizard-tool-dependencies` — `aliasing.py` 재사용 방식(이름 유일 보정 추가 여부), FR-07 인자 요약 경로, FR-08 결과물·변환 도구 판정 기준
2. [ ] worktree 에서 TDD 구현, 진단 스크립트 재실행으로 SC-1·3 측정
3. [ ] 화면 실런(SC-2·4·6)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 초안 — 진단(서버 UUID 오기 3/3, 파이프라인 5/5 재무 누락)·범위 5곳·별칭+이름 보정·A-4/5/6 포함 결정 | 배상규 |
| 0.2 | 2026-12-07 | 다른 세션 tool-recommendation-coverage 와 중복 확인 → 선별기 제외, `aliasing.py` 재사용, 4곳 + A-4/5/6 으로 축소. tool-recommendation-coverage·llm-routing 머지 후 Design (사용자 결정) | 배상규 |
