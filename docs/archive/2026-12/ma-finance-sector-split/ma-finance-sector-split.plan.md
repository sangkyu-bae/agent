# ma-finance-sector-split Planning Document

> **Summary**: KIS 종목 마스터에서 업종이 '금융' 대분류로만 잡힌 종목(201개)을 DART 업종코드(KSIC)와 DART 회사명으로 다시 나눈다 — 사업 지주사는 '지주회사', 스팩은 '스팩', 증권·보험은 KIS 업종명 '증권'·'보험', 나머지 실제 금융사는 '금융' 그대로. 섹터 한도에 바로 적용하고, 이미 '금융'으로 저장된 보유 포지션은 배포 때 한 번 보정한다.
>
> **Project**: sangplusbot (idt)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4.2 후보 C (sector-broad-overlap #172 이월)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | KIS 가 업종을 '금융' 대분류로만 준 종목 201개(코스피 96·코스닥 105)는 대부분 금융사가 아니다 — 사업 지주사 약 95개(우선주 포함), 스팩 70개. 모두 같은 '금융'으로 세어져 LG 보유가 기업은행 진입을, 지주사끼리도 서로 섹터 한도로 막는다. |
| **Solution** | '금융' 대분류 종목만 DART `find_corp` 업종코드와 회사명으로 다시 분류한다. 스팩(이름) → '스팩', KSIC 64992 등 지주 → '지주회사', 증권업 → '증권', 보험·보험대리 → '보험', 나머지(은행·카드·창투·핀테크·신탁) → '금융'. 우선주는 보통주 코드로 조회한다. |
| **Function/UX Effect** | 섹터 한도·분포·판단 기록에 새 업종명이 쓰인다. 지주사는 지주사끼리만, 실제 금융사는 금융사끼리만 한도에 세어진다. 판단 기록에 원래 KIS 업종과 보충 근거(KSIC·이름 규칙)가 남는다. |
| **Core Value** | 섹터 한도가 업종을 잘못 묶어 엉뚱한 진입을 막던 문제를 고친다. 추가 비용은 '금융' 대분류 후보에 대한 DART 조회뿐이다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | '금융' 대분류만 있는 종목 201개 중 실제 금융사는 약 30개뿐이라, 섹터 한도가 지주사·스팩·은행을 한 업종으로 묶어 엉뚱한 진입을 막는다 |
| **WHO** | 시장 분석 운영자(P2) — 섹터 한도·분포를 보고 진입을 관리하는 사람 |
| **RISK** | ① KSIC 만으로 지주사를 다 못 잡음(효성·HDC 는 649·64999) ② 우선주는 DART 에서 회사를 못 찾음 ③ 새 업종명은 업종 지수·브리프 허용 목록에 없어 강도 보정·리스크 보정을 못 받음 ④ 이미 '금융'으로 저장된 보유 포지션과 새 분류가 어긋남 |
| **SUCCESS** | 201개 재현에서 지주회사·스팩·증권·보험·금융 분포가 수기 확인과 일치, 지주사 보유가 은행 후보를 막지 않음, DART 실패 시 '금융' 유지, 보정 스크립트 dry-run·적용 |
| **SCOPE** | domain 분류 규칙 → 섹터 확정(SectorResolver)에 DART 재분류 → 판단 기록 근거 → 보유 포지션 일회성 보정 스크립트 → 재현·실회차 |

---

## 1. Overview

### 1.1 Purpose

'금융' 대분류만 있는 종목의 업종을 실제 성격에 맞게 다시 나눠, 섹터 한도가 엉뚱한 종목끼리 묶지 않게 한다.

### 1.2 Background

- 섹터는 KIS 종목 마스터 지수업종(중분류 → 대분류)으로 정하고, 마스터가 비운 종목만 DART KSIC 앞 2자리로 보충한다(`application/market_analysis/sectors.py`, `domain/market_analysis/sector.py`). KSIC 64~66 은 모두 '금융'으로 보충된다.
- sector-broad-overlap(#172)에서 '금융' 대분류 종목 대부분이 지주사·스팩이라는 것을 확인하고, '금융'을 증권·보험과 겹치는 넓은 업종에서 뺐다. 이번은 그때 이월한 세분화다.
- KIS `get_sector_info` 는 중분류가 없으면 `level: "large"` 와 대분류 이름을 준다.

### 1.3 실측 (2026-12-05, scratchpad `fin/fin_probe.py` — KIS 마스터 + DART MCP `find_corp`)

'금융' 대분류(코스피 0021·코스닥 1014)이고 중분류가 없는 주식(그룹 ST) **201개**(코스피 96·코스닥 105).

| 실제 성격 | 수(대략) | 예 | KSIC |
|---|:-:|---|---|
| 사업 지주사 | 75 + 우선주 20 | LG·SK·CJ·롯데지주·코오롱·효성·HDC·오리온홀딩스·동아제약(분할 지주 구조) | 64992 65개, 일부 649·64999. 우선주는 DART `CORP_NOT_FOUND` |
| 스팩 | 70 | KB제32호스팩·미래에셋비전스팩·교보18호스팩·에스케이증권제14호기업인수목적 | 66199·661·649·6619 등 흩어짐 — **이름으로만 구분** |
| 창투·VC | ~13 | DSC인베스트·SBI인베스트·아주IB·미래에셋벤처·스틱 | 64209·649·6491·64201·64991 |
| 은행·저축은행 | 5 | 기업은행·카카오뱅크·케이뱅크·제주은행·푸른저축은행 | 64121·64132 |
| 카드·캐피탈 | 3 | 삼성카드·한국캐피탈·메이슨캐피탈 | 64913·64911 |
| 결제·핀테크 | ~5 | 카카오페이·NHN KCP·헥토파이낸셜·글로벌텍스프리·한패스 | 661·66199·64999 |
| 증권 | 2 | LS증권·코리아에셋투자증권 | 66121 |
| 보험대리·신탁 | 4 | 에이플러스에셋·인카금융서비스 / 한국토지신탁·한국자산신탁 | 66202 / 642 |

### 1.4 Related Documents

- 비교 문서 §4.2: `docs/research/prism-insight-comparison.md`
- 넓은 업종명 겹침: `docs/archive/2026-12/sector-broad-overlap/` (analysis I-1)

---

## 2. Scope

### 2.1 In Scope

- [ ] domain 분류 규칙: '금융' 대분류 → 지주회사·스팩·증권·보험·금융 (입력: KSIC·DART 회사명)
- [ ] SectorResolver: KIS `level=large`·이름 '금융' 종목에 DART `find_corp` 재분류(우선주는 보통주 코드), DART 보충(KSIC 64~66) 종목에도 같은 규칙
- [ ] 판단 기록·섹터 정보에 원래 업종과 보충 근거(KSIC·규칙)
- [ ] 보유 포지션 일회성 보정 스크립트(열린 포지션 중 업종 '금융' → 새 규칙, dry-run 기본)
- [ ] 201개 재현·수기 대조, 실회차 1회

### 2.2 Out of Scope

- 스팩을 분석 후보에서 빼는 것(후보 스캔 변경) — 별도 사이클
- 은행·창투·핀테크 등 새 업종명 추가(사용자 결정: KIS 업종명 유지)
- 새 업종명의 업종 지수·브리프 허용 업종명 추가
- '금융' 외 대분류(제조 등) 재분류, KIS MCP 변경

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 재분류 대상: KIS 업종이 '금융'이고 level 이 대분류(`large`)인 종목, 그리고 DART 보충으로 '금융'이 된 종목. 그 밖의 업종은 바꾸지 않는다 | High | Pending |
| FR-02 | 스팩: DART 회사명에 '스팩' 또는 '기업인수목적'이 있으면 '스팩' (KSIC 보다 먼저) | High | Pending |
| FR-03 | 지주회사: KSIC 64992 → '지주회사'. KSIC 64992 가 아닌 지주(649·64999 의 효성·HDC·동국홀딩스 등)를 잡는 보조 규칙은 Design 에서 실측으로 정한다(이름 '홀딩스'·'지주' 등) | High | Pending |
| FR-04 | 증권: KSIC 증권 중개·발행(6612x) → '증권'. 보험: KSIC 65·보험 관련 서비스(662x) → '보험'. 그 밖의 KSIC 64~66 → '금융' | High | Pending |
| FR-05 | 우선주: DART 가 회사를 못 찾으면(`CORP_NOT_FOUND`) 보통주 코드로 한 번 더 조회 | Medium | Pending |
| FR-06 | DART 조회 실패·KSIC 없음 → '금융' 유지(지금과 같음), 회차는 계속 | High | Pending |
| FR-07 | 판단 기록(`gate.sector`)과 섹터 정보에 원래 KIS 업종·재분류 근거(KSIC·이름 규칙)를 남긴다 | Medium | Pending |
| FR-08 | 새 업종명('지주회사'·'스팩')은 업종 지수 코드가 없다 — 업종 지수 사실·브리프 강도는 '순위 없음'으로 처리(지금 지수 없는 업종과 같음) | Medium | Pending |
| FR-09 | 보정 스크립트: 열린 포지션 중 업종 '금융'을 새 규칙으로 다시 분류. 기본 dry-run(바뀔 목록만 출력), `--apply` 일 때만 저장. 재실행해도 결과 같음 | High | Pending |
| FR-10 | 섹터 한도·근거 화면은 업종명을 그대로 쓴다. 단 보유 분포(`sector_distribution`)는 KIS 업종명 목록에 없는 이름을 '미확인'으로 묶으므로 새 이름을 목록에 더한다 (Design 정정) | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 추가 호출은 '금융' 대분류 후보의 DART `find_corp` 뿐(회차 후보 중 일부) | 로그·테스트 |
| 결정성 | 같은 KSIC·이름이면 같은 업종 | 단위 테스트 |
| 호환 | '금융' 외 업종 종목의 섹터는 그대로 | 테스트 |

---

## 4. Success Criteria

| ID | Criteria | 확인 |
|----|----------|------|
| SC-1 | 분류 규칙 단위 테스트(스팩 이름 우선·64992·보조 지주 규칙·증권·보험·그 외 금융·KSIC 없음) | pytest |
| SC-2 | 201개 코드 경로 재현: 분포 표 + 10종목 수기 대조 불일치 0 | 재현 스크립트 |
| SC-3 | 섹터 한도: LG(지주회사) 보유 + 기업은행 후보 → 한도 미적용, LG 보유 + SK 후보 → 같은 업종으로 셈 | 테스트 |
| SC-4 | DART 실패·우선주 처리, '금융' 외 업종 불변 | 테스트 |
| SC-5 | 보정 스크립트 dry-run·`--apply` (로컬 열린 포지션 0건 — 테스트 DB 로 확인) | 테스트 + 로컬 실행 |
| SC-6 | 실회차 1회 — 판단 기록 섹터·근거 | 실회차(평일) |
| SC-7 | 회귀 없음 | pytest |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| KSIC 만으로 지주사를 다 못 잡음 | 중 | 높음 | 보조 규칙(이름)을 Design 실측으로 정하고, 남는 것은 '금융' — 지금보다 나빠지지 않음 |
| 이름 규칙 오탐(예: '지주'가 들어간 금융사) | 중 | 낮음 | 201개 전수 재현으로 오탐 확인 |
| 새 업종명은 브리프 강도·리스크 보정 대상이 아님 | 낮음 | 높음 | 지금도 '금융' 대분류 지수는 지주사 성격과 맞지 않음. 범위 밖으로 기록 |
| 보정 스크립트가 운영 데이터를 잘못 바꿈 | 높음 | 낮음 | 기본 dry-run, 열린 포지션·업종 '금융'만, 바뀔 목록을 먼저 출력 |
| 회차 시간 증가 | 낮음 | 중 | '금융' 대분류 후보만 DART 조회(동시 실행) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `sector.py` | domain | 금융 재분류 규칙·새 업종명 상수 |
| `sectors.py` | application | '금융' 대분류 종목 DART 재분류 |
| `ma_decision.gate.sector` | JSON | 재분류 근거 키 |
| 보정 스크립트 | scripts | 신규, 일회성 |
| DB 스키마 | — | 변경 없음(업종은 문자열) |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `SectorInfo.name` | 섹터 한도·분포 | `SectorConcentrationPolicy`, `overlapping_holdings` | 새 이름으로 셈 |
| 업종 지수 코드 | 업종 지수 사실·브리프 강도 | `sector_index_code`, `macro_brief._strength_codes` | 새 이름은 코드 없음 → 순위 없음 |
| `KIS_SECTOR_NAMES` | 브리프 허용 업종명 | `macro_brief` | 새 이름 없음 → 리스크 보정 대상 아님 |
| 보유 포지션 업종 | 섹터 한도 | `judgement`·`entry_diagnostics` | 보정 스크립트로 맞춤 |

---

## 7. Architecture Considerations

- 분류 규칙은 domain 순수 함수(입력: KSIC·DART 회사명), 조회는 application `SectorResolver`, 보정 스크립트는 같은 규칙·조회를 재사용.
- 마이그레이션·모드 없음(바로 적용, 분류 오류 수정).

## 8. Convention Prerequisites

- Thin DDD·TDD, 함수 40줄, 설정값 하드코딩 금지(규칙 표는 domain 상수 — 업종 분류 기준이며 운영 설정이 아님), 보정 스크립트는 dry-run 기본.

## 9. Next Steps

1. [ ] Design — 보조 지주 규칙(이름) 실측, 증권·보험 KSIC 범위 확정, 우선주 보통주 코드 규칙
2. [ ] Do → Check → Report

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.3 | 2026-12-06 | Check 반영 — 본문의 '종목 이름'을 DART 회사명으로 정정 | 배상규 |
| 0.2 | 2026-12-06 | Design 반영 — 판별은 DART 회사명, 금융지주는 금융, FR-10 정정 | 배상규 |
| 0.1 | 2026-12-05 | Initial draft (실측 201개, 결정: 지주회사·스팩 새 업종, 증권·보험 KIS 이름, 나머지 금융, 바로 적용, 보유 포지션 배포 때 일회성 보정) | 배상규 |
