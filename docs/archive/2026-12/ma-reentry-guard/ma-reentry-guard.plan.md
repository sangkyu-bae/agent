# ma-reentry-guard Planning Document

> **Summary**: 손실 청산한 종목에 14일 안에 다시 들어가는 것을 진입 게이트 사유로 판정한다(기본 shadow — 기록만). 매수 참고 자료에는 같은 종목의 최근 청산 이력을 넣고, 이력이 있으면 지난번과 다른 점을 근거에 적게 한다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 4 (같은 종목 반복 손절 차단 + 최근 매도 이력 주입), §4.1 단계 3

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 매수 판단은 같은 종목을 얼마 전에 손실로 청산했는지 모른다. 참고 자료에는 지금 보유 중인 포지션만 있고, 진입 게이트도 보유 여부(`ALREADY_HELD`)만 본다. 그래서 같은 이유로 다시 들어가 다시 잃는 것을 막을 장치가 없다 |
| **Solution** | 같은 종목의 최근 손실 청산(실현 수익률 < 0, 사유 무관)을 세어, 직전 손실 청산 후 14일 안이면 게이트 사유 `RECENT_LOSS_EXIT` 로 판정한다. 모드 off/shadow/live(기본 shadow, V111): shadow 는 `gate.reentry` 에 "live 였다면 막혔는지"만 남긴다. 매수 참고 자료에는 모드와 무관하게 최근 청산 이력(날짜·사유·수익률·보유일)을 넣고, 지침에 "이력이 있으면 지난번과 다른 점을 근거에 적는다"를 더한다 |
| **Function/UX Effect** | 손실 청산 직후 재진입 시도가 매수 기록에 남아, 몇 번이나 막혔을지 셀 수 있다. LLM 근거에 지난 청산과의 차이가 적힌다. live 로 바꾸면 냉각 기간 동안 재진입이 막힌다 |
| **Core Value** | 반복 손실을 코드 규칙으로 막을 수 있게 준비하되, 표본이 없는 지금은 기록부터 쌓는다(§4.1 "게이트를 늘리는 항목은 shadow 부터"). 손절·트레일링·추세 약화·LLM 매도 모두 "손실"이면 같은 냉각 규칙을 쓴다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 손실 청산한 종목에 곧바로 다시 들어가 같은 이유로 또 잃는 것을 막을 장치가 없고, 매수 판단 LLM 은 그 이력을 모른다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 진입 감소, 설정 컬럼 추가(V111) 배포 순서, 지침 문장 변경(reset 필요), 청산 이력 조회 추가 쿼리 |
| **SUCCESS** | 냉각 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.reentry` 기록, live 에서 사유 추가, 참고 자료 이력 줄, 로컬 실데이터(삼성전자 11-26 손절 → 11-29·30 판단 4건) 재현 |
| **SCOPE** | 같은 종목 손실 청산 냉각(기본 14일·1회), 모드 off/shadow/live, 매수 참고 자료 청산 이력 + 지침 한 문장. 섹터 단위 냉각·매매일지 기억(후보 8)·펀더 게이트(후보 7)는 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

손실 청산 직후 같은 종목 재진입을 규칙으로 판정해 기록하고(shadow), 매수 판단에 그 종목의 최근 청산 이력을 보여 준다.

### 1.2 Background — 로컬 데이터 (2026-12-01)

| 항목 | 값 |
|---|---|
| 포지션 | 2건, 둘 다 손절(stop) — 삼성전자([E2E] 테스트, 11-23 진입 → 11-26 −3.85%), HC홈센타(11-26 진입 → 당일 −9.42%) |
| 같은 종목 재진입 | 0건 |
| 손절 후 14일 안 같은 종목 매수 판단 | 4건(삼성전자 11-29 ×3, 11-30 ×1) — 모두 점수 미달 skip. 근거에 '손절'이 나온 건 2건(지난 청산을 안 것이 아니라 손절가 언급) |
| 매수 판단 전체 | 63건(43종목), enter 1 · skip 62 |

규칙이 막았을 진입은 아직 0건이다. 그래서 기본 shadow 로 기록부터 쌓고(§4.1), 이력 주입은 진입에 영향이 없으니 바로 넣는다.

### 1.3 사용 가능한 재료 (코드 확인)

| 재료 | 위치 |
|---|---|
| 청산 기록 | `ma_position` — `exit_at`(UTC)·`exit_reason`(stop·trail·trend·judge, 과거 target)·`profit_rate`·`holding_days`·`buy_decision_id` |
| 매도 판단 근거 | `ma_decision`(kind=sell, `position_id`) |
| 진입 게이트 | `account.EntryGatePolicy.check(…)` — 사유 목록(`ALREADY_HELD`·`SECTOR_*` 등) |
| 게이트 호출·gate 기록 | `judgement._gate_and_enter` (macro shadow 의 `would` 계산 선례) |
| 매수 참고 자료 | `judgement._context` → `render_criteria`·`render_account`(보유 포지션) |
| 모드 선례 | `macro_mode`·`industry_f2_mode` (설정 컬럼 → 검증 → ORM → 저장소 → 라우터 → 프론트) |

### 1.4 Related Documents

- 비교·순서: `docs/research/prism-insight-comparison.md` §4·§4.1
- 미진입 사유 집계(카드): `docs/archive/2026-12/ma-entry-gate-diagnostics/`
- shadow/live 선례: `docs/archive/2026-11/macro-sector-brief/`, `docs/archive/2026-12/ma-industry-f2/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 재진입 냉각 판정(최근 손실 청산 목록 + 판단 시각 + 기준 → 막힘 여부·사유·남은 일수) — 순수 함수
- [ ] 포지션 저장소: 종목별 최근 청산 조회(판단 시각 기준 기간 안, 손익 무관 — 이력 주입과 냉각 판정 공용)
- [ ] 게이트: live 에서 `RECENT_LOSS_EXIT` 사유 추가, shadow 는 실제 게이트 불변 + `gate.reentry`(청산 목록 요약·would_block·mode)
- [ ] 매수 참고 자료: 같은 종목 최근 청산 이력 블록(모드와 무관)
- [ ] 매수 지침: "최근 청산 이력이 있으면 지난번과 다른 점을 근거에 적는다" 한 문장
- [ ] 설정: `reentry_mode` off/shadow/live(기본 shadow, **V111**), 기준값 `judgement_params`(냉각 일수 기본 14, 손실 청산 횟수 기본 1)
- [ ] 설정 화면·API·판단 근거 화면(gate.reentry 한 줄) — API 계약 동기화
- [ ] 미진입 사유 집계(카드)가 새 사유를 알아보게 한다

### 2.2 Out of Scope

- 섹터·업종 단위 냉각
- 이익 청산 후 재진입 제한
- 매매일지 기억 검색(후보 8)·펀더 하드 게이트(후보 7)
- 매도 판단 쪽 변경
- 과거 기록 소급

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 손실 청산 = `profit_rate < 0` 인 청산(사유 무관). `profit_rate` 가 없으면 `exit_price < entry_price` 로 본다 | High |
| FR-02 | 냉각 판정: 판단 시각 기준 최근 `reentry_cooldown_days`(기본 14) × 24시간 창(경계 포함) 안의 같은 종목 손실 청산이 `reentry_max_losses`(기본 1)회 이상이면 막힘. 사유 `RECENT_LOSS_EXIT(n회, 마지막 YYYY-MM-DD, D일 남음)` — 날짜는 한국 날짜, 남은 일수는 올림 | High |
| FR-03 | 모드 off: 판정·기록 없음. shadow: 실제 게이트 불변, `gate.reentry` 에 `{mode, losses, last_loss_at, days_left, cooldown_days, max_losses, would_block, exits}` (Design §3.4). live: 같은 기록 + 게이트 사유 추가 | High |
| FR-04 | `gate.reentry` 는 진입 경로와 시세 없음 경로 모두(gate 가 있는 매수 기록) | Medium |
| FR-05 | 매수 참고 자료 `[최근 청산 이력 — 서버 기록]`: 같은 종목의 기간 안 청산(손익 무관, 최근 순 최대 3건) — 청산일·사유(한글)·수익률·보유일. 없으면 블록 생략. 모드와 무관 | High |
| FR-06 | 매수 지침 한 문장: 최근 청산 이력이 있으면 지난번 청산 이유와 지금이 무엇이 다른지 근거에 적는다 | Medium |
| FR-07 | 설정: `reentry_mode`(off/shadow/live, 기본 shadow) 컬럼, 기준값은 `judgement_params` 의 `reentry_cooldown_days`·`reentry_max_losses`. 설정 API·화면에 모드 | Medium |
| FR-08 | 판단 근거 화면에 `gate.reentry` 한 줄(손실 청산 n회·마지막 날짜·남은 일수·모드·막힘 여부) | Low |
| FR-09 | 미진입 사유 집계가 `RECENT_LOSS_EXIT` 를 한 사유로 센다(live 일 때만 생김) | Low |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | off·shadow 에서 진입 판정 불변. 이력 블록·지침 문장은 진입 판정에 쓰이지 않음 |
| 재현성 | 같은 청산 기록·판단 시각이면 같은 판정 |
| 호출 수 | 매수 판단당 포지션 조회 1회 추가(종목·기간 조건) |
| 규칙 | 판정은 도메인 순수 함수, 함수 40줄·if 2단계, 시각은 UTC |

---

## 4. Success Criteria

- [ ] SC-1: 냉각 판정 표 테스트 — 손실 1회 13일 전 막힘 / 15일 전 통과 / 이익 청산 통과 / profit_rate 없음 + 가격 손실 막힘 / max_losses=2 에서 1회 통과 / 경계(정확히 14일)
- [ ] SC-2: shadow — 진입 판정·사유·포지션 수가 off 와 같고 `gate.reentry` 만 추가 (단위 테스트)
- [ ] SC-3: live — 사유 `RECENT_LOSS_EXIT` 추가로 미진입, `gate.reentry.would_block=true` (단위 테스트)
- [ ] SC-4: 참고 자료 — 이력 블록 내용·최대 3건·없으면 생략, 지침 문장·`prompt_chars` 갱신
- [ ] SC-5: 로컬 실데이터 재현 — HC홈센타(11-26 손절)·삼성전자(11-26 손절) 기록으로 11-29·30 판단 시각이면 막힘, 12-11 이후 통과
- [ ] SC-6: 시장 분석 테스트 묶음 통과, 설정 API·화면 계약 일치, 미진입 사유 카드가 새 사유 표시
- [ ] SC-7: 장중 회차 shadow 실측 — `gate.reentry` 기록 확인 (손실 청산 종목이 후보에 올라야 하므로 이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 표본 0건 — 규칙 효과를 아직 모름 | Medium | High | 기본 shadow, `would_block` 표본 확인 후 운영자가 live 결정 |
| live 전환 시 진입 감소 | Medium | Medium | 냉각 일수·횟수를 JSON 으로 조정 가능 |
| 이력 주입이 LLM 점수를 낮춤(진입 감소) | Low | Medium | 지침은 "다른 점을 적는다"만 — 감점 지시 없음. 근거 기록으로 확인 |
| `[E2E]` 테스트 포지션이 로컬 판정에 섞임 | Low | High | 로컬 한정, 실측 해석 때 구분(코드 예외 없음) |
| V111 배포 순서 | Medium | Medium | archive 이월 항목에 배포 순서 기록 |
| 지침 변경 → reset 필요 | Low | High | `prompt_chars` 갱신(현재 2957 + 문장), 배포 후 "기본 지침으로 바꾸기" |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 재진입 냉각 판정 (신규) | Domain | 순수 함수 + 모드 enum |
| `EntryGatePolicy.check` | Domain | 냉각 사유 인자(기본 없음 → 기존 호출 불변) |
| 포지션 저장소 포트·구현 | Application/Infra | 종목별 최근 청산 조회 |
| `judgement._gate_and_enter`·`_context` | Application | gate.reentry, 이력 블록 |
| 매수 지침(BUY_JUDGE) | Prompt | 한 문장 |
| `entry_diagnostics` | Domain | 새 사유 정규화 |
| `ma_setting` | DB | `reentry_mode` 컬럼 (V111) |
| 설정 API·화면, 판단 근거 화면 | API/Frontend | 모드 필드, gate.reentry 줄 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| `EntryGatePolicy.check` | `_gate_and_enter`(실제·would 두 번), 테스트 | 인자 기본값으로 기존 호출 무수정 |
| 매수 gate JSON | 판단 근거 화면, 미진입 사유 집계 | 키 추가만 |
| `ma_setting` ORM | 설정 조회 전 경로 | V111 미적용 시 조회 실패 — 배포 순서 |
| 매수 지침 길이 | `test_default_prompts` | 기대값 갱신 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 손실의 정의 | stop 만 / 손실 청산 전부 | **손실 청산 전부** (사용자 결정) | "같은 이유로 또 잃는다"는 사유와 무관, trail·trend·judge 손실도 포함 |
| 기준 | 14일 1회 / 14일 2회 | **14일 내 1회** (사용자 결정) | 일반적인 냉각 기간 방식, JSON 으로 조정 |
| 모드 위치 | 설정 컬럼 / JSON | **설정 컬럼 V111** (사용자 결정) | `macro_mode`·`industry_f2_mode` 와 같게 화면에서 전환 |
| 이력 주입 | 이력+지침 / 이력만 / live 만 | **이력 + 지침 한 문장, 모드 무관** (사용자 결정) | 진입 판정에 영향 없음, 근거에 차이가 남음 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-reentry-guard`
- **마이그레이션 V111 예약** (`ma_setting.reentry_mode`, COMMENT 한 줄 형식, 모델↔DDL 테스트 `_ALTERS` 추가)
- 지침 변경 → `prompt_chars` 기대값 갱신, 배포 후 매수 지침 reset
- 프론트 변경 → node_modules junction (worktree 삭제 전 먼저 제거)
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 판정 함수 시그니처·사유 문자열, 저장소 조회 조건(인덱스 확인), `gate.reentry` 모양, 이력 블록 문구·위치, 지침 문장, 설정·판단 근거 화면 문구, 미진입 사유 정규화
2. [ ] `/pdca design ma-reentry-guard`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 초안 — 로컬 포지션 2건·재진입 0건, 손실 청산 전부·14일 1회·V111 모드·이력+지침 (사용자 결정) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — FR-02 냉각 창을 24시간×N(경계 포함)·표시 날짜 KST 로, FR-03 gate 키를 Design §3.4 와 맞춤 | 배상규 |
