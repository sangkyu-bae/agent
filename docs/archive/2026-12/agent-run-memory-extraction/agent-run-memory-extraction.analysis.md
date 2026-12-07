# agent-run-memory-extraction Analysis (Check)

> **Feature**: agent-run-memory-extraction
> **Date**: 2026-12-07
> **Plan**: [agent-run-memory-extraction.plan.md](../01-plan/features/agent-run-memory-extraction.plan.md) (v0.1)
> **Design**: [agent-run-memory-extraction.design.md](../02-design/features/agent-run-memory-extraction.design.md) (v0.2, C안)
> **방식**: 정적 분석(gap-detector) + 실행한 테스트. 플래그 on 실대화(SC-4) 미실행

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 에이전트 경로에 추출 호출이 0건이라 Phase 3 "자동 축적 메모리 정밀도"를 주 경로에서 측정할 수 없다 |
| **WHO** | P1 에이전트 사용자(대화로 메모리가 쌓임), 운영자(켤지 판단) |
| **RISK** | 웹훅·스케줄 결과가 소유자 메모리 후보로 새어 들어감 / 데이터 위주 답변에서 엉뚱한 후보 / 답변 지연 |
| **SUCCESS** | 대화 라우트 정상 턴만 kickoff 1회, 백그라운드·비정상 턴 0회, 플래그 off 면 no-op, 답변 이벤트 지연 0, 경로별 집계 출력 |
| **SCOPE** | 백엔드만: RunAgentUseCase 호출 1곳 + DI + 계약 테스트 + 조회 스크립트. 마이그레이션·화면 0 |

## 실행 검증 요약

- 관련 테스트 1,918 passed · 실패 0 (agent_builder·memory·general_chat·contracts·scripts·DI)
- 앱 import 정상(라우트 85)
- 집계 스크립트 로컬 DB 실행 — Do 중 결함 2건(조인 정렬 규칙 1267, cp949 출력) 발견·수정·테스트 고정

## 1. 일치율

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 100% | Design §11.1 파일 7개(신규 4·수정 3) 모두 있음 |
| Functional | 92% | 판정·호출·DI·스크립트 구현 완료. 단 스크립트가 일반 채팅 경로를 집계하지 못함(G-1) |
| Contract | 97% | §4.1 시그니처·§4.2 판정 입력·kickoff 인자·§4.4 DI·§4.5 SELECT 전용 일치. Plan FR-07 상태 이름(`deleted`)이 Design·코드(`expired`)와 다름 |
| **정적 종합** | **95.6%** | 0.2×100 + 0.4×92 + 0.4×97 |

## 2. 확인 항목

- **FR-01~06**: 호출 `run_agent_use_case.py` stream(저장·승인 영속 뒤, ANSWER_COMPLETED 앞), 헬퍼 getattr+try/except, DI `main.py` W4 계약 — T-1~14 테스트로 확인
- **저장 경로 4곳 중 호출은 정상 분기 1곳뿐**: 가드 차단 안내문(`_guard_blocked_events`), 반복 한도 강등(`_degraded_completion_events`, GraphRecursionError), 승인 후 재개(`resume_from_snapshot`)는 추출하지 않음 — FR-03 과 일치. 재개는 실행 원래의 `inject_memory` 를 알 수 없어 fail-closed
- **비동기 안전성**: kickoff 는 소비자 태스크 안에서 `create_task` — 부모 취소와 분리, `_tasks` 에 보관돼 GC 되지 않음. 일반 채팅과 같은 방식
- **`request.query`**: 사용자 원문만(이미지 마커는 DB 저장용 `_persisted_query` 에만)
- **inject_memory=True 호출자**: src 전체에서 `ws_router.py:298`, `agent_builder_router.py:322·384` 세 곳뿐, 모두 토큰 사용자 기준
- **PII**: 추출 LLM 은 보조 LLM 공급자 경유(마스킹 적용)

## 3. 결함 목록

| # | 심각도 | 내용 | 위치 | 확신 |
|---|---|---|---|:-:|
| G-1 | Important | 일반 채팅이 `str(run_id)` 로 넘겨 `source_run_id` 에 `RunId(value='…')`(51자)가 저장된다(직접 재현). 집계 조인이 맞지 않아 **일반 채팅 후보가 전부 `unknown`** 으로 분류 → 두 경로 비교(FR-07) 불가. 이번 변경 전부터 있던 일반 채팅 쪽 결함, 에이전트 경로는 `run_id.value` 라 정상 | `general_chat/use_case.py:595`, `scripts/memory_extraction_precision.py` 조인 | 확정 |
| G-2 | Important | SC-4 실측(플래그 on 실대화) 미실행 | — | 100% |
| G-3 | Minor | supervisor 가드가 정상 종료 경로에서 `limit_reached=True` 를 세우는 경우를 stream 단위로 검증하는 테스트 없음(판정 표 T-6 과 강등 경로로만 보장) | 테스트 | 90% |
| G-4 | Minor | 계약 W3 은 웹훅·잡·스케줄 3파일만 검사 — 시장 분석·RAGAS 는 목록에 없음(현재 코드는 안전) | `tests/api/test_memory_injection_di.py` | 85% |
| G-5 | Minor | Plan FR-07 의 상태 `deleted` → 실제는 `expired`(삭제는 행 삭제) | Plan | 95% |
| G-6 | Minor | 승인 후 재개 답변을 추출하지 않는 결정이 문서에 없음 | Design §4.1 | 80% |
| G-7 | Minor | 추출 입력 답변에 다운로드·이미지 링크가 붙어 있음 — 실측에서 링크 섞인 후보가 보이면 처리 | — | 60% |

## 4. Plan Success Criteria

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 | ✅ Met | T-11·T-14, 대화 라우트 opt-in W2 |
| SC-2 | ✅ Met | inject_memory=False(T-12, W3) + 비정상 턴 6종 테스트 |
| SC-3 | ✅ Met | 관련 1,918 passed, 앱 import 정상 |
| SC-4 | ❌ Not Met | 플래그 on 실대화 미실행 |
| SC-5 | ⚠️ Partial | 로컬 DB 실행·SELECT 전용 확인. 일반 채팅 경로 집계가 틀림(G-1) |

## 5. 남은 실측

- L1: `MEMORY_EXTRACTION_ENABLED=true` 재기동 → 에이전트 WS 대화 1회(선호가 드러나는 문장) → 로그 "memory candidates extracted" 또는 빈 후보, `agent_memory.source_run_id = <ai_run.id>` pending 행 → 스크립트 agent 행 1 이상
- 웹훅·스케줄 실행 1회 → 후보 0건

---

## 6. Act-1 (2026-12-07)

사용자 결정: 원인·집계 둘 다 + Minor 수정.

| # | 결과 | 내용 | 근거 |
|---|---|---|---|
| G-1 | 수정 | 일반 채팅 kickoff 를 `run_id.value` 로(원인). 집계 조인은 옛 형식 `RunId(value='<uuid>')` 에서 UUID 를 꺼내 함께 집계(이미 저장된 행) | `general_chat/use_case.py` kickoff, `scripts/memory_extraction_precision.py` 조인 CASE·SUBSTRING. 테스트: `test_kickoff_run_id_is_plain_uuid`(수정 전 실패 재현), `test_join_accepts_legacy_runid_repr`. 로컬 DB 에서 두 형식 모두 같은 UUID 로 풀리는 것 확인 |
| G-2 | 이월 | SC-4 실측 — 서버 기동 필요 | §5 |
| G-3 | 수정 | 정상 종료 경로에서 supervisor 가드가 `limit_reached` 를 세운 턴 → kickoff 0 테스트. 판정을 무력화하면 실패하는 것 확인 | `test_guard_limit_reached_on_normal_path_no_kickoff` |
| G-4 | 수정 | 계약 W5: src 전체에서 `inject_memory=True` 는 대화 라우트 2파일(호출 3곳)만 | `tests/api/test_memory_injection_di.py` |
| G-5 | 수정 | Plan v0.2 FR-07 상태 `deleted` → `expired`(삭제는 행 삭제) | Plan |
| G-6 | 수정 | Design v0.3 §4.1 에 재개·강등 답변 제외(fail-closed) 명시 | Design |
| G-7 | 이월 | 답변 속 링크가 후보에 섞이는지 실측 후 판단 | — |

참고(범위 밖): `workflow_compiler.py:816` 로그 필드도 `str(run_id)` 를 쓴다 — 로그 표시만 `RunId(value=…)` 로 나오고 조인·저장에는 영향 없음.

검증: 관련 테스트 1,924 passed · 실패 0, 변경한 기존 파일 린트 오류 수 master 와 같음, 신규 파일 린트 0.

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 100% | 100% |
| Functional | 92% | 99% |
| Contract | 97% | 99% |
| **정적 종합** | **95.6%** | **99.2%** |

SC: SC-1·2·3 ✅, SC-5 ✅(일반 채팅 경로 집계 정상화), SC-4 ❌(실측 남음) → 4/5.
