# ma-extra-confirmation Planning Document

> **Summary**: 약한 체제(기본 약세·강한 약세)의 신규 매수는 '추가 확인 요소'를 정해진 개수 이상 갖춰야 진입한다. 확인 요소는 코드가 센다 — 외국인+기관 5일 누적 순매수와 시장 브리프 강도 상위 업종. 새 모드(off/shadow/live, 기본 shadow)로 켜고, live 면 `EXTRA_CONFIRMATION` 사유로 진입을 막는다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4.2 후보 B

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 체제별 매트릭스(최소 점수·모멘텀·손익비·최대 손절폭)는 반영했지만, prism 매트릭스의 마지막 열인 '추가 확인'이 없다. 약세장에서도 점수·모멘텀만 맞으면 진입하므로, 하락장 반등에 기대는 진입을 가려낼 장치가 없다. |
| **Solution** | 체제별 필요 개수(기본 bear·strong_bear = 1, 나머지 0)를 두고, 코드가 확인 요소 두 개를 센다: ① 외국인+기관 5일 누적 순매수 > 0(판단 사실 `smart_net_5d`) ② 종목 업종이 시장 브리프 강도 상위(브리프 보정의 `TOP_STRENGTH` 와 같은 조건). 알 수 없는 요소는 빼고, 둘 다 모르면 판정하지 않는다. 새 모드 `extra_confirmation_mode`(**V119**, 기본 shadow). |
| **Function/UX Effect** | shadow: 매수 기록 `gate.extra_confirmation` 에 체제·필요 개수·충족 요소·막힘 대상 여부가 쌓이고 판단표에 행이 생긴다. live: 미충족이면 `EXTRA_CONFIRMATION` 사유로 진입을 막는다. 설정 탭에서 모드와 체제별 개수를 정한다. |
| **Core Value** | 약세장 진입을 '수급이 받쳐 주거나 업종이 강한 종목'으로 좁힌다. LLM 판단을 거치지 않아 같은 데이터면 같은 결과가 나오고, 매수 지침은 바꾸지 않는다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 점수·모멘텀만으로 진입한다 — prism 국면 매트릭스의 '추가 확인'만 아직 없다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | ① 브리프가 꺼져 있거나 업종을 모르면 한 요소만 남아 판정이 수급 하나에 좌우 ② 5일 누적 순매수 > 0 이 너무 느슨하거나 빡빡함 ③ 같은 진입부를 고치는 ma-position-sizing(V118)과 충돌 |
| **SUCCESS** | 판정 단위 테스트(요소별·체제별·재료 없음), off·shadow 판단 불변, live 차단, 로컬 표본 재판정으로 막힘 대상 비율 제시, 실회차 shadow 기록 |
| **SCOPE** | 도메인 판정 → 매수 판단 기록·live 사유 → 설정·V119·API·프론트 → 판단표 장치 행 → 재판정·실측 |

---

## 1. Overview

### 1.1 Purpose

약한 체제의 신규 매수에 '추가 확인 요소 N개 이상'을 코드로 요구하고, 모드로 기록만 하거나 실제로 막는다.

### 1.2 Background

- prism 국면 매트릭스: 체제마다 최소 점수·손익비·최대 손절·모멘텀 신호·추가 확인 개수를 두고, 약세 두 단계(moderate_bear·strong_bear)만 추가 확인 1개를 요구한다. 확인 요소는 강한 수급(외국인+기관 5거래일 누적 순매수)·주도 섹터·동종업계 대비 저평가·1개월 이상 촉매이며 LLM 이 센다. (구조만 참고 — AGPL, 문장·수치 복사 없음)
- 우리 쪽 반영 현황: 체제별 최소 점수·모멘텀(기존), 손익비·최대 손절폭(PR #228). 추가 확인만 차이(비교 문서 §1 표).
- 코드로 셀 수 있는 재료:
  - `JudgementFacts.smart_net_5d` — 외국인+기관 5일 누적 순매수 금액(백만원), 서버 계산(ma-judgement-criteria).
  - 시장 브리프 업종 강도 — `macro_brief._strength_codes` 의 `TOP_STRENGTH`(순위 ≤ `macro_top_n` 이고 기준 값 > 0). 브리프 보정과 같은 판정.
- 저평가(PER 자료 없음)·촉매(LLM 만 판단 가능)는 이번 범위에서 뺀다 — LLM 판정 흔들림이 게이트로 번지지 않게.
- 같은 진입부(`judgement._gate_and_enter`)를 다른 세션의 **ma-position-sizing**(약세·경계 점수 → 0.5슬롯, V118 예약)이 고친다 → 이 기능은 **V119**, 구현(Do)은 position-sizing 머지 뒤.

### 1.3 Related Documents

- 비교 문서 §4.2: `docs/research/prism-insight-comparison.md`
- 체제별 값: `docs/archive/2026-12/ma-regime-price-limits/`
- 분산일 게이트(같은 게이트 패턴): `docs/archive/2026-12/ma-distribution-days/`
- 시장 브리프: `docs/archive/2026-12/macro-sector-brief/`(또는 idt 아카이브)
- 판단표: `docs/archive/2026-12/ma-shadow-review/`
- 진입 비중: `docs/01-plan/features/ma-position-sizing.plan.md`(다른 세션)

---

## 2. Scope

### 2.1 In Scope

- [ ] domain: 확인 요소 판정(수급·주도 업종), 체제별 필요 개수, 결과(충족 수·알 수 없는 요소·막힘 대상 여부)
- [ ] 매수 판단: 게이트 전 판정 → shadow 기록 / live `EXTRA_CONFIRMATION` 사유(분산일 게이트와 같은 `extra_reasons` 경로), 예외는 기록만
- [ ] 설정: `extra_confirmation_mode`(off·shadow·live, 기본 shadow) + `extra_confirmation_by_regime`(체제 → 개수 0~2, 기본 bear·strong_bear = 1), V119
- [ ] API·프론트: 설정 카드(모드·체제별 개수), 판단 근거 한 줄, 판단표 GATE 장치 행
- [ ] 로컬 표본 재판정(약세 체제 매수 판단) — 막힘 대상 비율·요소별 충족 수
- [ ] 실회차 1회 shadow 기록 확인

### 2.2 Out of Scope

- 저평가(PER)·촉매 요소, LLM 이 세는 확인 개수
- 매수 지침 문장 변경 (live 에서도 LLM 응답 형식 그대로)
- 진입 비중(ma-position-sizing), 분산일 강등과의 결합(분산일은 체제를 낮추지 않는 별도 게이트)
- 매도 판단

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 확인 요소 ① 수급: `smart_net_5d > 0` 이면 충족, 값이 없으면 알 수 없음 | High | Pending |
| FR-02 | 확인 요소 ② 주도 업종: 종목 업종이 시장 브리프 강도 순위 `macro_top_n` 안이고 기준 값 > 0 이면 충족(브리프 보정 `TOP_STRENGTH` 와 같은 판정). 브리프 없음·업종 모름·순위 없음이면 알 수 없음 | High | Pending |
| FR-03 | 체제별 필요 개수 `extra_confirmation_by_regime`(0~2), 기본 bear·strong_bear = 1, 나머지 0. 0 이면 판정하지 않는다(기록 없음) | High | Pending |
| FR-04 | 판정: 충족 수 ≥ 필요 개수 → 통과. 미달이고 알 수 없는 요소가 있어도 아는 요소로만 판정(알 수 없는 요소는 미충족으로 세지 않음 — 단, **두 요소 모두 알 수 없으면 판정하지 않고 막지 않음**) | High | Pending |
| FR-05 | 모드 `extra_confirmation_mode`: off(아무것도 안 함)·shadow(기록만)·live(미충족이면 `EXTRA_CONFIRMATION` 사유로 진입 막음). V119, 기본 shadow | High | Pending |
| FR-06 | 매수 기록 `gate.extra_confirmation`: mode·regime·required·met(요소 목록)·unknown(요소 목록)·would_block·error. 판단표 GATE 규칙(would_block·추가 차단·error)이 그대로 쓰도록 | High | Pending |
| FR-07 | 판정 예외는 진입을 막지 않는다 — 기록에 error 만 | High | Pending |
| FR-08 | 브리프 보정 live 가정 게이트(`gate.macro.would_pass`)에도 live 사유가 들어간다(재무 게이트·분산일과 같은 `extra_reasons` 경로) | Medium | Pending |
| FR-09 | 설정 API·프론트: 모드·체제별 개수 저장·조회·검증(0~2), 타입 동기화 | Medium | Pending |
| FR-10 | 판단 근거 한 줄(체제·필요/충족·요소), 판단표 장치 행 '약세 추가 확인' | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 결정성 | 같은 판단 사실·브리프면 같은 결과 | 단위 테스트 |
| 비용 | 추가 MCP·LLM 호출 0 | 코드 확인 |
| 호환 | off·shadow 에서 판단 결과·프롬프트 불변 | 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

| ID | Criteria | 확인 |
|----|----------|------|
| SC-1 | 판정 단위 테스트(요소별 충족·알 수 없음·둘 다 모름·체제별 개수 0/1/2·경계 `smart_net_5d = 0`) | pytest |
| SC-2 | off·shadow 에서 매수 판단 결과 불변, shadow 기록 100% (필요 개수 > 0 인 체제) | 테스트 + 실회차 |
| SC-3 | live 에서 미충족 → `EXTRA_CONFIRMATION` 사유·진입 없음, 충족 → 진입 | 테스트 |
| SC-4 | 로컬 표본 재판정: 약세·강한 약세 매수 판단의 막힘 대상 비율과 요소별 충족 수(수급·업종·둘 다 모름)를 표로 | 재판정 스크립트 |
| SC-5 | 판단표 '약세 추가 확인' 행 표시 | 프론트 테스트 + 화면 |
| SC-6 | 실회차(약세·강한 약세 체제) shadow 기록 확인 | 실회차 |
| SC-7 | 회귀 없음 | pytest·vitest |

### 4.2 Quality Criteria

- [ ] 함수 40줄·중첩 2단계, 설정값 하드코딩 금지
- [ ] DDL COMMENT, API 계약 동기화

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 브리프 off·업종 모름이면 수급 하나로만 판정 | 중 | 중 | 기록에 `unknown` 을 남겨 판단표·재판정에서 비율 확인. 둘 다 모르면 막지 않음 |
| 5일 누적 순매수 > 0 이 약세장에선 드물어 대부분 막힘 | 높음 | 중 | shadow 로 시작, SC-4 재판정으로 비율 제시 → live 전 기준(금액 문턱 등) 재결정. 문턱은 Design 에서 `judgement_params` 후보로 검토 |
| ma-position-sizing 과 같은 함수·설정·V 번호 충돌 | 중 | 높음 | V119 사용, Do 는 position-sizing 머지 뒤 최신 master 에서 |
| 분산일 게이트·재무 게이트와 사유 중복으로 미진입 사유가 늘어남 | 낮음 | 중 | 사유 코드를 따로 두고 판단표에서 장치별로 셈 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `ma_setting` | DB | V119 — `extra_confirmation_mode` VARCHAR(8) 기본 shadow, `extra_confirmation_by_regime` JSON(NULL=기본값) |
| 설정 API | API | 요청·응답에 두 필드 |
| `ma_decision.gate` | JSON | 새 키 `extra_confirmation` |
| `EntryGatePolicy` 사유 | 코드 | `EXTRA_CONFIRMATION(<체제>)` 추가(live 만) |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `judgement._gate_and_enter` | 게이트 인자 `extra_reasons` | 재진입·재무·동반 등락·분산일 | 사유 하나 추가 |
| `shadow_review.DEVICES` | 장치 표 | 판단표 | GATE 행 하나 추가 |
| 판단 근거 화면 | gate 키 읽기 | `utils/marketAnalysis.ts` | 줄 하나 추가 |
| 미진입 사유 집계 | 사유 코드 | entry_diagnostics | 새 코드 라벨 |

### 6.3 Verification

- [ ] 기존 게이트 테스트·판단표 테스트 통과
- [ ] 프론트 사유 라벨·판단표 라벨

---

## 7. Architecture Considerations

- 판정은 domain 순수 함수(입력: 체제·필요 개수·`smart_net_5d`·업종·브리프), 조립·기록은 application(`distribution_check.py` 와 같은 모양의 체크 객체), 게이트 연결은 기존 `extra_reasons`.
- 주도 업종 판정은 `macro_brief` 의 강도 판정을 재사용해 브리프 보정과 결과가 어긋나지 않게 한다.
- 설정 체제별 개수는 `min_momentum_by_regime` 과 같은 JSON 형식.

---

## 8. Convention Prerequisites

- Thin DDD·TDD, 함수 40줄, DDL COMMENT, 루트 §4-1 API 계약 동기화, 프론트 상수는 `src/types/*.ts`, prism AGPL — 문장·수치 복사 금지.

---

## 9. Next Steps

1. [ ] Design (`/pdca design ma-extra-confirmation`) — 로컬 표본 재판정(약세 체제 매수 판단의 `smart_net_5d`·업종 순위)으로 막힘 대상 비율 먼저 확인
2. [ ] ma-position-sizing 머지 확인 후 Do
3. [ ] 비교 문서 §4.2 갱신(A 완료·B 진행)은 이 기능 PR 에 포함

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | Initial draft (Checkpoint 1·2 답변: 코드 2요소·체제별 개수 기본 약세 1·재료 없음은 판정 안 함·전용 모드 V119) | 배상규 |
