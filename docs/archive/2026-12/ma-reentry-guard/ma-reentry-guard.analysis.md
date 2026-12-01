# ma-reentry-guard Analysis Report

> **Feature**: ma-reentry-guard (prism 비교 §4 후보 4 — 같은 종목 반복 손절 차단 + 최근 청산 이력)
> **Date**: 2026-12-01
> **Code**: worktree `wt/ma-reentry-guard` (feat/ma-reentry-guard, 미커밋, base c238ec9)
> **Docs**: Plan v0.1, Design v0.3
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V111·실데이터 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손실 청산한 종목에 곧바로 다시 들어가 같은 이유로 또 잃는 것을 막을 장치가 없고, 매수 판단 LLM 은 그 이력을 모른다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 진입 감소, 설정 컬럼 추가(V111) 배포 순서, 지침 문장 변경(reset 필요), 청산 이력 조회 추가 쿼리 |
| **SUCCESS** | 냉각 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.reentry` 기록, live 에서 사유 추가, 참고 자료 이력 줄, 로컬 실데이터 재현 |
| **SCOPE** | 같은 종목 손실 청산 냉각(기본 14일·1회), 모드 off/shadow/live, 매수 참고 자료 청산 이력 + 지침 한 문장 |

---

## Strategic Alignment

- 핵심 문제 해결: 손실 청산 직후 재진입을 규칙으로 판정해 기록(shadow)하고, live 면 막는다. 매수 LLM 에 같은 종목 최근 청산 이력이 들어간다.
- shadow 는 진입 판정 불변(J2 — 참고 자료·판정·사유·포지션 수가 off 와 같음). 이력 블록은 모드와 무관하게 들어가므로 off/shadow 모두 LLM 입력은 바뀐다(Plan FR-05 결정대로, 진입 판정에는 쓰이지 않음).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 냉각 판정 표 | ✅ | `test_reentry.py` R1·R2 (경계 14일, 올림, 이익 청산, 가격 손실, max_losses=2) |
| SC-2 shadow 무영향 + 기록 | ✅ | J2 |
| SC-3 live 사유·미진입 | ✅ | J3 (손실 막힘, 이익 청산 통과) |
| SC-4 이력 블록·지침 | ✅ | J4 (3건·최근 순·위치·생략), P1, 지침 2957→3024자 |
| SC-5 로컬 실데이터 재현 | ✅ | HC홈센타 11-26 11:15 손절 → 11-29·11-30·12-10 11:00 막힘(11·11·1일 남음), 12-11 통과. [E2E] 삼성전자 11-26 08:24 → 12-10 11:00 통과 |
| SC-6 회귀·계약·사유 라벨 | ✅ | 백엔드 관련 1079 passed, 프론트 MarketAnalysis 526 passed, API·설정 저장소·모델↔DDL, `RECENT_LOSS_EXIT` 라벨 |
| SC-7 장중 shadow 실측 | ⏸ | 이월 — 손실 청산 종목이 후보에 올라야 함 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 96% | 98% | **97.6%** |

gap-detector 가 확인한 정합 항목: naive UTC 비교(DI `_utcnow`·DB `exit_at`), 조회(`exit_at >= now-N일`)와 판정(`now-exit_at <= N일`) 경계 일치, None(조회 실패)·[](이력 없음) 분리, live 사유가 macro would 게이트에도 반영, 시세 없음 경로 기록, 수익률 소수 2자리, domain 이 표준 라이브러리만 import, V111 COMMENT·`_ALTERS`, 종목 인덱스 사용.

## Gap List (Critical 0 · Important 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 70% | `reentry_check._line`, `reentry.reentry_reason`, FE `decisionReentryNote` | 청산일을 UTC 날짜로 표시 — UTC 15시(KST 자정) 이후 청산이면 하루 이른 날짜. 장중 청산이 대부분 | 표시 날짜만 KST 로 변환 |
| G-2 | Minor | 85% | Plan FR-02·FR-03 | Plan 은 "달력일"·`last_exit_at`, 구현은 24시간×N 창·`last_loss_at`(Design 과는 일치) | Plan 문구 정정 |
| G-3 | Minor | 90% | `SettingsTab.tsx` 재진입 카드 | 설명이 "기본 14일" 고정 — 설정값을 보이지 않음 | `judgement_params.reentry_cooldown_days ?? 14` 표시 |
| G-4 | Minor | 90% | FE `decisionReentryNote` | 조회 실패 줄에 모드 표시, 막히지 않은 손실의 "기준 미만" 분기 — Design §5 에 없음 | Design §5 갱신 |
| G-5 | Minor | 80% | 테스트 | (a) live 재진입 + macro would 게이트, (b) FE "기준 미만" 분기, (c) 미진입 사유 카드에 라벨 렌더 — 테스트 없음 | 테스트 3건 추가 |
| G-6 | 정보 | 95% | `judgement._gate_and_enter` 147줄, `__call__` 92줄 | 40줄 초과 — 기존 부채(+4·+4줄) | 별도 리팩터 후보 |

참고: `JudgementParams.from_dict` 의 int 변환은 14.9 → 14 로 자른다(기존 `smart_days` 와 같은 동작, Gap 아님).

## Act-1 (2026-12-01, 사용자 결정: 지금 모두 수정)

| # | 조치 | 테스트 |
|---|---|---|
| G-1 | 표시 날짜만 한국 날짜 — 도메인 `kst_day`(round.KST_OFFSET 재사용)를 사유·참고 자료 블록에, FE `kstDay`(오프셋 없는 ISO 는 UTC 로 읽음)를 판단 근거에. 저장·비교·gate 시각은 naive UTC 그대로 | R2-KST, J7, FE E1-KST |
| G-2 | Plan v0.2 — FR-02 24시간×N 창(경계 포함)·KST 표시, FR-03 gate 키를 Design §3.4 로 | — |
| G-3 | 설정 카드 설명에 `reentryDays(judgement_params)`(없으면 14) | FE S2 ×2 |
| G-4 | Design v0.4 §5 — 기준 미만 줄·오류 줄 모드 표시, §10 표시 날짜 규칙 | — |
| G-5 | J6(live 재진입이 브리프 가정 게이트 `would_pass` 도 막음 — 이미 동작, 확인 테스트), FE E1 기준 미만, 미진입 사유 카드 라벨 렌더 | J6, FE E1-b, 카드 |
| G-6 | 기존 부채 — 변경 없음 | — |

재확인: 백엔드 관련 1082 passed, 프론트 MarketAnalysis·utils·types 531 passed, 변경 파일 ruff·eslint 0. **일치율 97.6% → 100%(정적, 남은 갭 없음, G-6 정보 항목 제외)**.

## Quality

- 커버리지: `reentry.py` 100%, `reentry_check.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음. 프론트 전체 실행의 실패 10건/5파일은 master 에서도 같은 기존 실패(ChatPage·컬렉션 모달·DatasetsTab·KB 상세).
- 로컬 V111 적용(ma_setting.reentry_mode=shadow).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 — 정적 97.6%, Minor 5·정보 1 |
| 0.2 | 2026-12-01 | Act-1 — Minor 5건 반영, 100% |
