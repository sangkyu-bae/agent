# ma-outcome-tracking Analysis Report

> **Analysis Type**: Gap Analysis (설계 ↔ 구현) + 로컬 실측
>
> **Project**: sangplusbot (idt·idt_front — 시장 분석)
> **Analyst**: 배상규
> **Date**: 2026-12-22
> **Design Doc**: [ma-outcome-tracking.design.md](../02-design/features/ma-outcome-tracking.design.md) (v0.4)
> **Plan Doc**: [ma-outcome-tracking.plan.md](../01-plan/features/ma-outcome-tracking.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 보류가 판단의 대부분인데 결과를 모르면 어떤 기준도 조정할 근거가 없다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 수정주가와 판단가의 기준 차이, 같은 종목 반복 판단으로 인한 표본 부풀림, 적은 표본의 과신, KIS 호출 한도, 평균이 소수 급등 종목에 끌려감 |
| **SUCCESS** | 거래일 계산·수익률 정의 표 테스트, 재실행해도 같은 값, 과거분 채우기, 집계 API 와 화면, 기존 판단·집계 불변 |
| **SCOPE** | 측정·집계·표시만. 새 게이트, 기준값 변경, 장치 자동 전환, 매도 판단 추적은 범위 밖 |

---

## 1. 요약

| 축 | 일치율 | 근거 |
|---|:-:|---|
| 구조 | 100% | Design §11.1 파일과 §5.3 컴포넌트 27개 모두 있음 |
| 기능 | 98.9% | 규칙 45개 중 44개 일치, 1개 부분(G-1) |
| 계약 | 97.5% | 20개 항목 중 19개 일치, 1개 부분(G-2) |
| 실행 | 75% | E1~E3 통과, E4(화면) 미실시 |

- 정적 분석만: 100×0.2 + 98.9×0.4 + 97.5×0.4 = **98.6%**
- 실행 포함: 100×0.15 + 98.9×0.25 + 97.5×0.25 + 75×0.35 = **90.4%**

Critical·Important 차이는 없다. Minor 9건이며 그중 동작에 관한 것은 G-1·G-4·G-5 세 건이다. 프로젝트 규칙(계층 import, 프론트 상수 위치) 위반은 없다.

전략 정합: 보류 판단의 사후 결과를 저장하고 사유·장치별로 볼 수 있게 한다는 Plan 의 목적과 맞는다. 화면에 기준 변경 권장 문구를 넣지 않았고, 새 게이트나 기준값 변경은 넣지 않았다.

---

## 2. Plan 성공 기준

| SC | 판정 | 근거 |
|---|:-:|---|
| SC-1 측정 정의 표 테스트 | ✅ | `tests/domain/market_analysis/test_outcome.py:76-242`, 장중 봉 제외는 `test_outcome_updater.py:224` |
| SC-2 액면분할 보정 | ✅ (테스트) | `test_outcome.py:170-186`. 로컬 실데이터에는 분할 사례가 없어 실측은 못 함 |
| SC-3 재실행 불변·부분 실패 | ✅ | `test_outcome_updater.py:165,184`, `test_outcome_repository.py:169`. 실측: 2회차 저장 0건, 값 합계 동일 |
| SC-4 자동 분석 꺼져도 실행·중복 시작 없음 | ✅ | 스케줄러가 설정을 읽지 않음(`outcome_scheduler.py:53-63`), `test_outcome_repository.py:88`. 꺼진 설정을 직접 넣은 테스트는 없음(G-8) |
| SC-5 과거분 채우기·5건 대조 | ✅ | 109건 저장·실패 0, 무작위 5건의 값 40개 일치(Design v0.4) |
| SC-6 집계 테스트 | ✅ | `test_outcome_stats.py:66-219` |
| SC-7 기존 계약·판단 불변 | ✅ | 백엔드 시장 분석 관련 1,637 passed, `test_queries.py:449` |
| SC-8 실제 화면 확인 | ❌ 미실시 | E4. 서버를 워크트리 코드로 띄워야 함 |

7/8 충족, 1건 미실시.

---

## 3. 차이 목록

| # | 심각도 | 내용 | 설계 | 코드 | 권장 조치 |
|---|---|---|---|---|---|
| G-1 | Minor | 20거래일이 확정되는 실행(또는 제외로 정해지는 실행)에서 시장 조회가 실패하면 `board` 가 비어 저장되고, 끝난 행은 다시 대상이 되지 않아 지수 대비 값이 계속 비어 있다. 설계는 "다음 실행에서 재시도"라고 적었다. 로컬 실측에서는 시장 모름 0건 | §6 | `outcome_repository.py:171`, `outcome_updater.py:380` | `board` 가 빈 끝난 행을 대상에 다시 넣거나 설계에 한계로 적는다 |
| G-2 | Minor | 백엔드는 `include_provisional` 을 받지만 프론트 타입에는 없어 늘 기본값으로 조회한다. 화면 설계에도 토글이 없다 | §4.2 | `types/marketAnalysis.ts` `OutcomeStatsParams` | 설계에 "화면은 기본값만 쓴다"고 적는다 |
| G-3 | Minor | 오류 코드 표에 없는 `UNEXPECTED`, `RAW_CLOSE_MISSING` 을 쓴다 | §6 | `outcome_updater.py:135,371,443` | 표에 두 코드 추가 |
| G-4 | Minor | 한 종목의 판단 하나가 원주가 종가를 못 구하면 같은 종목의 다른 판단도 그 실행에서 저장되지 않는다 | §3.5, §6 | `outcome_updater.py:266-271,369-371` | 해당 판단만 건너뛰거나 종목 단위 실패라고 적는다 |
| G-5 | Minor | 카드의 "YYYY-MM-DD 종가 기준"은 마지막으로 끝난 실행의 `last_day` 다. 그 실행이 지수 조회 실패 등으로 끝나면 날짜가 사라지고, 시간 초과로 일부만 갱신돼도 최신 날짜가 나온다 | §5.4 | `OutcomeCard.tsx:188-192`, `outcome_repository.py:238-252` | 결과 테이블의 가장 최근 `last_day` 를 내려준다 |
| G-6 | Minor | `OutcomeRow` 필드 목록이 설계와 다르다(잠정 판단 필터는 SQL 에서 처리) | §3.2 | `outcome_stats.py:49-68` | 문서 갱신 |
| G-7 | Minor | 의존 표에 없는 import 2건(`setting`·`KST_OFFSET`, `STALE_SLACK_S`). 계층 위반은 아님 | §2.3 | `outcome_stats.py:27-28`, `outcome_queries.py:15` | 문서 갱신 |
| G-8 | Minor | C2(자동 분석 꺼짐에서도 시작)를 직접 확인하는 테스트가 없다 | §8.2 | `test_outcome_scheduler.py:87-95` | 테스트 1건 추가 |
| G-9 | Minor | F6 테스트 위치가 설계와 다르다 | §8.1 | `outcomeCard.test.tsx:189,220` | 문서 갱신 |

G-1·G-4·G-5 는 해당 코드를 직접 읽어 확인했다. 세 건 모두 재현 실행은 하지 않았다.

---

## 4. 테스트 사례 대응 (Design §8)

47개 중 46개가 사례 ID 를 이름이나 주석에 단 테스트로 있다. C2 만 간접 확인이다(G-8).

| 계열 | 위치 |
|---|---|
| M1~M8 | `tests/domain/market_analysis/test_outcome.py` |
| S1~S7 | `tests/domain/market_analysis/test_outcome_stats.py` |
| R1~R5 | `tests/infrastructure/market_analysis/test_outcome_repository.py` |
| U1~U9 | `tests/application/market_analysis/test_outcome_updater.py` |
| C1·C3·C4·C6 / C5 | `test_outcome_scheduler.py` / `tests/infrastructure/market_analysis/test_ticker.py` |
| A1~A5 | `test_outcome_queries.py`, `tests/api/test_market_analysis_api.py`, `test_queries.py` |
| F1~F7 | `idt_front/src/pages/MarketAnalysisPage/outcomeCard.test.tsx` |

---

## 5. 실행 확인 (로컬, 2026-12-22)

워크트리 코드로 앱을 프로세스 안에서 띄우고 회차·자동 갱신 틱은 끈 채 실행했다.

| 항목 | 결과 |
|---|---|
| `POST /outcomes/run-now` | 202, 약 90초 뒤 `done`, 대상 109·저장 109·실패 0 |
| `GET /decisions/outcome-stats` (5·10·20) | 200. 5거래일 측정 91, 10거래일 73, 20거래일 0(대기 100) |
| `GET /decisions` | 200, 항목마다 `outcome` |
| 재실행 | 저장 0, 값 합계 동일 |
| KIS 대조 | 종목이 다른 5건, 5·10거래일 값 40개 일치 |
| 거래정지 봉 | 거래량 0 봉으로 옴(009410, 2024-03) |
| 화면 | 미실시 |

---

## 6. 확인하지 못한 것

- 실제 화면(E4, SC-8).
- 20거래일 값과 `done` 전환 — 2026-12-24 무렵부터 실데이터가 생긴다.
- 실데이터의 액면분할·거래정지 사례(로컬에 없음).
- 평일 19:00 자동 실행이 실서버 틱에서 한 번만 도는지(테스트로만 확인).
- 갱신이 도는 중에 회차가 시작되는 경우의 KIS 한도.
- U·R·F 테스트는 이름과 통과 여부만 봤다.
- `index_chart._load` 는 61줄로 40줄 규칙을 넘는다(기존 `_refresh` 본문을 옮긴 것).

---

## 7. 다음 단계

- 정적 일치율이 90% 를 넘어 반복 수정은 필수가 아니다.
- 고칠 만한 것: G-5(카드 날짜), G-1(시장 재조회), G-8(테스트 1건). 나머지는 설계 문서 갱신으로 끝난다.
- E4 화면 확인 뒤 보고서.

## 8. Act-1 (2026-12-22)

| # | 조치 | 확인 |
|---|---|---|
| G-5 | 집계 응답 `run.as_of`(저장된 결과의 가장 최근 반영 거래일) 추가, 카드 날짜가 이 값을 쓴다 | `test_outcome_repository.py` `test_run_state_as_of_…`, `outcomeCard.test.tsx` F1 추가분 |
| G-1 | 시장을 모르는 판단은 20거래일이 확정돼도 끝내지 않고 5거래일 더 찾는다. 그 뒤에는 지수 대비 값 없이 끝낸다 | `test_outcome_updater.py` `test_unknown_board_…` 2건 |
| G-8 | 자동 분석이 꺼진 설정과 켜진 설정에서 갱신이 똑같이 도는 테스트 | `test_runs_while_auto_analysis_is_off_c2` |
| G-2·3·4·6·7·9 | 설계 문서 v0.5 에 반영(코드 변경 없음). G-4 는 종목 단위 실패로 명시 | — |

백엔드 시장 분석 관련 1,641 passed, 카드 테스트 13 passed, ruff·eslint 통과.

수정 뒤: 기능 45/45, 계약 20/20 → 정적 **100%**, 실행 포함 **91.3%**(실행 75% 그대로). 남은 것은 SC-8 화면 확인이다.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-22 | 초안 — 정적 98.6% · 실행 포함 90.4%, Minor 9건, SC 7/8 | 배상규 |
| 0.2 | 2026-12-22 | Act-1 — G-1·G-5·G-8 수정, 나머지 문서 반영. 정적 100% · 실행 포함 91.3% | 배상규 |
