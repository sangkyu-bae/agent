# sector-broad-overlap Planning Document

> **Summary**: 섹터 한도가 넓은 업종명("제조"·"금융")을 그 하위 업종과 겹친 것으로 세게 한다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 5 (§4.1 단계 1, 1·2와 병렬)

---

## Executive Summary

| 관점 | 내용 |
|------|------|
| **Problem** | KIS 종목 마스터에 중분류가 없으면 대분류 이름("제조"·"금융")이 섹터가 된다. 섹터 한도는 업종명이 정확히 같을 때만 세므로, "제조" 종목은 "전기·전자"·"화학" 보유분과 따로 세어져 한도를 피한다 |
| **Solution** | 넓은 이름 ↔ 하위 업종 겹침 표를 도메인(`sector.py`)에 두고, 한도 판정·매수 참고 자료의 보유 줄·gate 기록이 같은 겹침 계산 함수를 쓴다. 양방향으로 세고 바로 적용한다 |
| **Function/UX Effect** | 넓은 이름 종목이 들어올 때 한도가 실제 업종 노출을 반영한다. gate 기록에 어느 보유 업종과 겹쳤는지 남아 운영자가 미진입 사유를 확인할 수 있다 |
| **Core Value** | 섹터 집중 한도가 업종 분류의 깊이(대분류/중분류)에 따라 새지 않는다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 대분류 이름으로 들어온 종목이 하위 업종 보유분과 따로 세어져 섹터 집중 한도를 피한다 |
| **WHO** | 시장 분석 운영자(P2) — 회차 결과·미진입 사유를 보는 사람 |
| **RISK** | 겹침 표가 실제 KIS 업종 계층과 다르면 엉뚱한 종목이 막힌다. 양방향 계산이라 "제조" 후보는 제조 계열 보유가 3개만 있어도 막힌다 |
| **SUCCESS** | 넓은 이름 후보·하위 업종 후보 양쪽에서 겹침 수가 한도·비율·보유 줄·gate 기록에 같게 반영되고, 정확 일치만 있는 기존 경우는 결과가 그대로다 |
| **SCOPE** | 도메인 겹침 표·계산 함수 → 한도 정책 → 참고 자료 보유 줄·gate 기록. 마이그레이션·설정·프론트 변경 없음 |

---

## 1. Overview

### 1.1 Purpose

섹터 집중 한도(같은 섹터 최대 N종목, 보유 M종목부터 한 섹터 X% 이하)가 넓은 업종명을 하위 업종과 겹친 것으로 보게 한다.

### 1.2 Background

- KIS MCP `get_sector_info` 는 종목 마스터의 지수업종 중분류를 먼저 쓰고, 중분류가 비어 있으면 대분류를 쓴다(`agent_mcp/mcp-kis-server/src/mcp_kis_server/application/sectors.py:59`, `level="mid"|"large"`).
- 대분류 이름 가운데 "제조"(코스피 0027 · 코스닥 1009)와 "금융"(코스피 0021 · 코스닥 1014)은 다른 업종명의 상위 개념이다. DART 보충 표도 KSIC 64~66을 "금융"으로 바꾼다(`idt/src/domain/market_analysis/sector.py:41`).
- `SectorConcentrationPolicy.check` 는 `name == sector.name` 으로만 센다(`sector.py:146`). 같은 방식의 계산이 두 곳 더 있다.
  - 매수 참고 자료 보유 줄 `_holding_line` (`idt/src/application/market_analysis/criteria_block.py:182`)
  - gate 기록 `held_same` (`idt/src/application/market_analysis/judgement.py:166`)
- 포지션(`ma_position.sector`)에는 업종명만 저장되고 level 은 없다. 겹침 판정은 이름으로 한다.
- prism-insight 는 넓은 이름을 coarse 로 표시하고 겹침을 보수적으로 계산한다. 구조만 참고하고 표·문장은 새로 정한다(AGPL).
- 로컬 실측(2026-11-26~11-30, `ma_decision` 57건): "금융" 1건, "제조" 0건.
- KIS 종목 마스터 실측(2026-11-30, Design §0): 대분류만 있는 종목이 "금융" 코스피 100·코스닥 104, "제조" 코스피 8. 로컬 표본보다 잠재 빈도가 높다.

### 1.3 Related Documents

- 비교 문서: `docs/research/prism-insight-comparison.md` §4 후보 5, §4.1
- 섹터 확정 설계(이전 사이클): `docs/archive/2026-11/ma-judgement-criteria/` (§3.1, §3.4, §5.3)
- 시장 브리프(집계 지수 '제조' 순위 제외): `docs/archive/2026-11/macro-sector-brief/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 넓은 이름 → 하위 업종 겹침 표 (`sector.py`, 도메인 상수)
  - "제조" ⊃ 음식료·담배, 섬유·의류, 종이·목재, 화학, 제약, 비금속, 금속, 기계·장비, 전기·전자, 의료·정밀기기, 운송장비·부품, 기타제조, 출판·매체복제
  - ~~"금융" ⊃ 증권, 보험~~ — Check I-1 에서 제외(2026-11-30): "금융" 대분류만 있는 종목은 대부분 사업 지주사·스팩이다
  - 하위 목록은 KIS 종목 마스터 (대분류, 중분류) 쌍으로 확인함(Design §0, 2026-11-30)
- [ ] 겹침 판정·계산 함수 1개 (`sectors_overlap(a, b)`, 보유 목록에서 겹치는 종목 수와 업종별 내역)
- [ ] `SectorConcentrationPolicy.check` 가 겹침 수로 한도·비율을 판정
- [ ] `sector_check` gate 기록의 `held_same` 을 겹침 수로 바꾸고, 겹친 보유 업종 내역(`overlap`)을 추가
- [ ] `_holding_line` 이 같은 함수로 센다. 넓은 이름이 끼면 겹친 업종을 함께 표시
- [ ] 단위 테스트 (도메인 정책·참고 자료·gate 기록)

### 2.2 Out of Scope

- KIS 대분류 종목을 DART KSIC 로 중분류까지 다시 찾는 세분화 — 사용자 결정(2026-11-30)으로 제외, 후속 후보
- 시장 브리프 업종 강도 보정(넓은 이름 종목은 ±1 을 받지 못함) — 세분화와 함께 다룬다
- `sector_distribution`(보유 분포 화면) — 표시용이라 이름을 그대로 둔다
- off/shadow/live 설정, 마이그레이션, 프론트 변경
- 사유 코드 형식 변경 — `SECTOR_LIMIT(...)`·`SECTOR_RATIO(...)` 접두는 프론트 라벨(`idt_front/src/types/marketAnalysis.ts:586`)이 쓰므로 유지

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 두 업종명은 같거나, 한쪽이 넓은 이름이고 다른 쪽이 그 하위 업종이면 겹친다. 하위 업종끼리, 서로 다른 넓은 이름끼리는 겹치지 않는다 | High | Pending |
| FR-02 | 양방향: 후보가 넓은 이름이면 같은 넓은 이름과 하위 업종 보유분을 모두 세고, 후보가 하위 업종이면 같은 업종과 그 상위 넓은 이름 보유분을 센다 | High | Pending |
| FR-03 | `SECTOR_LIMIT` 은 겹침 수 ≥ `max_same_sector` 일 때, `SECTOR_RATIO` 는 (겹침 수+1)/(보유+1) > `max_sector_ratio` 일 때 낸다. 사유 문자열 형식은 지금과 같다 | High | Pending |
| FR-04 | gate 기록 `sector` 에 `held_same`(겹침 수)과 `overlap`(겹친 보유 업종명 → 종목 수)을 남긴다 | High | Pending |
| FR-05 | 매수 참고 자료 보유 줄은 gate 와 같은 수를 보인다. 넓은 이름이 낄 때는 겹친 업종을 괄호로 표시한다 | Medium | Pending |
| FR-06 | 섹터를 모르면(`name is None`) 지금처럼 막지 않고 `SECTOR_UNKNOWN` 만 남긴다. 표준 업종명이 아닌 이전 버전 포지션 섹터는 정확 일치로만 센다 | High | Pending |
| FR-07 | 겹침 표의 모든 이름은 `KIS_SECTOR_NAMES` 에 있다(테스트로 고정) | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 일관성 | 한도·참고 자료·gate 기록이 같은 함수로 센다 — 같은 개수 계산이 다른 곳에 남지 않는다 | grep `== sector.name`·`n == known.name` 0건 |
| 레이어 | 겹침 표·계산은 domain, 호출은 application | verify-architecture |
| 성능 | 외부 호출 추가 없음 | 코드 리뷰 |
| 코딩 규칙 | 함수 40줄·중첩 2단계 이하 | 코드 리뷰 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 보유 [전기·전자, 화학, 제약] + 후보 "제조" → `SECTOR_LIMIT(제조 3>=3)`
- [ ] SC-2: 보유 [제조, 전기·전자, 화학] + 후보 "전기·전자" → 겹침 2(제조·전기·전자), 화학은 세지 않음, 한도 통과
- [ ] SC-3: 비율 판정이 겹침 수를 쓴다 — 보유 4종목 [화학, 제약, 유통, 건설] + 후보 "제조" → `SECTOR_RATIO(제조 0.60>0.30)` (Check I-1 로 금융 예시에서 바꿈)
- [ ] SC-4: 정확 일치만 있는 기존 테스트(`tests/domain/market_analysis/test_sector_policy.py` 17건 포함)가 그대로 통과
- [ ] SC-5: gate 기록 `held_same`·`overlap` 과 참고 자료 보유 줄의 수가 같은 입력에서 일치
- [ ] SC-6: 섹터 미확인·표준 밖 업종명 동작 불변
- [ ] SC-7: 겹침 표 이름 ⊂ `KIS_SECTOR_NAMES`
- [ ] 관련 테스트 통과, master 상시 실패 목록 외 새 실패 없음

### 4.2 Quality Criteria

- [ ] TDD: 테스트 먼저 작성 → 실패 확인 → 구현
- [ ] ruff 오류 0
- [ ] verify-architecture 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 겹침 표가 실제 KIS 업종 계층과 다름(예: 출판·매체복제·기타제조의 상위) | Medium | Medium | Design 에서 `idxcode.mst` 상위 코드와 대조하고, 근거(파일·날짜)를 표 주석에 남긴다 |
| 양방향 계산으로 "제조" 후보가 쉽게 막힘(제조 계열 3종목 보유 시) | Medium | Low | 사용자 결정으로 수용. gate `overlap` 기록으로 사유를 확인할 수 있게 한다. 빈도가 늘면 세분화(Out of Scope 1번)로 넓은 이름 자체를 줄인다 |
| 참고 자료 문장 변경으로 `test_criteria_block.py` 기대값 깨짐 | Low | High | 같은 커밋에서 기대값을 고친다. 역할별 지침(`default_prompts.py`)은 바꾸지 않으므로 `prompt_chars` 는 영향 없음 |
| 병렬 갈래(1·2)와 충돌 | Low | Low | 고치는 파일이 겹치지 않는다(1: `macro_brief.py`, 2: `positions.py`). worktree 를 따로 쓴다 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `sector.py` 겹침 표·계산 함수 | Domain 상수·함수 | 추가 |
| `SectorConcentrationPolicy.check` | Domain Policy | 개수 계산을 겹침 기준으로 변경 |
| `sector_check` gate 기록 | Application (판단 기록 JSON) | `held_same` 의미 변경(겹침 수), `overlap` 키 추가 |
| `_holding_line` | Application (참고 자료 문장) | 같은 계산 사용, 겹친 업종 표시 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `SectorConcentrationPolicy.check` | 진입 사유 | `judgement.py:163` `sector_check` → 진입 게이트 사유 | 넓은 이름이 낄 때만 결과가 달라짐 |
| 사유 문자열 `SECTOR_LIMIT(...)`·`SECTOR_RATIO(...)` | READ | `idt_front/src/types/marketAnalysis.ts:586` 라벨, `utils/marketAnalysis.test.ts:24` | 형식 유지 — 영향 없음 |
| gate `sector.held_same` | READ | 판단 기록 상세(프론트 표시 여부 Design 에서 확인) | 키 유지, 값 의미만 넓어짐 |
| `_holding_line` | 프롬프트 참고 자료 | `criteria_block.render_criteria` → 매수 판단 | 넓은 이름이 낄 때만 문장 달라짐 |
| `sector_distribution` | 화면 분포 | `queries.py:92` | 변경 없음 |
| 시장 브리프 업종 보정 | 점수 ±1 | `macro_brief.py` (`AGGREGATE_SECTORS`) | 변경 없음 |

### 6.3 Verification

- [ ] 위 소비처 전부 확인
- [ ] 정확 일치 경로 회귀 없음 (기존 테스트)
- [ ] gate 기록을 읽는 프론트 코드가 `overlap` 추가로 깨지지 않음 (추가 키 무시 확인)

---

## 7. Architecture Considerations

### 7.1 Project Level

Thin DDD (idt). 겹침 표·판정은 domain(`sector.py`), 기록·문장 조립은 application.

### 7.2 Key Decisions

| 결정 | 선택 | 근거 |
|------|------|------|
| 접근 | 겹침 표만 (세분화 제외) | 외부 호출 없이 작은 변경. 빈도가 낮다(로컬 57건 중 1건) — 사용자 결정 |
| 방향 | 양방향 | 넓은 이름은 실제 하위 업종을 모르므로 보수적으로 본다 — 사용자 결정 |
| 적용 | 바로 적용 + gate 기록 | 설정 컬럼이 없어 마이그레이션·V 번호 조정이 필요 없다. gate `overlap` 으로 사후 확인 — 사용자 결정 |
| 판정 키 | 업종명 | 포지션에 level 이 없다 |
| 사유 형식 | 기존 유지 | 프론트 라벨이 접두를 쓴다 |

---

## 8. Convention Prerequisites

- TDD (`idt/docs/rules/testing.md`), pytest 는 `uv run python -m pytest`
- worktree: `wt/sector-broad-overlap` (비교 문서 §4.1 병렬 규칙)
- 함수 40줄·중첩 2단계 이하, 하드코딩된 설정값 금지(겹침 표는 업종 분류 사실이라 도메인 상수)

---

## 9. Next Steps

1. [ ] `/pdca design sector-broad-overlap` — `idxcode.mst` 계층 대조, 함수 시그니처·gate JSON 형태·보유 줄 문장 확정
2. [ ] Do (TDD)
3. [ ] Check → Report → 비교 문서 §1 표·§4 후보 5 상태 갱신

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 (접근: 겹침 표만 · 양방향 · 바로 적용) | 배상규 |
| 0.2 | 2026-11-30 | Check I-1 반영 — 금융 겹침 제외, SC-3 예시를 제조로 | 배상규 |
