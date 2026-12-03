# ma-distribution-days Analysis Report

> **Feature**: ma-distribution-days (prism 비교 §1 매수 게이트 — 분산일 kill switch)
> **Date**: 2026-12-03
> **Code**: worktree `wt/ma-distribution-days` (feat/ma-distribution-days, 미커밋, base 0b8b5a2)
> **Docs**: Plan v0.2, Design v0.3
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V115·SC-6 과거 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 체제가 종가 이평선으로만 정해져 거래량 동반 하락(분산)이 쌓이는 고점 국면을 놓친다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 거래량 미확정(장중 잠정 봉), 지수 거래량 단위·결측, 하락장에서는 체제 게이트와 겹침, 강세장 조정마다 진입이 멈출 수 있음, V115 배포 순서 |
| **SUCCESS** | 분산일 판정 표 테스트, 종목 시장별 지수 선택, shadow 무영향 + 기록, live 사유, 추가 KIS 호출 0, 과거 지수 재현 |
| **SCOPE** | 신규 매수 게이트만. 보유 포지션 청산·체제 강등·분산일 소멸(반등 5%) 규칙은 범위 밖 |

---

## Strategic Alignment

- 거래량 동반 하락을 세어 신규 매수를 멈추는 게이트를 shadow 로 만들었다. 추가 KIS 호출 0(체제 단계 지수 봉 재사용).
- **SC-6 재현이 기본값의 문제를 드러냄**: 0.2%·25일·5일이면 판정 가능 124일 중 KOSPI 90%·KOSDAQ 84% 가 막힘 대상. 기본 shadow 라 진입에는 영향 없으나, live 전 기준 재조정이 필수(민감도: KOSPI 0.2%·기준 9 → 21%).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판정 표 | ✅ | `test_distribution.py` D1·D2 |
| SC-2 지수 선택 | ✅ | `test_index_for_board`, K2, dd_j6 |
| SC-3 shadow 무영향 | ✅ | dd_j2 (판정·사유·포지션 수·LLM 입력 동일) |
| SC-4 live 사유·would | ✅ | dd_j3·dd_j4 |
| SC-5 추가 호출 0 | ✅ | R1 `len(tools.calls) == 2` |
| SC-6 과거 재현 | ✅ | Design v0.2 — KOSPI 90%·KOSDAQ 84%, 민감도 표 |
| SC-7 회귀·계약 | ✅ | Act-1 후 백엔드 1249·프론트 555 passed |
| SC-8 장중 shadow 실측 | ⏸ | 이월 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 95% | 98% | **97.2%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

정합 확인: 도메인은 표준 라이브러리만, 새 함수 40줄·if 1단계, KOSDAQ limit 변경 부작용 없음(체제 문단·`kosdaq_close`·성과 기록 모두 마지막 봉만 씀), 잠정 봉은 도메인에서 제외, `criteria_block` 이 새 키를 LLM 입력에 넣지 않음.

## Gap List (Critical 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Important | 85% | `regime.py` `KOSDAQ_BARS=61`, `judgement_facts` 기간 상한 60 | 장중엔 마지막 봉이 잠정이라 확정 봉 60개 — 기간 60이면 61개가 필요해 코스닥 종목은 늘 '지수 봉 부족'. Design §3.2 주석도 잠정 봉을 빠뜨림 | `KOSDAQ_BARS=62` + 경계 테스트(기간 60·마지막 잠정) |
| G-2 | Minor | 90% | `judgement._distribution` | 예외 로그에 request_id·symbol 없음 | 인자 추가 |
| G-3 | Minor | 60% | `distribution_check._bar` | 거래량이 문자열("470,174")이면 전부 None → 오류 없이 0/25 | 정수 문자열도 받기 |
| G-4 | Minor | 95% | Design §8 | dd_j7(예외 기록) 미기재 | Design 정정 |
| G-5 | Minor | 90% | Plan FR-07·§6.1 | Plan 은 "회차당 계산 결과 전달", 구현은 봉 전달·판단 시점 계산(Design §1.1 결정) | Plan 정정 |
| G-6 | Minor | 95% | `SettingsTab.tsx` | 설명 끝 임계값 키 안내 문장이 Design §5 에 없음 | Design 정정 |
| G-7 | Minor | 80% | `utils.decisionDistributionNote` | 판정 예외면 "분산일 — KOSPI 분산일 판정 실패"로 '분산일' 중복 | 오류 문자열 '판정 실패'로 |

## Act-1 (2026-12-03)

| # | 처리 | 확인 |
|---|---|---|
| G-1 | `KOSDAQ_BARS` 61 → 62, Design §3.2·§3.6 주석 정정 | 상한 계약 테스트·기간 60 + 잠정 봉 판정 테스트 (Red → Green) |
| G-2 | `_distribution` 에 request_id, 로그에 request_id·symbol | dd_j7 (Red → Green) |
| G-3 | 거래량 정수 문자열 읽기(`_volume`) | `test_string_volume_with_commas_is_read` (Red → Green) |
| G-4 | Design §8 dd_j7 | — |
| G-5 | Plan FR-07·§6.1 정정 | — |
| G-6 | Design §5 설명 문장 | — |
| G-7 | 오류 문구 '판정 실패' | dd_j7·프론트 E2 |

기본 기준 5 는 유지(사용자 결정). SC-6 재현대로 live 전에는 shadow 표본으로 기준을 다시 정한다.

## Quality

- 커버리지: `distribution.py` 100%, `distribution_check.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음.
- 로컬 V115 적용(ma_setting.distribution_mode=shadow).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-03 | 초안 — 정적 97.2%, Important 1·Minor 6, SC-6 기본값 과민 기록 |
| 0.2 | 2026-12-03 | Act-1 — G-1~G-7 처리, 100% |
