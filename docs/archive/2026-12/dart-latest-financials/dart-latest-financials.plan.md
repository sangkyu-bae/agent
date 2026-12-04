# dart-latest-financials Planning Document

> **Summary**: 종목 분석의 DART 재무 근거에 최신 정기보고서(분기·반기)를 추가한다. 전년 사업보고서는 그대로 두고, 날짜 규칙으로 고른 최신 보고서의 연초부터 누적 손익을 전년 같은 기간과 비교해 기간을 표시한 블록으로 넣는다. 재무 확인 F1·F3 는 최신 기간 기준으로 판정한다.
>
> **Project**: sangplusbot (idt + agent_mcp/mcp-dart-server)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: Draft
> **출처**: 사용자 질문("2026년 분기보고서에서 이를 확인해야 합니다"가 매번 나옴). `docs/research/prism-insight-comparison.md` §4 후보 6(업종별 F 기준)의 선행 작업

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 종목 분석 근거는 항상 전년 사업보고서만 조회한다(`evidence.py` 의 `year=today.year-1, report="annual"`). 12월이면 11개월 지난 숫자로 재무를 판단하고, 재무 섹션 지침의 "연간 자료 기준임을 밝힌다" 때문에 결과마다 "분기보고서에서 확인해야 합니다"가 붙는다. DART MCP 는 분기·반기 조회를 이미 지원하지만 누적 손익 금액은 넘기지 않는다. |
| **Solution** | 날짜 규칙(제출 기한 기준)으로 최신 정기보고서를 고르고, 비어 있으면 바로 앞 보고서로 한 번 내려간다. 전년 사업보고서와 별도 근거로 조회해 둘 다 넣는다. DART MCP 는 누적 금액·전년 동기 누적 금액을 함께 넘기고, 증감 계산은 손익은 누적 대 전년 동기 누적, 재무상태는 기말 대 전년 말로 기간을 명시한다. |
| **Function/UX Effect** | 재무 섹션과 매수 판단이 최신 분기 실적(예: 2026.1~9월 누적)을 근거로 쓴다. "분기보고서에서 확인해야 합니다" 같은 보류 문장이 사라지고, F1·F3 판정 note 에 기준 기간이 남는다. |
| **Core Value** | 재무 판단의 시점을 시세·지표와 맞춘다. 보고서 선택과 증감 계산을 코드가 정해 LLM 이 기간을 추측하지 않게 하고, 후보 6(업종별 F 기준)이 쓸 재무 입력을 먼저 정리한다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 재무 근거가 최대 1년 가까이 늦어 매번 판단을 보류하는 문장이 붙고, F1·F3 가 지난 실적으로 판정된다 |
| **WHO** | 시장 분석 운영자(P2) — 종목 분석 보고서와 매수 판단 기록을 보고 진입을 검토하는 사람 |
| **RISK** | 분기 손익을 연간 기준(ROE 5% 등)에 그대로 대면 판정이 틀어진다. 누적·3개월·전년 말 비교가 섞이면 증감 해석이 틀린다 |
| **SUCCESS** | 12월 회차에서 3분기보고서가 근거에 들어감 100%(정기보고서 제출 종목), "분기보고서에서 확인" 류 보류 문장 0건, F1·F3 note 에 기간 표기 100%, 종목당 DART 호출 +1(내려가기 시 +2) 이내 |
| **SCOPE** | DART MCP 누적 금액 필드 → 보고서 선택 규칙(domain) → 근거 prefetch·증감 계산 → 재무 섹션·매수 지침 → 장중 회차 실측 |

---

## 1. Overview

### 1.1 Purpose

종목 분석이 공시된 최신 정기보고서의 재무를 근거로 쓰게 한다. 기간이 다른 숫자를 섞지 않도록 보고서 선택, 비교 기준, 증감 계산을 코드가 정한다.

### 1.2 Background

- 근거 prefetch(`idt/src/application/market_analysis/evidence.py:122-128`)가 `get_financials` 를 `{"year": today.year - 1, "report": "annual"}` 로 고정 호출한다.
- 재무 섹션 지침(`default_prompts.py` `SECTION_FINANCIAL`)에 "연간 자료 기준임을 밝힌다"가 있다. 에이전트는 이 숫자가 오래됐다는 것을 알고 "2026년 분기보고서에서 확인해야 합니다"를 덧붙인다.
- 매수 지침의 F1 은 "최근 연간 영업이익이 흑자인가", F3 는 "매출이 전기보다 늘었거나 ROE 가 5% 이상인가"다.
- DART MCP(`agent_mcp/mcp-dart-server`)의 `get_financials` 는 `report` 로 `annual`·`half`·`q1`·`q3` 를 받는다. 게이트웨이(`dart_gateway.py` `_financial_item`)는 `thstrm_amount`·`frmtrm_amount`·`bfefrmtrm_amount` 만 옮긴다.
- OpenDART `fnlttSinglAcnt` 의 분기·반기 응답에서 손익 항목은 `thstrm_amount` 가 해당 분기 3개월, `thstrm_add_amount` 가 연초부터 누적이다. 전년 동기는 `frmtrm_q_amount`(3개월)·`frmtrm_add_amount`(누적)이고, 재무상태 항목의 `frmtrm_amount` 는 전년 말이다. 1분기보고서는 누적 필드가 비어 있을 수 있다. **필드 동작은 Design 단계에서 실호출로 확인한다.**
- 정기보고서 제출 기한(12월 결산 법인): 사업보고서 3월 말, 1분기 5월 15일, 반기 8월 14일, 3분기 11월 14일.

### 1.3 Related Documents

- 비교 문서: `docs/research/prism-insight-comparison.md` §4 후보 6
- 판단 기준 이전 사이클: `docs/archive/2026-11/ma-judgement-criteria/`
- DART MCP 규칙: `agent_mcp/mcp-dart-server/CLAUDE.md`, `idt/docs/rules/tool-and-mcp.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] DART MCP `get_financials` 결과에 누적 금액(`thstrm_add_amount`)과 전년 동기 누적(`frmtrm_add_amount`) 필드 추가 (agent_mcp, 하위 호환)
- [ ] 최신 정기보고서 선택 규칙 (domain, 날짜 → 연도·보고서 종류, 바로 앞 보고서 1단계)
- [ ] prefetch 에 최신 보고서 근거(새 EvidenceKey) 추가. 최신이 전년 사업보고서와 같으면 추가 호출 없음
- [ ] 결과가 비면 바로 앞 보고서로 1회 재조회
- [ ] 증감 계산을 보고서 종류별로 나눔: 손익은 누적 대 전년 동기 누적, 재무상태는 기말 대 전년 말. 블록 제목에 기간 표시
- [ ] 재무 섹션이 최신·연간 두 근거를 받도록 `SECTION_EVIDENCE` 갱신
- [ ] 재무 섹션 지침: "연간 자료 기준" 문장을 "근거마다 기간을 밝힌다"로 교체, 최신 보고서 우선
- [ ] 매수 지침 F1·F3: 최신 보고 기간 기준, note 에 기간 표기. ROE 는 연간 근거로만 판정
- [ ] 장중 회차 실측(3분기보고서 반영, 보류 문장, 호출 수)

### 2.2 Out of Scope

- 12월 결산이 아닌 법인의 보고서 선택 (결산월이 12월이 아니면 지금처럼 전년 사업보고서만. 개선은 이월)
- 최근 4분기 합(TTM) 계산
- 업종별 F 대체 기준(후보 6), 펀더 하드 게이트(후보 7)
- 해당 분기 3개월 금액 표시
- 전체 재무제표(`fnlttSinglAcntAll`) 조회
- 매도 판단 경로 (매도 참고 자료에는 재무가 없다)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | DART MCP 재무 항목에 `current_cumulative_amount`·`previous_cumulative_amount`(가칭)를 추가한다. 값이 없으면 null. 기존 필드·응답은 바꾸지 않는다 | High | Pending |
| FR-02 | 날짜(KST)로 최신 정기보고서를 고른다: 1/1~3/31 → 전년 3분기, 4/1~5/15 → 전년 사업보고서, 5/16~8/14 → 1분기, 8/15~11/14 → 반기, 11/15~12/31 → 3분기. 경계 날짜는 Design 에서 확정 | High | Pending |
| FR-03 | 최신 보고서 결과가 비면(미제출) 바로 앞 보고서로 한 번 내려간다. 내려간 결과가 전년 사업보고서와 같으면 최신 근거는 "연간과 같음"으로 둔다 | High | Pending |
| FR-04 | 최신 보고서가 전년 사업보고서와 같으면 DART 호출을 추가하지 않는다 | Medium | Pending |
| FR-05 | 최신 근거 증감 블록: 손익은 누적 대 전년 동기 누적, 재무상태는 기말 대 전년 말. 블록 제목에 보고서명과 기간(예: "2026 3분기 · 1~9월 누적 vs 2025 1~9월 누적")을 쓴다. 누적 값이 없으면(1분기) 3개월 값을 누적으로 본다 | High | Pending |
| FR-06 | 기존 연간 근거와 증감 블록은 그대로 유지하고, 제목에 "2025 사업보고서 · 연간"을 표시한다 | Medium | Pending |
| FR-07 | 재무 섹션이 최신·연간 근거를 모두 받는다. 지침은 최신 보고서를 우선 쓰고 근거마다 기간을 밝히게 한다 | High | Pending |
| FR-08 | 매수 지침 F1 은 최신 보고 기간 영업이익, F3 는 최신 기간 매출 누적의 전년 동기 대비 또는 연간 ROE 5% 이상. note 에 기간을 적는다 | High | Pending |
| FR-09 | 최신 근거 조회 실패(오류·없음)는 회차를 막지 않는다. 연간 근거만으로 진행하고 "데이터 없음"으로 표시한다 | High | Pending |
| FR-10 | 결산월이 12월이 아닌 종목은 최신 근거를 쓰지 않는다 (Design: 재무상태 기말 날짜가 기대값과 다르면 제외 — `find_corp` 를 기다리지 않음) | Medium | Pending |
| FR-11 | 연간 근거도 비면 한 해 앞 사업보고서로 1회 내려간다 (1~3월 전년 사업보고서 미제출 — 기존 결함, Design 에서 발견) | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호출 수 | 종목당 DART 재무 호출 최대 4회(연간·최신 각 1 + 각 내려가기 1). 둘 다 내려가는 경우는 1~3월·기한 직후 — 실측 후 수치 확정 (Check G-3) | 테스트 + MCP 호출 로그 |
| 지연 | 종목 분석 prefetch 시간 증가 1초 이내 (기존 prefetch 와 동시 실행) | 회차 로그 비교 |
| 근거 길이 | 재무 섹션 근거 블록 `per_item`·`total` 한도 안 | 기존 클리핑 테스트 + 실측 |
| 하위 호환 | DART MCP 응답 필드 추가만. 기존 idt·에이전트가 그대로 동작 | agent_mcp 테스트, idt 회귀 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] FR-01~10 구현, 단위 테스트(TDD) 통과
- [ ] agent_mcp PR 머지 후 DART MCP 재빌드, idt PR 머지
- [ ] 로컬 지침 초기화(재무 섹션·매수) 후 `prompt_chars` 코드 기대값 일치
- [ ] 장중 회차 실측 기록 (보고서 archive §실측)

### 4.2 Quality Criteria

| ID | 기준 | 측정 |
|----|------|------|
| SC-1 | 보고서 선택 규칙이 경계 날짜(3/31, 4/1, 5/15, 5/16, 8/14, 8/15, 11/14, 11/15, 12/31, 1/1)에서 기대값을 낸다 | 단위 테스트 |
| SC-2 | 12월 회차에서 정기보고서를 낸 12월 결산 종목의 근거에 2026 3분기보고서가 들어간다 100% | 회차 근거 확인 |
| SC-3 | 재무 섹션·매수 판단 결과에 "분기보고서에서 확인" 류 보류 문장 0건 | 회차 결과 검색 |
| SC-4 | F1·F3 note 에 기준 기간 표기 100% | 판단 기록 확인 |
| SC-5 | 종목당 DART 재무 호출 ≤ 4 (평시 2~3), prefetch 증가 ≤ 1초 | MCP 호출 로그 + 회차 로그 |
| SC-6 | 증감 계산이 누적 대 전년 동기 누적, 기말 대 전년 말로 나뉘고, 직접 계산과 일치 | 단위 테스트 + 실측 2종목 수기 대조 |
| SC-7 | 기존 테스트 회귀 없음 (master 상시 실패 목록 제외) | `uv run python -m pytest` |

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| DART 누적 필드 동작이 문서와 다름(1분기 빈 값, 반기 누적 = 3개월 등) | High | Medium | Design 에서 실호출 3종목×4보고서로 필드를 확인하고 규칙을 정한다. 빈 값 처리는 FR-05 |
| 분기 누적 순이익으로 ROE 를 계산해 5% 기준에 대면 과소 판정 | High | Medium | ROE 는 연간 근거로만 판정한다고 지침에 명시 (FR-08) |
| 기한 직후 미제출 종목이 많아 내려가기 호출이 늘어남 | Low | Medium | 내려가기 1회 상한, 호출 수 실측(SC-5) |
| 근거 블록이 길어져 다른 근거가 잘림 | Medium | Low | 최신 근거는 계산 블록을 원문보다 앞에 둠(기존 방식), 클리핑 실측 |
| agent_mcp 와 idt 배포 순서 어긋남 | Medium | Low | 누적 필드가 없으면 3개월 값으로 대체(FR-05)해 idt 가 먼저 배포돼도 동작. 배포는 MCP 먼저 |
| F1·F3 판정이 바뀌어 진입 결정이 달라짐 | Medium | Medium | 판정 변화는 의도된 효과. 장중 실측에서 연간 기준 대비 F 결과 차이를 함께 기록 |
| 진행 중인 direct-answer-grounding-policy 갈래와 근거 텍스트 형식 충돌 | Medium | Low | 직답 경로가 `[근거 dart_financials]` 문자열을 쓰는지 Design 에서 확인, 레이블 형식 유지 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `get_financials` 응답 (`FinancialItem`) | MCP 도구 스키마 | 누적 금액 2필드 추가 (agent_mcp) |
| `EvidenceKey` (`domain/market_analysis/report.py`) | Enum | 최신 재무 근거 키 추가 |
| `SECTION_EVIDENCE[SECTION_FINANCIAL]` | 설정 | 최신 근거 추가 |
| `evidence.py` prefetch·`financial_changes`·`_render_financial_changes` | 코드 | 최신 보고서 호출·내려가기·기간별 증감 |
| 보고서 선택 규칙 | 신규 domain | 날짜 → (연도, 보고서) |
| `default_prompts.py` 재무 섹션·매수 지침 | 지침 | 기간 문장, F1·F3 문구 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `get_financials` | READ | idt `evidence.py` prefetch | 필드 추가만 — None |
| `get_financials` | READ | 에이전트 도구 호출(시장 분석 섹션 에이전트, `tool_policy.py` DART 허용) | 필드 추가만 — None |
| `EvidenceKey` | READ | `SECTION_EVIDENCE`, 근거 렌더링, 보고서 저장 | 키 추가 — 저장 형식 확인 필요 |
| `financial_changes` | READ | `evidence.py` 렌더링, `test_evidence.py` | 시그니처 변경 시 테스트 갱신 |
| `[근거 dart_financials]` 텍스트 | READ | 직답 경로(`test_direct_answer_node.py` 픽스처) | Needs verification |
| 재무 섹션·매수 지침 | READ | `test_default_prompts.py` 길이·문구 테스트, 로컬 DB 저장 지침 | 테스트 갱신, 로컬 지침 초기화 |
| F1~F4 파싱 | READ | `verdict_parser.py` | 키·값 불변 — None |

### 6.3 Verification

- [ ] DART MCP 기존 테스트 통과, 새 필드가 null 이어도 직렬화 정상
- [ ] 근거가 저장되는 위치(보고서·판단 기록)에서 새 키가 문제없이 저장됨
- [ ] 직답 경로의 근거 참조가 깨지지 않음

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

기존 idt Thin DDD(domain → application → infrastructure)와 agent_mcp 서버 구조를 따른다. 새 레이어·패키지는 만들지 않는다.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 조회 범위 | 최신+연간 / 최신만 / TTM | **최신+연간** | 연간 근거와 F 판정 흐름을 유지하면서 최신 실적을 더한다. 호출 +1 (사용자 선택) |
| 분기 손익 기준 | 누적 대 전년 동기 누적 / 3개월 / 둘 다 | **누적** | 계절성 영향이 적다. MCP 필드 추가 필요 (사용자 선택) |
| 보고서 선택 | 날짜 규칙+1단계 / 공시 제목 / 최신부터 차례로 | **날짜 규칙+1단계** | 호출 수가 예측 가능하고 규칙을 domain 에서 테스트할 수 있다 (사용자 선택) |
| F1·F3 기준 | 최신 기간 / 연간 유지 / 둘 다 통과 | **최신 기간, 기간 명시** | 판정 시점을 시세와 맞춘다. ROE 는 연간만 (사용자 선택) |
| 증감 계산 위치 | 코드 / LLM | **코드** | 기존 결정(module-10 실측: LLM 증감률 44개 중 4개 오류) 유지 |

### 7.3 Clean Architecture Approach

```
agent_mcp/mcp-dart-server
  domain/models.py           FinancialItem 누적 2필드
  infrastructure/dart_gateway.py  _financial_item 매핑

idt
  domain/market_analysis/
    report.py                EvidenceKey·SECTION_EVIDENCE
    (신규 또는 기존 파일)    정기보고서 선택 규칙 — 날짜 → (연도, 보고서), 앞 단계
  application/market_analysis/
    evidence.py              prefetch·내려가기·기간별 증감 렌더링
    default_prompts.py       재무 섹션·매수 지침
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `idt/CLAUDE.md` 코딩 규칙 (함수 40줄, 중첩 2단계, config 하드코딩 금지, TDD)
- [x] `idt/docs/rules/tool-and-mcp.md` (MCP 도구 변경 시 확인)
- [x] `agent_mcp/mcp-dart-server/CLAUDE.md`
- [x] 구조화 출력은 `INTERNAL_LLM_TAG` 필수 (해당 없음 — 새 LLM 호출 없음)

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 보고서 기한 날짜 | 없음 | domain 상수로 둔다 (설정값 아님 — 법정 기한) | High |
| 근거 블록 기간 표기 | 없음 | "YYYY 보고서명 · 기간" 형식 | Medium |

### 8.3 Environment Variables Needed

없음. DART API 키는 MCP 서버 기존 설정을 쓴다.

---

## 9. Next Steps

1. [ ] `/pdca design dart-latest-financials` — 실호출로 누적 필드 확인, 설계안 3종 비교
2. [ ] worktree 2개: idt `wt/dart-latest-financials`, agent_mcp 쪽 브랜치
3. [ ] 구현 순서: agent_mcp 필드 → domain 규칙 → prefetch·증감 → 지침 → 실측
4. [ ] 배포 순서: DART MCP 재빌드 → 백엔드 → 지침 초기화

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | Initial draft (Checkpoint 1·2 답변 반영) | 배상규 |
| 0.2 | 2026-12-01 | Check 반영 — 호출 수 NFR·SC-5 (G-3) | 배상규 |
