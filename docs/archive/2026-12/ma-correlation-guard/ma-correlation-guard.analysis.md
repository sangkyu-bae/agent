# ma-correlation-guard Analysis Report

> **Feature**: ma-correlation-guard (prism 비교 §4 후보 9 — 테마 맵을 가격 동반 등락으로 대체)
> **Date**: 2026-12-03
> **Code**: worktree `wt/ma-correlation-guard` (feat/ma-correlation-guard, 미커밋, base 8988b0d)
> **Docs**: Plan v0.2, Design v0.3
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V114·SC-5 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터 한도는 이름으로만 센다 — 섹터 없음·업종명 차이로 같은 테마 동시 보유를 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 로컬 보유 0건(실표본 없음), 우연 상관(시장 전체 동조 국면에 다수 종목 상관 상승), 일봉 조회 비용·실패, 상장 기간 짧은 종목, V114 배포 순서 |
| **SUCCESS** | 상관 계산·판정 표 테스트, shadow 무영향 + 기록, live 사유, 회차당 보유 일봉 1회 조회, 가상 보유 재현 |
| **SCOPE** | 보유 종목 대상 상관 게이트(매수). 회차 후보 묶음 화면(테마 맵 시각화)·매도 판단·뉴스 테마는 범위 밖 |

---

## Strategic Alignment

- 섹터 이름이 아니라 가격 움직임으로 보유 집중을 잰다. SC-5 재현에서 상관 0.7 이상 28쌍 중 22쌍이 다른 섹터 — 섹터 한도가 못 잡는 집중을 잡는다.
- off·shadow 에서 진입 판정·LLM 입력 불변(cg_j2 가 reference_context 까지 비교). 매수 대상 일봉 추가 호출 0, 보유 일봉은 회차당 종목별 1회.

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 계산·판정 표 | ✅ | `test_correlation.py` C1·C2 |
| SC-2 shadow 무영향 | ✅ | cg_j2 (판정·사유·포지션 수·LLM 입력 동일) |
| SC-3 live 사유·would | ✅ | cg_j3·cg_j4 |
| SC-4 회차당 1회·실패 처리 | ✅ | cg_j6, K1 |
| SC-5 가상 보유 재현 | ✅ | 리포트 근거 일봉(250봉) 31종목 465쌍: 평균 상관 같은 섹터 0.54·다른 섹터 0.43, ≥0.7 28쌍(같은 섹터 6), 대원전선 보유 → 삼성전자 매수 `CORRELATION_LIMIT(006340 0.83)` |
| SC-6 회귀·계약 | ✅ | Act-1 후 백엔드 1201 passed, 프론트 MarketAnalysis·utils·types 549 passed (Check 때 부하 시간 초과 1건은 재실행에서 없음) |
| SC-7 장중 shadow 실측 | ⏸ | 이월 — 보유가 있는 회차 필요 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 96% | 98% | **97.6%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

정합 확인: 도메인은 표준 라이브러리만, 새 함수 40줄·if 2단계, `HeldBarsCache` 잠금 안에서 회차 전환·조회·읽기(중복 조회 없음, entry_lock 과 교착 없음), 같은 회차에 먼저 진입한 종목은 entry_lock 안 재조회로 포함, `gate.correlation` 키·사유 형식·오류 기록·보유 0건 기록이 Design §3.4 와 일치.

## Gap List (Critical 0 · Important 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 60% | `judgement.py` entry_lock 안 `check_correlation` | 예상 밖 예외면 shadow 에서도 판단 기록이 사라짐(`_levels` 는 try 로 감쌈). 현재 어댑터는 오류를 값으로 돌려줘 위험 낮음 | try → `{mode, error}` + 경고 로그 |
| G-2 | Minor | 85% | `correlation_check.HeldBarsCache` | 조회 실패(None)도 회차 캐시에 남아 그 회차 동안 재시도 없음(막지 않는 방향) | None 은 캐시하지 않기 |
| G-3 | Minor | 85% | `correlation_check._fetch` | 오류 없이 봉이 빈 응답은 `()` → 사유가 `bars_unavailable` 이 아니라 `insufficient` | 빈 결과는 None |
| G-4 | Minor | 70% | `HeldBarsCache` | 회차 도중 `correlation_window` 를 키우면 캐시 일봉이 짧아 그 회차 `insufficient` | Design 에 한계 기록 |
| G-5 | Minor | 90% | `SettingsTab.tsx` 설명 | Design §5 문구와 다르고 60·0.7·1 고정 숫자(임계값 바꾸면 틀림) | '기본' 표기 + Design 정정 |
| G-6 | Minor | 95% | `utils.decisionCorrelationNote` | '판정 불가 N종목' 갈래가 Design §5 에 없음 | Design 기록 |
| G-7 | Minor | 95% | Plan FR-04·FR-09 | Plan 은 `max_correlated`·20~250, 코드·Design 은 `max_held`·20~249 | Plan 정정 |
| G-8 | Minor | 95% | `judgement._gate_and_enter`·`__call__` | 기존 40줄 초과 함수가 더 길어짐(새 함수는 규칙 준수) | 범위 밖 리팩터 후보 |
| G-9 | Minor | 90% | 테스트 | ① 같은 회차 먼저 진입한 종목 조회 확인 없음 ② 동시 `get` 중복 조회 방지 테스트 없음 ③ 여러 종목 사유 프론트 번역 테스트 없음 | 테스트 3건 |
| G-10 | Minor | 90% | `correlation.py` `_EPS` | 문턱 비교 부동소수 여유가 Design §3.1 에 없음 | Design 기록 |
| G-11 | Minor | 50% | `HeldBarsCache` | 회차가 겹쳐 돌면(수동 run-now + 예약) 전환마다 캐시를 비워 조회 증가(결과는 일관) | Design 에 한계 기록 |

## Act-1 (2026-12-03)

| # | 처리 | 확인 |
|---|---|---|
| G-1 | `_fetch` 가 예외를 실패로, `judgement._correlation` 이 판정 예외를 `failed_check` 로 | cg_j8·cg_j9 (Red → Green) |
| G-2 | 실패(None)는 캐시에 남기지 않음 | `test_failure_is_not_cached_and_retried_in_the_same_round` (Red → Green) |
| G-3 | 빈 봉 응답은 None(`bars_unavailable`) | `test_empty_bars_are_unavailable` (Red → Green) |
| G-4·G-11 | 한계를 Design §3.5 에 기록 | — |
| G-5 | 설정 카드 설명 숫자를 '기본'으로 | eslint 0, 프론트 재실행 |
| G-6·G-10 | Design §5·§3.1 기록 | — |
| G-7 | Plan v0.2 정정 | — |
| G-8 | 범위 밖(기존 긴 함수 리팩터 후보) | — |
| G-9 | 같은 회차 먼저 진입한 종목 조회·동시 get·여러 종목 사유 번역 테스트 | 통과 |

## Quality

- 커버리지: `correlation.py` 100%, `correlation_check.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음.
- 로컬 V114 적용(ma_setting.correlation_mode=shadow).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-03 | 초안 — 정적 97.6%, Critical·Important 0, Minor 11 |
| 0.2 | 2026-12-03 | Act-1 — G-1~G-7·G-9~G-11 처리(G-8 범위 밖), 100% |
