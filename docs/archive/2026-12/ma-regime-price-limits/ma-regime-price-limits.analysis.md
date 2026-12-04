# ma-regime-price-limits Analysis Report

> **Feature**: ma-regime-price-limits (체제별 최소 손익비·최대 손절폭)
> **Date**: 2026-12-04
> **Code**: worktree `wt/ma-regime-price-limits` (feat/ma-regime-price-limits, 미커밋, base b21b6fa)
> **Docs**: Plan v0.1, Design v0.3
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·로컬 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손익비·최대 손절폭만 체제와 무관 — 국면별로 다르게 둘 수 없다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 한 값을 여러 곳(게이트·판단 기준·진단·카드)이 따로 읽어 체제 값과 어긋남, 최소 손절폭 > 체제별 최대 손절폭 설정, 이전 기록·카드 숫자 해석 변화 |
| **SUCCESS** | 빈 덮어쓰기 = 기존 판정과 동일, 체제 값이 게이트·판단 기준·진단·카드에 같은 값으로 쓰임, 검증 규칙, 설정 왕복, 화면 |
| **SCOPE** | 손익비·최대 손절폭 체제별 덮어쓰기. 최소 손절폭·섹터 한도·청산 규칙·기본값 변경·shadow 모드·추가 확인 규칙은 범위 밖 |

---

## Strategic Alignment

- 판정 경로에서 `setting.min_rr`·`max_stop_pct` 를 직접 읽는 곳이 남지 않았다(grep — 예외는 설정 검증·API 매핑·저장소·결정 지점). 네 소비처가 모두 `price_limits` 를 거친다.
- 덮어쓰기가 비면 사유 문자열·판단 기준 줄·카드 숫자가 기존과 같다(기존 테스트 그대로 통과).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 조회 함수·소비처 | ✅ | L1, 정적 grep (자동 고정 장치는 G-1) |
| SC-2 무영향 | ✅ | L2 문자열 불변 + 기존 게이트·카드·판단 기준 테스트 |
| SC-3 체제 값 적용 | ✅ | L2·L4·L5·L6 |
| SC-4 검증·저장 | ✅ | 검증 6건+범위 안, V116 `_ALTERS`, 저장소 왕복·깨진 값, API 왕복 |
| SC-5 화면 | ✅ | `regimePriceLimits.test.tsx` 4건 |
| SC-6 로컬 재현 | ✅ | 강한 하락 손익비 2.5(메모리) → 기준 이상 5→4 = 직접 계산 4 |
| SC-7 회귀 | ✅ | 백엔드 1282·프론트 564 passed |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 98% | 96% | 98% | **97.2%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

## Gap List (Critical 0 · Important 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 75% | 테스트 없음 | Plan 리스크 완화 "단일 값 직접 읽기를 막는 검색 테스트"가 없음 | `src/` 에서 `.min_rr`·`.max_stop_pct` 접근을 허용 목록 밖에서 막는 계약 테스트 |
| G-2 | Minor | 60% | `repositories.py` `_decimal_map` | `"NaN"`·`"Infinity"` 가 통과 → 게이트 비교에서 예외 가능, dict 아닌 JSON 은 AttributeError (DB 직접 수정 때만) | 유한값만, dict 아니면 `{}` + 테스트 |
| G-3 | Minor | 70% | `types/marketAnalysis.ts` | Design §6 은 두 dict 필수, 구현은 선택(`?`) | Design 에 "선택(구 응답 호환)" 기록 |
| G-4 | Minor | 65% | `test_queries.py` | 덮어쓰기 있는 설정이 `entry_gate_stats` 응답까지 흐르는 테스트 없음 | Q 테스트 1건 |
| G-5 | Minor | 80% | `setting_validation.validate`·`repositories._setting_values` | 이미 40줄 초과였던 함수를 더 늘림(+1·+6줄) | `validate` 의 가격 규칙 분리 정도, 나머지 기존 부채로 기록 |
| G-6 | Minor | 60% | `test_setting.py` L1 | 같은 체제에 두 값 모두 넣은 케이스 없음 | assert 추가 |
| G-7 | Minor | 55% | `GateStatsCard.tsx` | 덮어쓰기 있으면 "기준 {기본값} 이상 N건"의 N 이 행별 기준으로 세어 표시 기준과 다름 | 덮어쓰기 있을 때 "체제별 기준 이상 N건" |
| G-8 | 정보 | 90% | Design §3.2·§5.1 | V116 ALTER 2문, `_level_reasons(regime)` 인자 — 표기만 다름 | Design v0.3 |

## Act-1 (2026-12-04)

| # | 처리 | 확인 |
|---|---|---|
| G-1 | 계약 테스트 `test_price_limits_contract.py` | 통과(현재 위반 없음 — 고정 장치) |
| G-2 | `_decimal_map` dict 아님 → {}, NaN·무한 건너뜀 | Red → Green |
| G-3 | Design v0.3 에 선택 필드(구 응답 호환) 기록 | — |
| G-4 | `test_g4_regime_overrides_flow_into_gate_stats` | 통과(기존 동작 정상, 테스트 공백) |
| G-5 | `validate` 의 가격 규칙을 `_price_errors` 로 분리 | 회귀 통과. `_setting_values` 는 dict 리터럴이라 기존 부채로 둠 |
| G-6 | L1 에 한 체제 두 값 케이스 | 통과 |
| G-7 | 덮어쓰기 있으면 '(체제별 기준 이상 N건 / n건)' | Red → Green |
| G-8 | Design v0.3 (V116 2문, `_level_reasons(regime)`) | — |

## Quality

- ruff·eslint 0(변경 파일), tsc 새 오류 없음, 도메인 → 인프라 참조 없음, DDL COMMENT 있음.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-04 | 초안 — 정적 97.2%, Critical·Important 0, Minor 7 + 정보 1 |
| 0.2 | 2026-12-04 | Act-1 — G-1~G-8 처리, 100% |
