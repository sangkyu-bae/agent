# ma-journal-recall Planning Document

> **Summary**: 청산 저널에서 비슷한 과거 거래(같은 종목 > 같은 섹터 > 같은 체제)를 최대 3건 골라 매수·매도 판단 참고 자료에 사실로만 넣는다. 기본 shadow — 고른 결과만 기록하고 LLM 입력은 바꾸지 않는다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-02
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 8 (매매일지 기억 검색)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 청산마다 저널(한 줄 요약·교훈·태그)을 쓰지만 판단은 그 저널을 보지 않는다. 저널은 원칙 후보로만 쓰이고, 원칙은 운영자가 켜야 들어간다(로컬 원칙 9개 모두 비활성). 같은 종목·섹터·시장 국면에서 무엇이 있었는지가 판단에 닿지 않는다 |
| **Solution** | 매수·매도 판단마다 저널을 점수로 골라(같은 종목 3 · 같은 섹터 2 · 같은 체제 1, 최근 순) 최대 3건을 `[비슷한 과거 거래]` 블록에 사실로만 넣는다(종목·진입 체제·청산 사유·수익률·보유일·한 줄 요약·교훈 2개). 행동 규칙은 지금처럼 활성 원칙만. 모드 off/shadow/on(기본 shadow, V113): shadow 는 고른 저널과 매칭 이유를 gate 에만 남긴다 |
| **Function/UX Effect** | shadow 기록으로 어떤 사례가 골라지는지 먼저 확인하고, on 이면 LLM 근거에 과거 사례가 인용된다. 판단 근거 화면에 고른 사례 수·매칭 이유가 보인다 |
| **Core Value** | 사례(사실)와 규칙(원칙)의 역할을 나눠, 운영자가 원칙을 켜지 않아도 과거 경험이 판단에 닿게 한다. LLM 입력을 바꾸는 기능이라 고르는 품질을 먼저 본다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 저널을 쓰지만 판단은 보지 않는다 — 과거 경험이 원칙(운영자 활성화)을 거쳐야만 판단에 닿는다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 표본 2건(고르는 품질 검증 어려움), 저널 교훈이 지시처럼 읽혀 판단을 끌고 감, 원칙과 역할 겹침, 참고 자료 길이 증가, V113 배포 순서, 매수·매도 지침 두 곳 변경 |
| **SUCCESS** | 고르기 표 테스트, shadow 에서 LLM 입력 불변 + gate 기록, on 에서 블록(최대 3건·사실만), 매수·매도 양쪽, 로컬 2건 재현 |
| **SCOPE** | 저널 고르기·블록·모드, 매수·매도 판단. 임베딩 유사도·태그 매칭·원칙 자동 활성화는 범위 밖 |

---

## 1. Overview

### 1.1 Purpose

청산 저널을 판단 시점에 다시 꺼내, 비슷한 과거 거래의 사실을 매수·매도 판단에 보여 준다.

### 1.2 Background — 로컬 (2026-12-02)

| 항목 | 값 |
|---|---|
| 저널 | 2건 — [E2E] 삼성전자(손절 −3.85%, 태그 기계적손절·단기급등후반전 등), HC홈센타(손절 −9.42%, 태그 strong_bear_env·tight_stop_loss·same_day_stopout 등). 교훈 4·5개 |
| 포지션 섹터 | 두 건 모두 비어 있음(섹터 기록 이전 진입) |
| 원칙 | 9개, 모두 비활성(`principle_auto_activate=false`), 확신도 1~2 |
| 매수 판단 체제 | strong_bear 45 · neutral 23 |

### 1.3 사용 가능한 재료 (코드 확인)

| 재료 | 위치 |
|---|---|
| 저널 | `ma_journal`(one_line·situation·evaluation·lessons·tags, position_id UNIQUE) |
| 포지션 | `ma_position`(symbol·sector·exit_reason·profit_rate·holding_days·exit_at·buy_decision_id) |
| 진입 체제 | `ma_decision.regime`(buy_decision_id) |
| 매수 참고 자료 | `judgement._context`(판단 기준 → 최근 청산 이력 → 리포트 요약 …) |
| 매도 참고 자료 | `positions._context`(포지션 → 공시 → … → 시장 체제 → 원칙) |
| 기존 조회 | `recent_journals`(인사이트 화면용) |

### 1.4 Related Documents

- 비교·순서: `docs/research/prism-insight-comparison.md` §4
- 저널·원칙: `docs/archive/` stock-analysis-agents(module-7)
- 재진입 이력(같은 종목 청산 사실): `docs/archive/2026-12/ma-reentry-guard/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 저널 고르기(점수·최근 순·최대 3건·매칭 이유) — 순수 함수
- [ ] 저장소: 판단용 저널 후보 조회(저널 + 포지션 + 진입 체제, 최근 순 상한)
- [ ] 매수·매도 참고 자료 `[비슷한 과거 거래]` 블록(on 일 때만)
- [ ] gate 기록 `journal_recall`(off 아니면): 고른 저널 id·종목·매칭 이유
- [ ] 매수·매도 지침 각 한 문장: 과거 거래는 참고 사례이며 규칙으로 따르지 않는다, 인용하면 청산일을 적는다
- [ ] 설정 `journal_recall_mode` off/shadow/on(기본 shadow, **V113**), 화면·API
- [ ] 판단 근거 화면 한 줄

### 2.2 Out of Scope

- 임베딩 유사도·태그 매칭·벡터 검색
- 원칙 자동 활성화·원칙 블록 변경
- 저널 작성 방식 변경
- 같은 판단에 들어간 최근 청산 이력(재진입) 블록과의 병합 — 겹치면 저널 블록은 같은 포지션을 빼지 않음(Design 에서 확정)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | 점수: 같은 종목 +3, 같은 섹터(둘 다 값이 있을 때) +2, 같은 진입 체제 +1. 점수 ≥ 1 만 후보, 점수 내림차순·청산 최근 순, 최대 3건 | High |
| FR-02 | 매수: 대상 종목·섹터·현재 체제로 고른다. 매도: 보유 포지션 종목·섹터·현재 체제, 지금 보유 중인 포지션 자신은 제외(청산 전이라 저널 없음) | High |
| FR-03 | 블록 줄: `- 2026-11-26 청산 · HC홈센타(060560) · 진입 체제 강한 하락 · 손절가 도달 · -9.42% · 보유 0일 · 매칭: 같은 체제` + 한 줄 요약 + 교훈 최대 2개. 지시 문장 없음 | High |
| FR-04 | 모드 off: 조회·기록 없음. shadow: 고른 결과를 `gate.journal_recall` 에만(LLM 입력 불변). on: 같은 기록 + 블록 | High |
| FR-05 | `gate.journal_recall` = `{mode, picked: [{journal_id, symbol, score, match}], candidates}` — 매수·매도 기록 모두 | Medium |
| FR-06 | 조회 실패는 경고 로그, 블록 생략, gate 에 error — 판단은 계속 | Medium |
| FR-07 | 매수·매도 지침 각 한 문장 | Medium |
| FR-08 | 설정·API·화면 모드, 판단 근거 한 줄(고른 사례 수·매칭 이유) | Low |

### 3.2 Non-Functional Requirements

| Category | Criteria |
|----------|----------|
| 무영향 | off·shadow 에서 LLM 입력 불변(지침 문장은 블록이 없으면 의미 없음), 진입·청산 판정 불변 |
| 호출 수 | 판단당 DB 조회 1회(후보 상한 50) |
| 길이 | 블록 최대 3건·교훈 2개·요약 120자 자름 |
| 규칙 | 고르기는 도메인 순수 함수, 함수 40줄·if 2단계 |

---

## 4. Success Criteria

- [ ] SC-1: 고르기 표 테스트 — 같은 종목 우선, 섹터 비면 체제만, 점수 0 제외, 동점은 최근 순, 3건 상한
- [ ] SC-2: shadow — 매수·매도 LLM 입력이 off 와 같고 gate 기록만
- [ ] SC-3: on — 매수·매도 참고 자료에 블록, 사실만(지시어 없음), 최대 3건
- [ ] SC-4: 로컬 재현 — strong_bear 체제 매수 판단이면 HC홈센타 저널(진입 체제 strong_bear)이 '같은 체제'로 골라지고, 삼성전자 매수 판단이면 [E2E] 삼성전자 저널이 '같은 종목'으로 골라짐
- [ ] SC-5: 회귀·계약, 지침 길이 기대값 갱신
- [ ] SC-6: 장중 shadow 실측 — 고른 사례가 판단과 관련 있는지 표본 확인 (이월 가능)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 저널 교훈이 지시처럼 읽혀 판단을 끌고 감 | Medium | Medium | 블록은 사실·교훈 인용만, 지침에 "규칙으로 따르지 않는다", 기본 shadow |
| 표본 2건 — 고르는 품질 검증 어려움 | Medium | High | shadow 로 매칭 이유를 쌓은 뒤 on |
| 원칙과 역할 겹침 | Low | Medium | 사례=사실, 규칙=활성 원칙(사용자 결정) |
| 참고 자료 길이 증가 | Low | Medium | 3건·교훈 2개·요약 자름 |
| 매수·매도 지침 두 곳 변경 | Low | High | `prompt_chars` 갱신, 배포 후 두 지침 초기화 |
| V113 배포 순서 | Medium | Medium | archive 이월 항목 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change |
|----------|------|--------|
| 저널 고르기 (신규) | Domain | 순수 함수 + 모드 |
| 저널 후보 조회 | Application port / Infra | 신규 메서드 |
| `judgement._context`·`_gate_and_enter` | Application | 블록·gate |
| `positions._context`·`_base` | Application | 블록·gate |
| 매수·매도 지침 | Prompt | 각 한 문장 |
| `ma_setting` | DB | `journal_recall_mode` (V113) |
| 설정·판단 근거 화면 | Frontend | 모드·한 줄 |

### 6.2 Current Consumers

| Resource | Code Path | Impact |
|----------|-----------|--------|
| 매수·매도 gate JSON | 판단 근거, 미진입 사유 집계 | 키 추가 |
| 매수·매도 지침 길이 | 배포 reset 대조 | 기대값 갱신 |
| `ma_setting` ORM | 설정 조회 | V113 미적용 시 실패 |

---

## 7. Architecture Considerations

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 원칙과 관계 | 사례만 / 원칙 출처 / 후보 포함 | **사례는 사실만, 규칙은 원칙** (사용자 결정) | 역할 분리 |
| 고르는 기준 | 종목>섹터>체제 / 체제만 / 최근 N | **같은 종목 > 같은 섹터 > 같은 체제** (사용자 결정) | 섹터 비어도 동작 |
| 대상 | 매수만 / 매수·매도 | **매수·매도 둘 다** (사용자 결정) | 보유 중 판단에도 과거 사례 |
| 모드 | off/shadow/on / on 기본 / 없음 | **V113, 기본 shadow** (사용자 결정) | LLM 입력 변경이라 고르기 품질 먼저 |

---

## 8. Convention Prerequisites

- TDD, worktree `wt/ma-journal-recall`
- **마이그레이션 V113 예약**
- 매수·매도 지침 변경 → `prompt_chars` 기대값 갱신, 배포 후 두 지침 reset
- 프론트 변경 → node_modules junction
- worktree 테스트는 메인 `idt/.venv` python + `-m dotenv -f <메인 .env> run --`

---

## 9. Next Steps

1. [ ] Design: 점수·동점 규칙, 후보 조회 쿼리(조인·상한), 블록 문구·위치(매수: 최근 청산 이력 다음 / 매도: 매수 당시 근거 다음), gate 모양, 지침 문장, 화면 문구
2. [ ] `/pdca design ma-journal-recall`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-02 | 초안 — 로컬 저널 2·원칙 9(비활성), 사례=사실·종목>섹터>체제·매수·매도·V113 shadow (사용자 결정) | 배상규 |
