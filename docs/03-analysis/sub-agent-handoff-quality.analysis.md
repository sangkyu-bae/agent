# sub-agent-handoff-quality Gap 분석 (Check)

> **요약**: 설계 구조는 모두 구현됐다. SC 7개 중 6개 충족, SC-3 하나는 부분 충족이다. 실데이터로 돌린 LLM 요약 2건이 모두 버려졌는데, 원인은 수치 대조 규칙이 날짜 조각과 `%` 표기를 원문에 없는 수치로 잘못 판정하는 데 있다. 요약이 버려지면 결정적 자르기로 대체되므로 실행과 비용 목표에는 영향이 없었다.
>
> **Author**: 배상규
> **Created**: 2026-12-10
> **Status**: Draft
> **Design**: `docs/02-design/features/sub-agent-handoff-quality.design.md` (v0.1, Option C)
> **Plan**: `docs/01-plan/features/sub-agent-handoff-quality.plan.md` (v0.1)
> **구현**: worktree `wt/sub-agent-handoff-quality` (미커밋, `idt/`·`idt_front/`)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 역할 분담 시 수치 누락·비용 증가·프롬프트와 실제 구성 불일치 |
| **WHO** | P2 에이전트 소유자(위저드·Fix 탭으로 역할 분담 에이전트 생성·수정), 그 에이전트 사용자(보고서 수신) |
| **RISK** | LLM 요약이 수치를 바꾸거나 빠뜨림 / 요약 호출이 사용자 스트림에 섞임 / 요약 지연 / Fix 탭 API 계약 변경 |
| **SUCCESS** | E2E ③ 재현에서 당기순이익 포함, 부모 입력 비용이 수정 전보다 낮음, 프롬프트 속 담당 이름이 실제 하위와 일치, 수치 대조 실패 시 결정적 대체 |
| **SCOPE** | ① 참고자료 근거 예산 → ② 하위 결과 요약(조건부)+대조+대체 → ③ 위저드 프롬프트에 실제 담당 → ④ Fix 탭 하위 구성 전달(풀스택) → ⑤ 실측 |

---

## 1. 전략 정합성

| 질문 | 판정 | 근거 |
|---|:-:|---|
| 수치 누락이 해결됐나 | ✅ | 실측 D: master는 4,000자에서 잘라 재무 결과를 통째로 잃었다. worktree는 12,000자를 실어 당기순이익·영업이익·매출액이 남는다. |
| 비용 증가를 막았나 | ✅ | 실측 A: $0.660→$0.493, 입력 토큰 164.8k→124.3k |
| 프롬프트와 실제 구성이 일치하나 | ✅ | 실측 C(위저드): 넘겨준 2개 담당만 쓴다. 실측 B(Fix): 4개 담당이 "별도 재무 담당 두지 않음"으로 정리됐다. |
| 요약을 쓰면서 수치를 지키나 (FR-04/05) | ⚠️ | 실측 요약 채택 0/2(invented_numbers 17, 28). 요약 경로가 사실상 꺼져 있고 항상 자르기로 끝난다. |

Critical급 전략 불일치는 없다. 요약 경로 문제는 안전한 쪽으로 실패하므로 Important로 분류한다.

---

## 2. Success Criteria

| SC | 판정 | 근거 |
|---|:-:|---|
| SC-1 4,000자 뒤의 당기순이익이 하위 입력에 남음 | ✅ | `idt/tests/domain/agent_builder/test_sub_agent_context_policy.py:136` (P-1), `idt/src/domain/agent_builder/sub_agent_context_policy.py:139-149`, 실측 D |
| SC-2 상한 이하면 수정 전과 같은 문자열 | ✅ | `idt/src/application/agent_builder/sub_agent_answer_condenser.py:79-80`, `test_sub_agent_answer_condenser.py:39` (D-1), `test_workflow_compiler_sub_agent.py:446` (W-2), `test_sub_agent_context_policy.py:161` (P-3) |
| SC-3 초과 시 요약 사용, 원문에 없는 수치면 자르기로 대체 | ⚠️ | 단위 테스트 `test_sub_agent_answer_condenser.py:48,60`는 통과하고 대체도 정상 동작한다. 그러나 실데이터에서는 요약이 한 번도 채택되지 않았다(0/2). 오판정 원인은 `numeric_fidelity.py:33-41` |
| SC-4 예외·타임아웃 시 자르기 + warning, 실행 계속 | ✅ | `sub_agent_answer_condenser.py:87-90,142-151`, 테스트 `:74`, `:83` |
| SC-5 위저드·Fix 탭 담당 이름이 실제 구성과 일치 | ✅ | `idt/src/infrastructure/prompt_composer/prompts.py:138-162`, `idt/src/application/agent_create_pipeline/use_case.py:407-416`, `idt/src/application/agent_composer/composer.py:64-82`, 실측 B·C. Fix 결과의 "보고서 담당(본 에이전트)"는 부모 자신을 가리키므로 없는 담당이 아니다. |
| SC-6 E2E ③ 전·후 | ✅ | 실측 A: 최종 답에 순이익 포함, 비용·토큰 감소. 실측 C: 담당 일치 |
| SC-7 회귀 신규 실패 0 | ✅ | 백엔드 16,359 passed. 실패 60·오류 21은 모두 master에도 있던 것이다. 프론트 662 passed. tsc·lint는 이번 근거에 없다(확인 필요). |

**결과: 충족 6, 부분 충족 1**

---

## 3. 점수

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 97% | §11.1 파일이 모두 있다. 신규 2개(`numeric_fidelity.py`, `sub_agent_answer_condenser.py`)와 `collect_sub_agent_parts`(`sub_agent_result.py:42-56`), §8.1 테스트도 모두 있다. K-1은 별도 계약 테스트가 아니라 D-2에 합쳐져 있다. |
| Functional | 88% | 로직은 모두 구현됐다. 감점: 대조 오판정으로 요약 경로가 사실상 안 쓰임(−8), purpose 기록 누락(−2), FR-10 참고자료 원문 글자 수 미기록(−2) |
| Contract | 97% | `POST /api/v1/agents/compose`의 `current_config.sub_agents`가 세 곳에서 일치한다. 백엔드 `idt/src/application/agent_composer/schemas.py:9-26`, 프론트 `idt_front/src/types/agentComposer.ts:11-20`·`idt_front/src/components/agent-builder/fix/FixAgentPanel.tsx:99-103`, 테스트 `FixAgentPanel.test.tsx:120`. 길이 상한(이름 200, 설명 500)은 `SubAgentConfigRequest.description`의 500과 같다. 내부 시그니처 차이(`parts`)로 −3 |
| Runtime | 90% | 실측 A~D 통과, 요약 채택 0/2 |

**Overall = 97×0.15 + 88×0.25 + 97×0.25 + 90×0.35 = 14.6 + 22.0 + 24.3 + 31.5 = 92.3%**

90%는 넘지만 SC-3이 부분 충족이므로 Act-1을 권장한다. 고칠 범위는 작다.

---

## 4. Gap 목록

| # | 심각도 | 확신 | 항목 | 위치 | 내용 |
|---|:-:|:-:|---|---|---|
| G-1 | **Important** | 95% | 수치 대조가 날짜·% 표기를 오판정 | `idt/src/domain/agent_builder/numeric_fidelity.py:33-41` | 원문 날짜를 통째 토큰(`2026-12-09`)으로만 기록하고 본문에서 지운다. 그래서 요약에 나온 `12-09`, `2026`, `09`가 원문에 없는 수치로 잡힌다. 구분자가 다른 날짜(`2026.12.09`↔`2026-12-09`)와 DART식 8자리(`20261209`)도 서로 다른 값으로 본다. `2.52`↔`2.52%`도 불일치로 판정한다. 기존 테스트 `test_numeric_fidelity.py:13`이 이 동작을 정답으로 고정하고 있다. 수정안 시뮬레이션 결과 28→0, 17→4 |
| G-2 | Important | 85% | 요약기가 직접 계산한 값 | `sub_agent_answer_condenser.py:31-38` | 시뮬레이션 후 남은 4건은 요약기가 직접 센 개수라 거부가 맞다. 다만 이 때문에 G-1을 고쳐도 두 번째 케이스는 자르기로 끝난다. 지침에 "개수·합계·비율을 새로 계산하지 않는다"가 없다. |
| G-3 | Minor | 90% | 요약 호출 purpose가 `supervisor`로 기록됨 | `sub_agent_answer_condenser.py:102-111` | `purpose_scope(RunPurpose.SUMMARIZER)`로 감싸지 않았다. 같은 방식의 선례: `idt/src/application/hallucination/grounded_generation.py:143`. resolver의 `purpose="sub_agent_answer"`는 로그 라벨일 뿐이다. |
| G-4 | Minor | 80% | "하위 담당 없음" 규칙이 위저드 밖에도 붙음 | `prompts.py:145-160`, `idt/src/api/routes/prompt_composer_router.py:78-87` | roles를 넘기지 않는 단독 `POST /prompt-composer/compose`(agent_id 지정 가능)도 "하위 담당이 없습니다" 지시를 받는다. 하위 에이전트가 있는 에이전트에 쓰면 실제와 반대 지시가 된다. Fix composer의 빈 목록 처리(`composer.py:70-75`)도 같은 구조지만, 프론트가 항상 목록을 보내므로 영향은 API 직접 호출뿐이다. |
| G-5 | Minor | 100% | `condense()`에 `parts` 인자 추가 | `sub_agent_answer_condenser.py:71-77`, `workflow_compiler.py:3470-3471` | 설계에서는 condense가 안에서 담당별 텍스트를 얻는다. 구현에서는 컴파일러가 `collect_sub_agent_parts`로 구해 넘긴다. condenser가 LangChain 메시지를 몰라도 되므로 오히려 낫다. 설계 문서만 갱신한다. |
| G-6 | Minor | 100% | `_wrap_sub_agent(request_id=)` 추가, `_condense_sub_agent_answer` 분리 | `workflow_compiler.py:1656-1657,3457-3472,3484` | resolver와 로그에 request_id가 필요해서 추가했다. 기본값 `""`라 기존 테스트와 호환된다. 설계 문서만 갱신한다. |
| G-7 | Minor | 100% | 폴백 모델을 None으로 배선 | `idt/src/api/main.py:3612-3618` | 설계 §6은 "OpenAI 폴백 → 실패 시 cut"이다. 구현은 공급자가 모델을 못 주면 바로 예외가 나고 cut으로 간다. llm-routing-hardcoded-openai(OpenAI 하드코딩 제거)와 같은 방향이다. 다만 보조 모델을 설정하지 않은 환경에서는 상한 초과 때마다 error 로그와 warning 로그가 1건씩 남는다. 설계 문서를 갱신한다. |
| G-8 | Minor | 90% | FR-10 참고자료 관측값 부족 | `sub_agent_context_policy.py:148-149,182-193` | 잘렸을 때 `total_chars`에 실린 글자 수만 남고 원문 글자 수는 남지 않는다. 하위 결과 쪽(`original_chars`·`result_chars`)은 충족한다. |
| G-9 | Minor | 100% | 작은 차이 | `sub_agent_answer_condenser.py:57-69,116`, `test_sub_agent_answer_condenser.py:115` | 생성자에 `budget` 주입 인자가 없다(내부에서 생성). `empty_summary` 사유가 추가됐다. 테스트 이름 `..._without_header_change`와 달리 실제로는 `[finance]` 머리말이 붙는 것을 검증한다. |

이미 알려진 차이 3건(G-5 `parts`, G-6 `request_id`, G-7 폴백 None)은 모두 의도된 변경이고 해가 없다. 코드는 그대로 두고 Design v0.2에 반영한다.

---

## 5. Decision Record 검증

| 결정 | 이행 | 근거 / 결과 |
|---|:-:|---|
| [Plan] 참고자료는 근거 예산 12,000자 | ✅ | `idt/src/config.py:292`, `sub_agent_context_policy.py:41-55,145`, `idt/src/application/agent_builder/sub_agent_context.py:83-94`, `main.py:3607-3609`. 실측 D로 효과 확인 |
| [Plan] 하위 결과는 상한 초과 시 LLM 요약 + 수치 대조 + 결정적 대체 | ⚠️ | 구조는 설계대로 구현됐다. 그러나 대조 오판정(G-1) 때문에 실제로는 거의 늘 대체로 간다. |
| [Plan] 요약 모델은 UtilityLLMResolver | ✅ (폴백만 다름) | G-7 참고 |
| [Plan] 담당 불일치는 생성 입력으로 해결, 후처리 없음 | ✅ | `use_case.py:407-416`, `idt/src/infrastructure/prompt_composer/adapter.py:209,216`. 실측 B·C에서 지시를 따랐으므로 후처리는 필요 없다. |
| [Plan] Fix 탭 풀스택 | ✅ | 백엔드 스키마, composer·planner(`idt/src/application/agent_composer/planner.py:183`), 프론트 타입·패널·테스트 |
| [Design] Option C (새 파일 2개 + 도메인 규칙 분리) | ✅ | 수치 대조는 순수 도메인 모듈, 요약기는 application 1개 |
| [Design] INTERNAL_LLM_TAG 필수 | ✅ | `sub_agent_answer_condenser.py:105-108`, 테스트 D-2 `:48` |
| [Design] 로그에 본문 제외 | ✅ | `sub_agent_answer_condenser.py:142-163`, 테스트 `:124` |

---

## 6. 권장 수정 (Act-1)

1. **G-1 수치 대조 정규화** (`numeric_fidelity.py`)
   - 날짜 토큰은 `-` `.` `/` 구분자와 8자리 `YYYYMMDD`를 모두 `YYYY-MM-DD`로 통일한다.
   - 원문 날짜의 구성요소를 아는 수치로 인정한다. 연도(`2026`), 월·일(0을 채운 형태와 안 채운 형태 모두), `MM-DD`.
   - `%` 동치를 인정한다. 원문에 `X%`가 있으면 `X`도, 원문에 `X`가 있으면 요약의 `X%`도 통과시킨다.
   - 테스트 N-6(날짜 구성요소), N-7(구분자·8자리), N-8(% 동치)을 추가하고 `test_numeric_fidelity.py:13`의 기대값을 바꾼다.
   - 실측 DART 출력(공시 23k + 재무 7k)으로 재현 픽스처를 만들고, 남는 위반이 요약기가 센 4건뿐인지 확인한다.
2. **G-2 요약 지침** (`sub_agent_answer_condenser.py:31-38`): "개수·합계·비율 등 원문에 없는 값을 새로 계산해 쓰지 않는다"를 추가한다.
3. **G-3**: `_summarize`의 ainvoke를 `purpose_scope(RunPurpose.SUMMARIZER)`로 감싸고, 기록 테스트 1건을 추가한다.
4. **G-4 (선택)**: 생성기 `roles`와 composer `sub_agents`를 모름(None) / 없음(빈 값) / 있음의 세 상태로 나눈다. 단독 prompt-composer 경로는 None으로 두어 "없음" 규칙을 붙이지 않는다.
5. **문서**: Design v0.2에 G-5·G-6·G-7·G-9를 반영하고, G-9의 테스트 이름을 정정한다.
6. **확인 필요**: 변경 파일 lint 신규 경고 0, 프론트 tsc 통과(Plan §4.2)

---

## 7. Act-1 이후 실측 계획

| # | 확인 | 기대 |
|---|---|---|
| R-1 | 실측 D의 DART 출력을 condenser에 직접 넣기 | 위반 0건과 4건, 첫 케이스는 mode=summary |
| R-2 | E2E ③ 1회 재실행 | 요약 채택 로그 1건 이상, 당기순이익 포함, 비용 $0.493 이하 또는 비슷 |
| R-3 | `ai_llm_call` 조회 | 요약 호출의 purpose가 `summarizer` |

---

## 8. Act-1 결과 (2026-12-11)

사용자 결정: G-1~G-3 + 문서. G-4 는 이월.

| Gap | 조치 | 근거 |
|---|---|---|
| G-1 | 날짜를 `YYYY-MM-DD` 로 통일(구분자 `-./`, 8자리 `YYYYMMDD`), 원문 날짜의 연·월·일 조각 인정, `%` 동치 | `idt/src/domain/agent_builder/numeric_fidelity.py`, 테스트 N-3(기대값 변경)·N-6~N-9 |
| G-2 | 요약 지침에 "개수·합계·비율·기간처럼 원문에 적히지 않은 값을 새로 계산해 쓰지 않는다" 추가 | `sub_agent_answer_condenser.py` `_SYSTEM_PROMPT`, 테스트 D-8 |
| G-3 | `_summarize` 를 `purpose_scope(RunPurpose.SUMMARIZER)` 로 감쌈 | 테스트 D-7(호출 중 summarizer, 끝나면 supervisor 복원) |
| G-5~G-7·G-9 | Design v0.2 반영, 테스트 이름 정정(`test_single_part_cut_keeps_head_tail_under_worker_header`) | Design Version History 0.2 |

**재실측**

| # | 결과 |
|---|---|
| R-1 (오프라인, 지난 실런 캡처 텍스트에 새 규칙) | 위반 17→4, 28→0. 남은 4는 요약기가 센 건수(`100`·`21`·`79`)와 추정 날짜 — 올바른 거부 |
| R-1 (실 LLM, 새 지침으로 같은 하위 답변 2건 재요약, claude-sonnet-5-5) | **2/2 요약 채택**, 위반 0. 19,817→3,479자, 12,191→4,209자. 종가 182400·등락률 2.52·최저 169000·거래량 35516270 원문 표기 유지 |
| R-2 (E2E 실런) | **미실행** — 측정 에이전트(gpt-5.1)가 OpenAI 크레딧 소진(429 `insufficient_quota`)으로 21초 만에 실패(run 73a86cac). 코드와 무관. 크레딧 충전 후 1회 재실측 이월 |
| R-3 (purpose 기록) | 단위 테스트 D-7 로 확인. 실 DB 확인은 R-2 와 함께 이월 |

회귀: 관련 묶음(domain·application agent_builder, agent_run, hallucination, pii_masking) 2,565 passed·0 failed, ruff 통과.

**갱신 점수**: Functional 88→96(G-1·G-3 해소, FR-10 참고자료 원문 글자 수 −2 잔존), Runtime 90→95(요약 채택 확인, E2E 재실측 이월로 −5), Structural 97, Contract 97.
**Overall = 97×0.15 + 96×0.25 + 97×0.25 + 95×0.35 = 14.6 + 24.0 + 24.3 + 33.3 = 96.1%**. SC-3 ✅(실데이터 요약 채택 2/2, 위반 시 대체 유지) → SC 7/7.

이월: R-2·R-3 실런(OpenAI 크레딧 충전 후), G-4 단독 prompt-composer 의 '하위 없음' 규칙, G-8 참고자료 원문 글자 수 로그.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-10 | Check 초안: 92.3%, SC 충족 6·부분 충족 1, G-1 수치 대조 오판정(Important) | 배상규 |
| 0.2 | 2026-12-11 | Act-1: G-1~G-3 수정·Design v0.2, 실데이터 요약 채택 2/2, 96.1%·SC 7/7, E2E 재실측은 OpenAI 크레딧 소진으로 이월 | 배상규 |
