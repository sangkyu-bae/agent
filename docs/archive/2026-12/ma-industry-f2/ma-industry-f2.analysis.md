# ma-industry-f2 Analysis Report

> **Feature**: ma-industry-f2 (prism 비교 §4 후보 6 — 업종별 F 기준, 금융 + 서버 F2)
> **Date**: 2026-12-01
> **Code**: worktree `wt/ma-industry-f2` (feat/ma-industry-f2, 미커밋, base 6841ab4)
> **Docs**: Plan v0.1, Design v0.2
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V110·실데이터 재판정

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | F2(부채비율)를 LLM 이 KIS 업종 이름만 보고 판단해 금융업·지주사에서 오판하고, 같은 종목도 회차마다 결과가 갈린다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 금융업 오판별, DART 재무 누락 시 판정 공백, live 전환 시 점수 분포 변화, V110 배포 순서 |
| **SUCCESS** | 판별·부채비율 표 테스트, 로컬 오판 사례 재판정 일치, shadow 무영향, live 일치, 진입 게이트 불변 |
| **SCOPE** | 금융업 판별 + 전 종목 F2 서버 판정, off/shadow/live(기본 shadow) |

---

## Strategic Alignment

- 핵심 문제 해결: F2 를 코드가 판정하고 금융 판별 근거를 남긴다. SC-3 재판정에서 유비쿼스홀딩스(지주 → 8.67% pass)·삼성전자(29.94% pass)·모베이스전자(일관 fail)가 바로잡힘. 다우기술(금융 연결 지주)은 설계대로 한계.
- 진입 게이트 불변(J3), shadow 무영향(J2 — 참고 자료·재무 확인·점수·판정·게이트 키 동일).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판별 표 | ✅ | `test_financial_health.py` H1 |
| SC-2 F2 표·최신 vs 연간 | ✅ | H3, `test_facts.py` F1 |
| SC-3 실데이터 재판정 | ✅ | 저장 근거 8종목, scratchpad `sc3_f2.py` |
| SC-4 shadow 무영향 | ✅ | J2 |
| SC-5 live 덮어쓰기·F2 줄 | ✅ | J3 |
| SC-6 게이트 불변·계약 | ✅ | J3, API·프론트 테스트, gate 10키 양방향 일치 |
| SC-7 장중 shadow 실측 | ⏸ | 이월 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 94% | 100% | **97.6%** |

## Gap List (Critical 0)

| # | 심각도 | 확신 | 내용 | 위치 | 메인 확인 |
|---|---|:-:|---|---|---|
| I-1 | Important | 60% | `_balance_sheet` 가 `current_amount` 를 그대로 넘김 — 문자열(`"1,234"`)이면 예외 → health None → F2 판정이 조용히 사라짐. 같은 레이어 `evidence._amount`(쉼표 제거·bool 제외)는 문자열을 전제 | `facts.py` `_balance_sheet` | 확인 (`evidence.py:284` 존재) |
| M-1 | Minor | 95% | 자본잠식 reason 이 Design 예시(`자본총계 −…`)와 다름 | `financial_health.py` `server_f2` | 확인 |
| M-2 | Minor | 90% | off 에서도 health 를 계산·리포트 머리 JSON 에 기록 — FR-07 "off: 계산·기록 안 함" 과 문구 차이(LLM·gate 영향 없음) | `facts.compute_facts` | — |
| M-3 | Minor | 85% | gate `threshold` 는 `str()` 그대로(`"200.0"` 가능), reason 은 정규화(`"200"`) | `judgement._server_f2` | 확인 |
| M-4 | Minor | 80% | 최신 BS 가 있으나 총계가 빠지면 연간으로 넘어가지 않고 `재무 누락` | `facts._health` | 확인 |
| M-5 | Minor | 75% | 연도 없으면 기간 문자열 `"None …"` | `period_label` | 확인 |
| M-6 | Minor | 70% | 기준값 NaN 방어 없음 — 비교에서 예외(기존 임계값과 같은 기존 패턴) | `JudgementParams.from_dict` | — |
| M-7 | Minor(문서) | 90% | Design §3.3 "상태 표시"·상수 이름, Plan FR-06 중첩 구조·FR-09 기준값 화면 노출 문구 | 문서 | — |

## Act-1 (2026-12-01, 사용자 결정: 지금 모두 수정)

| # | 조치 | 테스트 |
|---|---|---|
| I-1 | `evidence._amount` 를 `amount` 로 공개해 `_balance_sheet` 가 사용 — 쉼표 문자열 판정, 못 읽는 값은 `재무 누락` | `test_comma_string_amounts_are_read`, `test_unreadable_amount_is_missing_but_other_facts_work` |
| M-1 | reason `자본잠식 — 자본총계 0 이하 ({period})`, Design 표 갱신 | H3 |
| M-2 | 코드 유지(리포트 기록은 판단 영향 없음), Plan FR-07·Design §3.3 문구 정정 | — |
| M-3 | `plain_number` 공개, gate threshold 에 사용 | `test_j_threshold_is_written_like_the_reason` |
| M-4 | 최신 BS 가 일반 기업 `재무 누락` 이면 연간 재시도, 둘 다 누락이면 최신 기록 | `test_latest_without_totals_falls_back_to_annual`, `…both_without_totals…` |
| M-5 | 연도 없으면 빼고 표기 | H4 2건 |
| M-6 | `JudgementParams.from_dict` 가 NaN·무한대 거절 | `test_nan_threshold_is_rejected` |
| M-7 | Design 상수명·status 문구, Plan FR-06·FR-09 정정 | — |

재확인: 관련 백엔드 1029 passed(시장 분석·API·설정·모델↔DDL), 변경 파일 ruff 0, `financial_health.py` 100%·`facts.py` 95%, SC-3 실데이터 8종목 재판정 결과 수정 전과 동일. 프론트 변경 없음. **일치율 97.6% → 100%(정적, 남은 갭 없음)**.

## Quality

- 커버리지: `financial_health.py` 100%, `judgement.py` 98%, `criteria_block.py` 94%(미커버는 기존 분기).
- 백엔드 990 passed, 프론트 831 passed, ruff·eslint 0, 새 tsc 오류 없음, 로컬 V110 적용.
- 레이어·40줄·if 2단계·프론트 상수 규칙 준수.

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 — 정적 97.6%, Important 1·Minor 7 |
| 0.2 | 2026-12-01 | Act-1 — 8건 모두 반영, 100% |
