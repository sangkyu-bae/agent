# macro-brief-high-scope Planning Document

> **Summary**: 시장 브리프에서 심각도 high 리스크가 업종 −1 로 쓰이는 범위를 줄인다. 검색 원문 인용 대조·이벤트당 업종 수 상한·지침 기준 강화로 high 를 거르고, 통과하지 못한 이벤트는 medium 으로 낮춰 기록한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 1 (§4.1 단계 1, 2·5 와 병렬)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 실측 브리프 3건 중 2건이 "기준금리 인상"을 high 로 매기고 금융·보험·부동산·건설·유통 5개 업종에 −1 을 걸었다. 같은 뉴스가 다른 회차에서는 medium 이었고, 증시 부양책(증안펀드)도 high 리스크로 분류됐다. 지금 필터는 업종명·심각도 값·날짜만 확인하고 심각도 판단 자체는 확인하지 않는다. |
| **Solution** | high 는 ① 검색 원문에서 그대로 인용한 근거 문장이 있고 ② 그 문장에 피해 업종명(또는 별칭)이 나오며 ③ 피해 업종이 2개 이하일 때만 유지한다. 조건을 통과하지 못하면 medium 으로 낮추고 사유를 남긴다. 지침에는 거시 이벤트는 medium 까지, 호재는 리스크에 넣지 않는다는 기준을 추가한다. |
| **Function/UX Effect** | 거시 뉴스 한 건이 여러 업종 종목에 일괄 −1 을 주는 일이 없어진다. 판단 기록(`gate.macro`)에 기존 규칙과 새 규칙 결과가 함께 남아 장중 회차로 효과를 셀 수 있고, 검색 원문 저장으로 지난 브리프에 규칙을 다시 적용해 볼 수 있다. |
| **Core Value** | LLM 이 매긴 심각도를 코드가 원문으로 확인한 뒤에만 감점에 쓴다. 날짜 원문 대조와 같은 방식이라 재현성이 유지되고, live 전환 전 필수 조건(비교 문서 §4)을 채운다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | LLM 이 거시 뉴스를 high 로 넓게 매겨 관련 없는 업종 종목에 −1 이 걸린다. live 전환 전에 막아야 한다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록으로 보정 효과를 보고 live 전환을 결정하는 사람 |
| **RISK** | 별칭·인용 대조가 너무 엄격하면 정당한 high 까지 모두 medium 이 되어 리스크 감점이 사라진다 |
| **SUCCESS** | 표본 3건 기준 RISK_HIGH 적용 이벤트 4→1 이하, 장중 3회차에서 기존·새 규칙 결과 기록 100%, 진입 결정 변화 0 (shadow) |
| **SCOPE** | 도메인 필터·보정 규칙 → LLM 출력 스키마·지침 → 원문 저장(V109) → gate.macro 비교 기록 → 화면 강등 표시 → 장중 실측 |

---

## 1. Overview

### 1.1 Purpose

시장 브리프의 리스크 감점(`RISK_HIGH`, −1)이 검색 원문으로 확인된 업종 직접 영향에만 적용되도록 한다.

### 1.2 Background

- 시장 브리프(PR #166·#169)는 가점(+1)은 업종지수 계산으로만, 감점(−1)은 강도 하위 또는 LLM 이 high 로 매긴 리스크 이벤트로 준다(비교 문서 §5 결정 2026-11-30).
- 현재 `_risk_codes`(`idt/src/domain/market_analysis/macro_brief.py`)는 `severity == "high"` 이고 업종명이 `affected_sectors` 에 있으면 바로 −1 이다.
- `BriefFilterPolicy` 는 허용 업종명, 심각도 값, 원문 날짜만 확인한다. 날짜는 원문 대조로 환각을 막았지만 심각도와 업종 범위는 LLM 판단을 그대로 쓴다.
- 검색 원문(Perplexity)은 `ma_market_brief` 에 저장되지 않아 지난 브리프로 규칙을 다시 검증할 수 없다.

**로컬 실측 표본 (2026-11-30, 브리프 id 1~3)**

| 브리프 | 이벤트 | 심각도 | 피해 업종 | 문제 |
|---|---|---|---|---|
| 1 | 기준금리 3.25% 인상 | medium | 금융·부동산·건설·전기·가스·유통 | (기준 사례) |
| 2 | 기준금리 3.25% 인상 | **high** | 금융·보험·부동산·건설·유통 | 시장 전체 거시 뉴스를 업종 감점으로 씀. 회차마다 판정이 다름 |
| 2 | 반도체 수출 공급망 의존 경고 | **high** | 전기·전자·제조 | 분석 기사를 high 로 판정, 가장 강한 업종에 −1 |
| 3 | 기준금리 3.25% 인상 | **high** | 금융·보험·부동산·건설·유통 | 위와 같음 |
| 3 | 증안펀드 납입 논의 | **high** | 증권·금융 | 부양책을 리스크로 분류 — 방향이 반대 |

회차 #271 매수 판단 3건 중 1건(유통)이 이 규칙으로 −1 을 받았다(아카이브 보고서 §7.1).

### 1.3 Related Documents

- 비교 문서: `docs/research/prism-insight-comparison.md` §4 후보 1, §4.1 병렬 규칙
- 시장 브리프 PDCA: `docs/archive/2026-11/macro-sector-brief/` (설계 §3.1·§3.2·§3.5, 보고서 §7.3)

---

## 2. Scope

### 2.1 In Scope

- [ ] LLM 출력에 이벤트별 근거 인용(`evidence`) 추가 — 검색 원문에서 그대로 옮긴 문장
- [ ] high 검증 규칙(도메인): 업종 수 상한 → 인용 원문 대조 → 인용에 업종명·별칭 등장. 통과 못 하면 medium 강등 + 사유 코드
- [ ] KIS 업종명 별칭 표(예: 전기·전자 ↔ 반도체·전자, 유통 ↔ 소매·백화점·편의점) — 도메인 상수
- [ ] `RiskEvent` 에 원래 심각도·강등 사유·인용 필드 추가, 저장·복원
- [ ] `market_brief` 지침 강화: 거시 이벤트(금리·환율·수출·유가·정책 전반)는 medium 까지, risk_events 는 악재만(부양책·호재는 themes), high 는 업종명이 들어간 원문 문장 인용 필수
- [ ] 검색 원문 저장: `ma_market_brief.research_text` (V109)
- [ ] `gate.macro` 에 기존 규칙 결과(`legacy`: value·codes)를 함께 기록
- [ ] 강등 건수를 `dropped` 옆 집계로 기록(`downgraded`), 브리프 화면에 "high→medium 강등" 표시와 사유
- [ ] 저장된 브리프에 새 규칙을 다시 적용하는 점검 스크립트(로컬 전용, 저장소 커밋 여부는 Design 에서)
- [ ] 장중 3회차 실측으로 기존·새 규칙 결과 비교

### 2.2 Out of Scope

- live 전환 자체 (shadow 기본값 유지, 전환은 표본 확인 후 별도 결정)
- 업종 강도(+1·하위 −1) 규칙 변경
- 테마(themes) 검증 강화 — 감점에 쓰이지 않음
- 상한 K·별칭 표를 `ma_setting` 운영자 설정으로 노출 (코드 기본값으로 시작)
- 기존 브리프 1~3 의 원문 복구 (ai_run 입력에서 찾을 수 있으면 점검 스크립트에서만 사용)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | LLM 이벤트 스키마(`BriefEventModel`)에 `evidence`(원문 인용, 300자 이내, 선택) 추가. 길면 자르고 거부하지 않는다 | High | Pending |
| FR-02 | 업종 수 상한: high 이벤트의 피해 업종(집계 지수 '제조' 제외)이 `MAX_HIGH_SECTORS`(기본 2)를 넘으면 medium 강등, 사유 `TOO_MANY_SECTORS` | High | Pending |
| FR-03 | 인용 대조: high 이벤트의 `evidence` 가 없거나 공백·따옴표 정규화 후 검색 원문에 없으면 medium 강등, 사유 `EVIDENCE_NOT_FOUND` | High | Pending |
| FR-04 | 업종 언급: 인용 문장에 피해 업종명 또는 별칭이 하나도 없으면 medium 강등, 사유 `SECTOR_NOT_IN_EVIDENCE`. 일부만 나오면 처리 방식은 Design O1 | High | Pending |
| FR-05 | 강등 이벤트는 브리프에 남긴다(화면·요약 유지). `RiskEvent` 에 `raw_severity`·`downgrade`(사유 코드)·`evidence` 저장 | High | Pending |
| FR-06 | `market_brief` 지침에 high 기준·거시 이벤트 상한·악재만 기재·인용 필수 문장 추가. `prompt_chars` 기대값 갱신 | High | Pending |
| FR-07 | 검색 원문을 `ma_market_brief.research_text` 에 저장 (V109, NULL 허용, 기존 행 NULL) | Medium | Pending |
| FR-08 | `gate.macro.legacy` 에 기존 규칙(원래 심각도 기준) value·codes 기록. 판정·진입에는 새 규칙만 쓴다 | High | Pending |
| FR-09 | 브리프 응답에 `downgraded` 집계와 이벤트별 강등 필드 추가, 프론트 타입 동기화, 카드에 강등 표시 | Medium | Pending |
| FR-10 | 저장된 브리프(원문 있는 것)에 새 규칙을 다시 적용해 이벤트·보정 변화를 출력하는 점검 스크립트 | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 재현성 | 같은 LLM 출력·원문이면 강등 결과가 항상 같다 (순수 함수) | 도메인 단위 테스트 |
| 지연 | 브리프 단계 시간 증가 1초 이내 (문자열 대조만 추가) | 장중 회차 브리프 단계 시간 (기준 32.8초) |
| 비용 | 출력 토큰 증가로 브리프 비용 +20% 이내 (기준 $0.060) | ma_market_brief.cost_usd |
| 저장 | research_text 최대 12,000자(한글 약 36KB) — TEXT (Design §3.4) | 실측 길이 확인 |
| 호환 | 기존 브리프 행(evidence·raw_severity 없음)을 오류 없이 복원 | 저장소 테스트 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1 표본 3건(브리프 id 1~3 의 이벤트)을 픽스처로 한 단위 테스트에서 기준금리 인상 high 2건이 `TOO_MANY_SECTORS` 로 강등되고, RISK_HIGH 가 걸리는 이벤트가 4건 → 1건 이하
- [ ] SC-2 인용이 원문에 있고 업종명이 들어간 high 이벤트(단일 업종)는 강등되지 않는다 (정당한 high 유지 테스트)
- [ ] SC-3 평일 장중 3회차에서 매수 판단 `gate.macro` 에 `legacy` 기록 100%, 기존·새 규칙 value 가 다른 판단 건수 집계
- [ ] SC-4 같은 3회차에서 research 가 OK 인 브리프의 `research_text` 저장 100%
- [ ] SC-5 shadow 모드에서 진입 결정 변화 0 (`actual_pass` 불변)
- [ ] SC-6 브리프 카드에 강등 이벤트가 "high→medium" 과 사유로 표시됨 (화면 확인)
- [ ] SC-7 백엔드·프론트 회귀 — master 상시 실패 목록 외 새 실패 0, `prompt_chars` 기대값 일치

### 4.2 Quality Criteria

- [ ] 도메인 규칙은 TDD (Red → Green), 새 분기마다 테스트
- [ ] 프론트 수정 파일 lint 새 오류 0
- [ ] 지침 문장은 prism-insight 문장·수치를 옮기지 않고 새로 쓴다 (AGPL)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 인용 대조가 엄격해 정당한 high 까지 모두 강등 → 리스크 감점이 사실상 꺼짐 | Medium | Medium | 공백·따옴표·말줄임 정규화, 강등 사유별 집계를 shadow 로 보고 별칭·정규화 보정. 강등돼도 이벤트는 남음 |
| LLM 이 원문을 조금 바꿔 인용 (요약·번역) — 영문 원문을 한국어로 옮김 | Medium | High | 지침에 "원문 그대로" 명시, 영문 원문은 영문 그대로 인용 허용. 별칭 표에 영문 업종어(bank, semiconductor 등) 포함 여부는 Design 에서 결정 |
| 별칭이 넓어 오탐 ("금융" ↔ "금융당국") | Medium | Medium | 별칭은 업종 실체어만, 정책 기관어는 제외 목록. 테스트로 고정 |
| 지침 변경으로 `prompt_chars` 테스트·병렬 갈래(2: 매도 공시)와 충돌 | Low | Medium | §4.1 규칙: 지침 갈래는 하나씩 머지, 다음 갈래 rebase 후 기대값 재조정 |
| V109 번호 충돌 | Medium | Low | 이 갈래가 **V109 예약**. 병렬 갈래 2·5 는 마이그레이션 계획이 생기면 V110 이후 사용 |
| 원문 저장으로 DB 크기 증가 | Low | Low | 회차당 1행, 하루 3~4행. 보관 정책은 범위 밖 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `RiskEvent`, `BriefFilterPolicy`, `_risk_codes`, `MacroAdjustmentPolicy` | Domain | high 검증·강등, 원래 심각도 기준 legacy 계산 |
| `BriefEventModel` | LLM 출력 스키마 | `evidence` 필드 추가 |
| `market_brief` 지침 (`default_prompts.py`) | Prompt | high 기준·악재만·인용 필수 |
| `ma_market_brief` | DB (V109) | `research_text TEXT NULL` |
| `ma_market_brief.risk_events` JSON | DB JSON | 이벤트에 `raw_severity`·`downgrade`·`evidence` 키 추가 (컬럼 변경 없음) |
| `ma_market_brief.dropped` JSON 또는 새 키 | DB JSON | `downgraded` 사유별 건수 |
| `ma_decision.gate.macro` JSON | DB JSON | `legacy` 키 추가 |
| 브리프 응답 스키마 / `BriefRiskEvent` (프론트) | API / Type | 강등 필드 추가 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `BriefFilterPolicy.filter` | READ | `application/market_analysis/macro_brief.py` `_brief()` | 원문 전달은 이미 함 — 반환에 강등 집계 추가 |
| `RiskEvent.to_dict` / 복원 | CREATE/READ | `infrastructure/market_analysis/brief_repository.py` | 새 키 저장, 없는 키는 기본값 복원 |
| `MacroAdjustmentPolicy.decide` | READ | `application/market_analysis/judgement.py` `_macro_adjustment`·`_macro_gate` | legacy 추가 계산·기록 |
| `brief.risk_events` | READ | `round_runner.py` (이벤트 수 로그), `brief_view` (응답) | 개수 의미 불변, 응답 필드 추가 |
| `BriefModel` | READ | `verdict_parser.parse_brief` | 선택 필드라 기존 출력 호환 |
| `market_brief` 지침 | READ | 기본 에이전트 생성·지침 초기화, `test_default_prompts.py` | 기대 길이 갱신, 로컬 DB 지침 초기화 필요 |
| `BriefRiskEvent` | READ | `idt_front/.../MarketBriefCard.tsx`, `marketAnalysisMocks.ts`, `macroBrief.test.tsx` | 선택 필드 추가 — 기존 표시 불변 |

### 6.3 Verification

- [ ] 기존 브리프 행 3건 복원·화면 표시 정상
- [ ] 판단 기록 화면(관심종목 판단 근거 보정 행)이 `legacy` 키가 있어도 정상 표시
- [ ] 지침 초기화 후 `prompt_chars` 응답값이 코드 기대값과 일치

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise 계층 구조(domain / application / infrastructure / interfaces) 유지. 규칙은 도메인 순수 함수에 둔다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| high 검증 위치 | 필터 단계 / 보정 단계 | 필터 단계 (`BriefFilterPolicy`) | 강등 결과가 저장·화면·보정에 똑같이 쓰인다. 보정 단계는 legacy 계산용으로 `raw_severity` 만 본다 |
| 미통과 처리 | 강등 / 버림 / 업종 축소 | medium 강등 + 사유 기록 (사용자 결정) | 화면에서 사건은 보이고 감점만 빠진다 |
| 효과 확인 | 전후 기록 / 교체만 | `gate.macro.legacy` 전후 기록 (사용자 결정) | 장중 표본으로 바뀐 판단 건수를 센다 |
| 원문 저장 | 저장 / ai_run 에서 찾기 | V109 `research_text` (사용자 결정) | 지난 브리프로 규칙 재검증 |
| 상한 K·별칭 | 운영자 설정 / 코드 상수 | 코드 상수 | 표본이 적어 설정으로 열기 이르다. 설정화는 shadow 결과 후 |

### 7.3 Design 에서 정할 것

- **O1** 인용에 피해 업종 일부만 나올 때: (a) 이벤트 high 유지 + −1 은 나온 업종에만(`confirmed_sectors`) (b) 하나라도 빠지면 강등. 권장 (a)
- **O2** 별칭 표 범위 — 한국어 업종어만 / 영문 포함
- **O3** 인용 정규화 범위 — 공백·따옴표·말줄임표, 부분 인용 최소 길이(예: 15자)
- **O4** `downgraded` 를 `dropped` JSON 안에 둘지 별도 키로 둘지
- **O5** 점검 스크립트 위치(`idt/scripts/` 커밋 / scratchpad)와 기존 브리프 1~3 원문을 ai_run 에서 찾을 수 있는지

---

## 8. Convention Prerequisites

- 백엔드 규칙: `idt/CLAUDE.md`, `idt/docs/rules/` — TDD, 도메인 순수성, 구조화 출력은 `INTERNAL_LLM_TAG` 유지
- 마이그레이션: Flyway `V109__ma_market_brief_research_text.sql` (로컬은 SQL 직접 실행, 배포 시 V108 다음)
- API 계약: 백엔드 스키마 변경 시 `idt_front/src/types/marketAnalysis.ts` 동기화 (`/api-contract-sync`)
- 프론트: 런타임 상수는 `src/types/*.ts` (`as const`), prettier 전체 실행 금지
- 환경 변수 추가 없음

### 8.1 병렬 작업 규칙 (비교 문서 §4.1)

- worktree `wt/macro-brief-high-scope` 에서 작업
- **V109 는 이 갈래가 사용** — 갈래 2(매도 공시)·5(넓은 업종명)가 마이그레이션을 쓰면 V110 이후
- 지침 변경 갈래라 머지 순서를 조율하고, 나중 머지 쪽이 rebase 후 `prompt_chars` 기대값을 맞춘다
- 장중 실측은 한 번에 한 갈래만

---

## 9. Next Steps

1. [ ] `/pdca design macro-brief-high-scope` — O1~O5 결정, 모듈 나눔
2. [ ] worktree 생성 후 `/pdca do` (도메인 규칙 → 스키마·지침 → 저장 → 기록 → 화면)
3. [ ] 평일 장중 3회차 실측 → `/pdca analyze`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — 사용자 결정(인용 대조·업종 수 상한·지침 강화, medium 강등, 전후 기록, V109 원문 저장) 반영 | 배상규 |
| 0.2 | 2026-12-01 | research_text 를 TEXT 로 정정 (Design §3.4, analysis G-7) | 배상규 |
