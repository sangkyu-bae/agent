# ma-shadow-review Analysis Report

> **Feature**: ma-shadow-review (shadow 판단 장치 전환 판단표)
> **Date**: 2026-12-04
> **Code**: worktree `wt/ma-shadow-review` (feat/ma-shadow-review, 미커밋, base bd57218)
> **Docs**: Plan v0.1, Design v0.4
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 기록 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 장치가 늘었는데 전환 근거를 보려면 gate JSON 을 장치마다 직접 세야 한다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 장치마다 기록 모양이 달라 "막힘 대상" 정의가 다름(F2·브리프·과거 거래), 이전 기록에는 키가 없음, 표본이 적어 숫자를 과신, 미진입 사유 카드가 길어짐 |
| **SUCCESS** | 장치별 집계 순수 함수 표 테스트, 추가 차단 정의 일치, 표본 부족 표시, 기존 집계 응답 불변 + 키 추가, 매도 포함, 로컬 기록 재현 |
| **SCOPE** | 집계·표시만. 전환 권장 문구·자동 전환·새 게이트·마이그레이션·장치별 상세 목록 화면은 범위 밖 |

---

## Strategic Alignment

- shadow 장치 9개(매수 7·매도 2)의 기록을 같은 기간·필터로 세어 미진입 사유 카드에 보인다. 새 규칙·권장 문구 없음.
- 종류별 정의(GATE·F2·MACRO·RECALL·DISCLOSURE)가 Design §3.1 과 모두 일치. 매도 기록에도 regime 이 있어(`positions.py` `_base`) 체제 필터가 실제로 걸린다.

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 집계 표 테스트 | ✅ | V1·V5 (키 없음·None·깨진 값·passed 없음·오류·19/20 경계) |
| SC-2 종류별 정의 | ✅ | V2·V3·V4 |
| SC-3 응답 계약·매도 필터 | ✅ | Q2(매도 체제·미확정 필터·기존 키), A2(API 가 devices 를 그대로) — Act-1 |
| SC-4 화면 | ✅ | T1~T3 + 빈 응답 |
| SC-5 로컬 재현 | ✅ | 30일 매수 74·매도 3, 장치별 기록 수 = DB 직접 집계 |
| SC-6 회귀 | ✅ | Act-1 후 백엔드 1263·프론트 560 passed |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 97% | 96% | 99% | **97.4%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

## Gap List (Critical 0 · Important 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 85% | `DeviceTable.tsx` | Design §5 표 제목 '판단 장치 (기록으로 본 전환 영향)' 이 화면에 없음(aria-label 만) | 표 위 제목 한 줄 |
| G-2 | Minor | 90% | `DeviceTable.tsx` | '해당' 셀이 `n (r%)` 가 아니라 `{뜻} n (r%)` — 의도한 선택이나 Design 미기록 | Design 기록 |
| G-3 | Minor | 75% | `DeviceTable.tsx` | `detail`(F2 서버 fail 수)이 화면에 없음 — Plan FR-02 "서버 fail 수" | F2 행 보조 표시 |
| G-4 | Minor | 80% | `test_queries.py` Q2 | 매도 행 미확정 제외가 테스트로 묶이지 않음 | provisional 매도 행 추가 |
| G-5 | Minor | 70% | `test_market_analysis_api.py` | API 응답에 `devices` 가 그대로 나오는지 테스트 없음 | 목 반환에 devices 넣고 단언 |
| G-6 | Minor | 55% | `queries.entry_gate_stats` | def~끝 42줄(본문 31) — 40줄 규칙 경계 | 매도 조회·필터를 작은 메서드로 |
| G-7 | Minor | 60% | `DeviceTable.tsx` 안내 문장 | 추가 차단 설명이 게이트 정의만 — F2(새로 fail)·브리프(새로 막힘) 뜻 없음 | 안내 문장 보강 |

참고: Plan §5 "표 접기 여부는 Design" 이 미정 — 펼침 고정으로 기록 필요. 체제 선택지는 매수 행 기준(영향 미미).

## Act-1 (2026-12-04)

| # | 처리 | 확인 |
|---|---|---|
| G-1 | 표 제목 한 줄 | 프론트 테스트 (Red → Green) |
| G-2 | Design v0.4 에 셀 형식 기록 | — |
| G-3 | F2 해당 셀에 '· 서버 fail n' | 프론트 테스트 (Red → Green) |
| G-4 | Q2 에 미확정 매도 행 | 통과(기존 동작 정상, 테스트 공백) |
| G-5 | A2 — API 가 devices 를 그대로 | 통과(기존 동작 정상, 테스트 공백) |
| G-6 | `_sell_rows` 분리 | 회귀 통과 |
| G-7 | 안내 문장에 F2·브리프 추가 차단 뜻 | 프론트 테스트 |

## Quality

- 커버리지: `shadow_review.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음, 프론트 상수는 `src/types` 에만.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-04 | 초안 — 정적 97.4%, Critical·Important 0, Minor 7 |
| 0.2 | 2026-12-04 | Act-1 — G-1~G-7 처리, 100% |
