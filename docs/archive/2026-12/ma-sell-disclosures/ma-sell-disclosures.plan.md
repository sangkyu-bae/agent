# ma-sell-disclosures Planning Document

> **Summary**: 보유 종목의 진입 이후 DART 공시를 매도 판단 참고 자료에 넣고, 중대 공시는 코드가 먼저 표시해 모든 매도 기록에 남긴다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 2 (§4.1 단계 1, 1·5와 병렬)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 매도 판단 지침에는 "상장폐지·거래정지 사유 공시면 sell"이라고 적혀 있지만, 매도 에이전트가 받는 참고 자료에는 공시가 없고 도구도 KIS 시세·지표뿐이다. 보유 중 법인 이벤트가 생겨도 판단 근거로 쓸 수 없다 |
| **Solution** | 회차 ② 보유 관리에서 종목마다 DART `list_disclosures` 를 서버가 호출해 진입일 이후(최대 30일) 공시를 고른다. 보고서명 키워드로 코드가 중대 공시를 판별해 `[중대 공시]` 블록을 맨 앞에 두고, 판별 결과는 모든 매도 기록 `gate.disclosures` 에 남긴다 |
| **Function/UX Effect** | 매도 판단 근거에 "무슨 공시가 언제 나왔는지"가 인용된다. 결정론 청산·판단 생략 행에도 공시 사실이 남아 복기·화면에서 확인할 수 있다. 매도 여부는 계속 LLM 이 정하고, 청산 규칙은 바뀌지 않는다 |
| **Core Value** | 놓치면 손실이 큰 법인 이벤트를 매도 판단에 데이터로 연결한다. 진입 수에 영향이 없어 위험이 낮다 |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 매도 지침이 공시를 sell 사유로 예시하는데 매도 에이전트에는 공시 데이터가 없다 — 지침과 입력이 어긋남 |
| **WHO** | 시장 분석 운영자(P2, 에이전트 소유자) — 매도 판단 기록과 복기를 보는 사람 |
| **RISK** | 키워드 판별 오탐·누락(보고서명만으로 판단, 정정 공시·거래소 공시 범위), DART 조회 실패·지연이 보유 관리 단계를 막는 것 |
| **SUCCESS** | 진입 이후 공시가 참고 자료에 들어감, 중대 공시 판별 표 테스트 통과, 모든 매도 기록에 `gate.disclosures`, DART 실패·미설정에도 판단 진행, 실측 ② 단계 지연 증가 작음 |
| **SCOPE** | 백엔드: 도메인 판별 정책 + 보유 관리 조회·주입·기록 + 매도 지침 문장. 프론트: `gate` 타입에 선택 필드 추가만. 자동 청산·매수 쪽 변경 없음 |

---

## 1. Overview

### 1.1 Purpose

보유 종목에 상장폐지·거래정지·공개매수·감사의견 거절 같은 법인 이벤트가 생겼을 때 매도 판단이 그 사실을 근거로 쓸 수 있게 한다.

### 1.2 Background

- prism-insight 의 매도 판단은 법인 이벤트 점검을 손절보다 앞에 두고 공시 블록을 주입한다(비교 문서 §2.2). 우리 쪽은 손절·트레일링·추세 약화는 코드, LLM 은 매수 근거 유효성만 본다(§3).
- 현재 매도 참고 자료(`positions.py` `_context`): 포지션 · 서버 관리 상태 · 현재가 · 지표 · 매수 당시 근거 · 체제 · 원칙. 공시 없음.
- 매도 지침(`default_prompts.py` SELL_JUDGE)은 sell 예시로 "실적 악화 공시, 상장폐지·거래정지 사유 공시"를 든다 → 입력에 없는 것을 근거로 들라는 셈.
- DART 공시 조회는 이미 있다: `list_disclosures(symbol, days)` → `items[{date, title, filer, remark, rcept_no, url}]`, 최신순 최대 100건, 본문·요약 없음. 매수 prefetch 가 30일로 쓴다(`evidence.py` `DISCLOSURE_DAYS`).
- prism-insight 는 AGPL — 키워드 목록·문장은 새로 정한다.

### 1.3 Related Documents

- 비교·결정 기록: `docs/research/prism-insight-comparison.md` (§4 후보 2, §4.1)
- 판단 기준 사이클: `docs/archive/2026-11/ma-judgement-criteria/`
- 시장 브리프 사이클(gate 기록 방식 선례): `docs/archive/2026-11/macro-sector-brief/`

---

## 2. Scope

### 2.1 In Scope

- [ ] 도메인: 공시 제목 → 중대 범주 판별 정책(순수 함수, 범주·키워드 표, 정정 공시 처리)
- [ ] 도메인: 조회 기간 계산(진입일 이후, 최대 30일)과 진입일 이전 항목 제거
- [ ] 보유 관리: 종목마다 DART `list_disclosures` 를 일봉 조회와 동시에 호출
- [ ] 매도 참고 자료에 `[중대 공시]`(있을 때) + `[보유 중 공시 — 진입 이후]` 블록 추가, 건수·길이 상한
- [ ] 조회 상태 구분: 공시 없음 / 조회 실패 / DART 미설정 — 문구와 기록을 다르게
- [ ] 모든 매도 기록(결정론 청산·ROLE_UNMAPPED·판단 실패·파싱 실패·hold/sell/adjust)의 `gate.disclosures` 기록
- [ ] 매도 지침: 공시 블록을 먼저 확인하라는 문장, 제목만 있다는 한계 명시, sell 예시를 입력과 맞춤. `prompt_chars` 기대값 갱신
- [ ] 프론트 `MarketDecision.gate` 타입에 `disclosures?` 선택 필드 추가 (API 계약 동기화)

### 2.2 Out of Scope

- 중대 공시로 코드가 자동 청산하는 것(새 ExitReason) — 이번에는 표시만. 표본을 본 뒤 별도 결정
- 공시 본문 조회·요약(DART 원문 파싱, LLM 요약)
- 매도 에이전트에 DART 도구 부여 — 서버가 호출한다(시장 브리프와 같은 원칙: 호출 횟수를 코드가 보장)
- 매수 쪽 공시 처리 변경(매수는 섹션 prefetch 로 이미 받는다)
- 거래소(KIND) 별도 소스 연동
- 판단 기록 화면에 공시 표시 UI (타입만 추가, 표시는 후속)
- DB 마이그레이션 (gate 는 JSON 컬럼)

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 보유 종목마다 `dart_server_id` 가 있으면 `list_disclosures(symbol, days)` 를 호출한다. `days` = 진입일(KST)부터 오늘까지 경과 일수, 1~30 (DART 시작일 = 서울 오늘 − days 이므로 시작일 = 진입일. Design §3.1). 일봉 조회와 동시에 실행한다 | High | Pending |
| FR-02 | 결과에서 접수일이 진입일(KST) 이전인 항목을 뺀다(같은 날 포함). 최신순 유지 | High | Pending |
| FR-03 | 도메인 정책이 제목으로 중대 범주를 판별한다. 범주 예: 상장폐지, 매매거래정지, 관리종목·투자주의환기, 공개매수, 감사의견 비적정, 회생·파산, 부도·영업정지, 횡령·배임, 불성실공시. 범주명·키워드 표는 Design 에서 확정(prism 표를 옮기지 않음) | High | Pending |
| FR-04 | `[기재정정]`·`[첨부정정]` 등 정정 접두어는 떼고 판별하되, 기록에 정정 여부를 남긴다. 판별 실패는 "일반"으로 둔다(중대로 올리지 않음) | Medium | Pending |
| FR-05 | 매도 참고 자료: 중대 공시가 있으면 `[중대 공시 — 서버 판별]` 블록을 [포지션] 바로 다음에 둔다(날짜·범주·제목). 이어서 `[보유 중 공시 — 진입 이후]` 에 일반 포함 최근 N건(기본 20)·길이 상한. 제목만 있고 본문은 없다고 적는다 | High | Pending |
| FR-06 | 상태별 문구: 공시 없음 → "진입 이후 공시 없음", 조회 실패 → "데이터 없음 (공시 조회 실패)", 미설정 → 블록 생략 또는 "데이터 없음 (DART 미설정)". 공시 없음과 실패를 섞지 않는다 | High | Pending |
| FR-07 | 모든 매도 판단 기록 `gate.disclosures` = `{status: ok\|empty\|failed\|off, since, count, truncated, critical: [{date, category, title, rcept_no, corrected}]}`. 결정론 청산 행은 기존 `exit`·`price`·`peak` 와 합친다 | High | Pending |
| FR-08 | DART 실패·예외는 보유 관리 결과(청산·hold·adjust)를 바꾸지 않는다. 경고 로그(request_id, position_id, 오류 코드) | High | Pending |
| FR-09 | 매도 지침 문장: 참고 자료 목록에 공시 추가, "[중대 공시]가 있으면 매수 근거와 함께 먼저 평가", "제목에 없는 내용을 추측하지 않는다", sell 예시를 입력에 있는 블록 이름과 맞춘다 | Medium | Pending |
| FR-10 | 프론트 `gate` 타입에 `disclosures?` 선택 필드 추가 (이전 판단에는 없음) | Low | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 지연 | 보유 관리 ② 단계 증가 ≤ 2초(보유 수 무관, 종목 병렬·일봉과 동시) | 장중 실측 회차 단계 시간 비교 |
| 비용 | LLM 호출 수 변화 없음. 매도 참고 자료 증가분은 상한 내(공시 블록 ≤ 약 2,000자) | 단위 테스트(길이 상한), 실측 토큰 |
| 안정성 | DART 실패·미설정에서 기존 동작과 동일한 결정 | 단위 테스트 |
| 재현성 | 중대 판별은 코드(키워드 표). LLM 판단에 맡기지 않음 | 판별 표 테스트 |
| 규칙 | 함수 40줄·if 2단계 이하, 도메인은 외부 호출 없음 | 리뷰 |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: 진입 이후 공시가 있는 보유 종목의 매도 참고 자료에 공시 블록이 들어가고, 진입 전 공시는 빠진다 (단위 테스트)
- [ ] SC-2: 중대 범주 판별 표 테스트 — 범주별 양성·음성, 정정 접두어, 유사 제목 오탐 사례 (단위 테스트)
- [ ] SC-3: 결정론 청산·ROLE_UNMAPPED·JUDGE_FAILED·PARSE_FAILED·hold/sell/adjust 모든 경로의 기록에 `gate.disclosures` 가 있다 (단위 테스트)
- [ ] SC-4: DART 미설정·도구 오류·예외에서 청산·판단 결과가 기존과 같고 status 가 off/failed 로 남는다 (단위 테스트)
- [ ] SC-5: 장중 실측 1회 — 보유 종목이 있는 회차에서 매도 실행 참고 자료에 블록 확인, ② 단계 지연 증가 기록
- [ ] SC-6: 매도 지침 길이 상한(`test_default_prompts.py` 4,000자) 안, 시장 분석 테스트 묶음 통과(master 상시 실패 제외). `prompt_chars` 기대값은 buy_judge 만 있어 갱신 불필요(Design §1.3)

### 4.2 Quality Criteria

- [ ] 신규 도메인 정책 테스트 커버리지 100%
- [ ] 린트 0건, 프론트 `tsc` 통과
- [ ] 계약 테스트: 매도 에이전트 도구 목록(ROLE_TOOLS)은 바뀌지 않음

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 제목 키워드 오탐(예: 자회사 공개매수, "거래정지 해제", 소송 판결 승소) → LLM 이 불필요하게 매도 | Medium | Medium | 해제·종료·철회 같은 반대 키워드 제외 규칙, 판별은 표시만(자동 청산 없음), 실측 표본으로 표 보정 |
| 키워드 누락 — 새 공시 제목 형식 | Medium | Medium | 일반 공시도 목록에 함께 넣어 LLM 이 볼 수 있게, gate 에 count 남겨 사후 점검 |
| 거래소 시장조치(거래정지 등)가 DART 목록에 없는 경우 | High | Low~Medium | DART 비고 `유`·`코`(거래소 공시) 포함 여부를 Design 단계에서 실제 응답으로 확인. 빠지면 한계로 문서화하고 별도 소스 후보로 이월 |
| DART 호출 지연·한도(DART_RATE_LIMITED) | Low | Low | 보유 종목 수만큼 1회, 일봉과 동시. 실패는 failed 로 기록하고 진행 |
| 로컬에 이미 만든 매도 에이전트 지침은 코드 기본값을 따라 바뀌지 않음 | Medium | High | 실측 전 지침 초기화(reset) 후 응답 `prompt_chars` 를 코드 기대값과 대조 (판단 기준 사이클 교훈) |
| 1번 갈래(high 범위)와 지침 파일 충돌 | Low | Medium | 지침 바꾸는 갈래는 하나씩 머지, 뒤 갈래는 rebase 후 `prompt_chars` 재조정 (§4.1 규칙) |
| 진입일 경계(UTC/KST) 오류로 진입 당일 공시가 빠지거나 전날 것이 섞임 | Medium | Medium | KST 기준 날짜 비교 테스트(00시~09시 진입 경계 포함) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `domain/market_analysis/` 신규 공시 판별 정책 | Domain | 범주 판별·기간 계산·진입 전 제거 (신규 파일) |
| `application/market_analysis/positions.py` | Application | DART 조회(일봉과 동시), 참고 자료 블록, 모든 기록 gate 에 disclosures |
| `application/market_analysis/default_prompts.py` SELL_JUDGE | Prompt | 참고 자료 목록·공시 평가 문장·sell 예시 |
| `ma_decision.gate` (JSON) | Data | `disclosures` 키 추가 (sell 행) — 스키마 변경 없음 |
| `idt_front/src/types/marketAnalysis.ts` | Frontend Type | `gate.disclosures?` 선택 필드 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `PositionManager.manage/_one` | 호출 | `round_runner.py` 회차 ② | 시그니처 유지 — None |
| `PositionManager` 생성자 | 생성 | 조립 코드(factory/DI) | 새 의존 없음(기존 `tools` 사용) — None |
| `ma_decision.gate` | READ | `query_repository.py` → 판단 기록 API | JSON 통과 — None (키 추가만) |
| `ma_decision.gate` | READ | 매매 복기(`journal_writer`) 참고 자료 | 복기 입력에 gate 가 들어가면 길이 증가 — Needs verification |
| `ma_decision.gate` | READ | 프론트 판단 기록 화면 | 선택 필드 — None |
| SELL_JUDGE 기본 지침 | READ | `bootstrap_agents.py`(새 에이전트 생성), 지침 reset API | 기존 에이전트는 reset 전까지 옛 지침 — Needs verification |
| `test_position_manager.py` | Test | 가짜 `MarketTools` 호출 순서·횟수 단언 | DART 호출 추가로 단언 갱신 필요 — Needs verification |
| `test_default_prompts.py` | Test | 지침 길이 상한·문구 | 상한만 검사 — 기대값 갱신 불필요 (Design §1.3) |

### 6.3 Verification

- [ ] 위 소비자 모두 확인 (특히 복기 참고 자료와 position manager 테스트의 도구 호출 단언)
- [ ] 매도 에이전트 도구 권한·ROLE_TOOLS 불변
- [ ] 기존 sell 행(gate 에 disclosures 없음)이 화면·API 에서 그대로 보임

---

## 7. Architecture Considerations

### 7.1 Project Level

기존 Thin DDD (domain → application → infrastructure) 그대로. 레이어 이동 없음.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 중대 공시 처리 | 표시만 / 일부 자동 청산 / shadow | **표시만, 매도는 LLM** (사용자 결정) | 오탐 시 실제 청산이 일어나지 않음. 청산 규칙 불변 |
| 공시 기간 | 진입 이후(최대 30일) / 30일 고정 / 7일 | **진입 이후, 최대 30일** (사용자 결정) | 매수 때 본 공시를 반복하지 않음 |
| 기록 범위 | 모든 매도 기록 / LLM 판단 기록만 | **모든 매도 기록 gate** (사용자 결정) | 결정론 청산 종목도 공시 사실을 복기에 남김. 마이그레이션 없음 |
| 조회 주체 | 서버 호출 / 에이전트 도구 | **서버 호출** | 호출 횟수 보장, 브리프와 같은 원칙(비교 문서 §5) |
| 판별 위치 | 도메인 정책 / LLM | **도메인 정책(키워드 표)** | 재현성, 테스트 가능 |
| 조회 시점 | 일봉과 동시 / 판단 직전 | **일봉 조회와 동시** | 결정론 청산 기록에도 필요, 지연 최소화 |

### 7.3 예상 구조

```
domain/market_analysis/disclosure.py   (신규)
  DisclosureCategory · DisclosureItem · DisclosureAlertPolicy
    .window_days(entry_at, now) / .since_entry(items, entry_at) / .classify(title)
application/market_analysis/positions.py
  _track(): 일봉 + 공시 동시 조회 → _Held 옆에 공시 결과 보관
  _context(): [중대 공시] · [보유 중 공시] 블록
  _record_exit / ROLE_UNMAPPED / _judge / _apply: gate.disclosures 병합
application/market_analysis/default_prompts.py  SELL_JUDGE 문장
idt_front/src/types/marketAnalysis.ts           gate.disclosures?
```

---

## 8. Convention Prerequisites

- TDD: 도메인 판별 표 테스트 → positions 테스트 → 구현 순서
- 테스트 실행: `uv run python -m pytest` (uv run pytest 차단), master 상시 실패 목록은 제외하고 판정
- worktree: `wt/ma-sell-disclosures` 에서 작업 (§4.1 병렬 규칙, 1·5 갈래와 분리)
- 지침 문장 갈래는 하나씩 머지 — 먼저 머지된 갈래 위로 rebase 후 `prompt_chars` 재조정
- 실측은 한 번에 한 갈래만(로컬 8000·로컬 DB 지침 공유), 실측 전 매도 지침 reset
- 마이그레이션 없음 → V 번호 예약 불필요

---

## 9. Next Steps

1. [ ] Design 에서 확인: DART `date` 형식(YYYY-MM-DD / YYYYMMDD), 비고 `유`·`코` 거래소 공시 포함 여부를 실제 응답 1건으로 확인
2. [ ] Design 에서 범주·키워드·제외어 표 확정, 블록 문구·건수 상한 확정
3. [ ] `/pdca design ma-sell-disclosures`

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 초안 — 표시만·진입 이후 최대 30일·모든 매도 기록 gate (사용자 결정 반영) | 배상규 |
| 0.2 | 2026-11-30 | Check G6 반영 — FR-01 days 식(경과일, 1~30), SC-6·§6.2 기대값 문구 정정 | 배상규 |
