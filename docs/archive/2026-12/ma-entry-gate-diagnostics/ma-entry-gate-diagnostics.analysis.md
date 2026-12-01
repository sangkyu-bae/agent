# ma-entry-gate-diagnostics Analysis Report

> **Feature**: ma-entry-gate-diagnostics (prism 비교 §4 후보 3 — 목표가·손익비 점검)
> **Date**: 2026-12-01
> **Code**: worktree `wt/ma-entry-gate-diagnostics` (feat/ma-entry-gate-diagnostics, 미커밋, base 01ab2dc)
> **Docs**: Plan v0.1, Design v0.2
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 DB 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·목표가 규칙이 진입을 막는지 판단할 데이터가 없다. 2026-12-01 로컬 57건에서는 점수 미달이 주 원인이고 손익비만 남은 차단은 0건, 가격 둘 다 비움이 21건 |
| **WHO** | 시장 분석 운영자(P2) — 기준값·규칙 조정을 결정하는 사람 |
| **RISK** | 진단 계산이 진입 판정을 바꾸는 것, 기존 gate 키·화면 회귀, 표본이 약세장에 치우친 상태로 결론을 내리는 것 |
| **SUCCESS** | 진입 결정 불변, 새 매수 기록에 진단 필드, 집계 API·화면이 로컬 수치 재현, what-if 계산이 저장값과 맞음 |
| **SCOPE** | 백엔드: 진단(도메인) + gate 기록 + 집계 API. 프론트: 집계 카드. 규칙·기준값·지침 변경 없음, 마이그레이션 없음 |

---

## Strategic Alignment

- 핵심 문제(무엇이 진입을 막는지 데이터가 없음)에 대해: 사유 분포·점수 통과 뒤 사유·가격 비움 원인·what-if 를 API·화면으로 제공, 새 기록부터 가격 조건 진단이 쌓인다.
- 진입 판정 불변: `EntryGatePolicy.check` 호출·인자는 master 와 같고 `levels` 는 판정 뒤 dict 에 붙기만 한다 (J1 이 진단 있음/예외 두 경우 비교).
- 첫 수확: SC-4 재현 과정에서 2026-12-01 회차에 "점수 통과 뒤 손익비 단독 차단" 첫 사례 1건 확인. what-if(1.5/10%) 가격 조건 해소 4건·진입 0건.

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판정 불변 | ✅ | `test_buy_judgement.py` J1 (진단 있음 vs 예외 → passed·reasons·price·rr·stop_pct·decision·skip_reason·포지션 동일) |
| SC-2 진단 표 | ✅ | D1~D6 |
| SC-3 새 기록 levels | ✅ | J1(정상), J2(시세 없음) |
| SC-4 로컬 재현 | ✅ | 같은 시점 62건, 원 스크립트와 전 항목 일치 |
| SC-5 what-if 단위 | ✅ | D8 |
| SC-6 화면·타입 | ✅ (I-1·I-2 결함) | `gateStats.test.tsx` F1~F4, 계약 17키·levels 10키 양방향 일치 |
| SC-7 장중 실측 | ⏸ | 합의된 이월 |

### Decision Record

| 결정 | 따랐는가 |
|---|:-:|
| shadow 진단, 규칙 변경 없음 | ✅ |
| 대안 목표가 역산만 | ✅ |
| 가격 비움 원인 포함 | ✅ |
| API + 관심종목 카드 | ✅ |
| C안 (도메인 1파일, 기존 조회·라우터 확장) | ✅ |

---

## Match Rate (정적)

| 축 | 점수 |
|---|:-:|
| Structural | 100% |
| Functional | 92% |
| Contract | 100% |
| **Overall** | **96.8%** |

## Gap List

| # | 심각도 | 확신 | 내용 | 위치 | 메인 확인 |
|---|---|:-:|---|---|---|
| I-1 | Important | 85% | what-if 값 >100 이면 422 → 카드가 에러 상태로 바뀌며 입력 폼이 사라져 되돌릴 수 없음 | `GateStatsCard.tsx` `toNumber`·렌더 분기 | 코드 확인 |
| I-2 | Important | 85% | 체제 선택 후 결과 0건이면 빈 상태가 체제 선택 줄을 숨겨 필터를 풀 수 없음 (기간 바꿀 때 발생) | `GateStatsCard.tsx`, `queries.py` | 코드 확인 |
| M-1 | Minor | 70% | `_level_input(result)`(`read_material`) 이 try 밖 — 예외 시 그 종목 판단 기록 실패 | `judgement.py` | 확인 |
| M-2 | Minor | 90% | `by_regime` 의 "unknown" 을 고르면 필터가 None 행과 안 맞아 항상 0건 | `queries.py` | 확인 |
| M-3 | Minor | 80% | 점수 통과 뒤 남은 사유 `[]` 에 "에이전트 보류만 남은 행"도 들어가는데 화면은 "없음(진입)" | `GateStatsCard.tsx` | 확인 |
| M-4 | Minor | 95% | 진단 실패 로그에 symbol 없음 (Design §3.2) | `judgement.py` `_levels` | 확인 |
| M-5 | Minor | 90% | D7 은 57건 형태 대신 7행 합성, A1 은 응답 모양 대신 인자만 — D7·Q1·SC-4 로 보완 | 테스트 | — |
| M-6 | Minor | 85% | Plan 위험 대응 "진단 있는 행 수 표시"가 화면에 없음 (API `with_levels` 는 있음) | `GateStatsCard.tsx` | 확인 |
| M-7 | Minor | 95% | 목 파일 `marketAnalysisHandlers` 주석이 밀림, `MA_GATE_STATS.after_score` 합 4 ≠ `score_passed` 6 | mocks | 확인 |

## Quality

- 커버리지: `entry_diagnostics.py` 98%, `judgement.py` 98%, `queries.py` 91%(미커버는 기존 `decisions`·`reports` — 새 코드는 전부 커버).
- 백엔드 920 passed, 프론트 371 passed, ruff·eslint 0, 새 tsc 오류 없음.
- 레이어·40줄·if 2단계·프론트 상수 export 규칙 준수 (`_gate_and_enter` 는 원래 139줄, 이번 추가 4줄).

## Act-1 — 전부 수정 (사용자 결정)

| # | 조치 | 테스트 |
|---|---|---|
| I-1 | what-if 입력을 0 초과·100 이하로 클라이언트에서 막고 안내 문구, 체제 선택·what-if 폼을 로딩·실패·빈 상태 밖으로 빼서 항상 보이게 | `gateStats.test.tsx` I-1 두 건 |
| I-2 | 고른 체제는 결과 0건이어도 선택지에 남겨 '전체'로 되돌릴 수 있게 | I-2 |
| M-1 | `read_material` 을 `_levels` 의 try 안으로 (`_LevelInput` 은 원문 technical 을 들고 다님) | `test_m1_unreadable_material_does_not_block_the_record` |
| M-2 | 체제 필터에서 None 을 "unknown" 으로 맞춤 | `test_m2_unknown_regime_matches_rows_without_regime` |
| M-3 | 점수 통과 뒤 남은 사유: 에이전트 보류만 남으면 `["DECISION_SKIP"]` 로 따로 세고, `[]` 은 화면에서 "남은 사유 없음" | `test_m3_agent_skip_alone_is_its_own_after_score_combo`, 카드 M-3 |
| M-4 | 진단 실패 로그에 symbol | M-1 테스트에서 kwargs 확인 |
| M-5 | 그대로 — D7·Q1·SC-4 로 보완됨 | — |
| M-6 | "가격 조건 진단이 있는 기록 N / M건" 표시 | 카드 M-6 |
| M-7 | 목 주석 위치, `after_score` 합 = `score_passed` 6 | — |

재검증: 백엔드 923 passed, 프론트 375 passed, ruff·eslint 0, 새 tsc 오류 없음 → **갭 해소 (M-5 는 보완 근거로 수용)**.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 — 정적 96.8%, Important 2·Minor 7 |
| 0.2 | 2026-12-01 | Act-1 — I-1·I-2·M-1~M-4·M-6·M-7 수정, 923/375 passed |
