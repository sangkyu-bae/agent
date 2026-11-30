# macro-sector-brief Planning Document

> **Summary**: 시장 분석 회차마다 업종 강도를 코드로 계산하고, 검색 기반 리스크·테마를 빌더 에이전트가 덧붙인 "시장 브리프"를 만들어, 매수 점수 보정(−1/0/+1)을 shadow 모드로 기록한다.
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: Draft
> **Base**: master 396bfa3 (PR #161 포함)

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 매수 판단은 종목 하나만 본다. 그날 어느 업종이 시장보다 강한지, 어떤 리스크 이벤트가 어느 업종에 불리한지가 점수에 들어가지 않는다. 업종 강세는 분석 종목의 업종 하나에 대한 `SECTOR_UP` 신호뿐이다. |
| **Solution** | 회차마다 코스피·코스닥 전 업종 지수의 시장 대비 강도를 코드로 계산해 순위를 매기고, 새 빌더 역할 "시장 브리프"가 검색 1회로 리스크 이벤트·피해 업종·테마를 덧붙인다. 코드가 이 브리프로 종목별 보정값을 계산한다. |
| **Function/UX Effect** | 대시보드에 회차별 브리프 카드(강·약 업종, 리스크 이벤트)가 보이고, 매수 판단 상세에 보정값과 "live였다면 진입했을지"가 표시된다. 설정 화면에서 off/shadow/live를 바꾼다. |
| **Core Value** | 가점은 재현 가능한 업종지수 근거로만 주고, 뉴스성 악재는 감점에 반영한다. shadow 기록으로 효과를 확인한 뒤에 진입 결정에 쓴다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 매수 점수에 시장 전체의 업종 흐름과 리스크 이벤트가 빠져 있다 |
| **WHO** | 시장 분석 운영자(MARKET_ANALYSIS_MANAGE 권한자) — 기준값을 정하고 판단 결과를 검토하는 사람 |
| **RISK** | 회차당 지수 조회 약 46회로 KIS 호출 한도 압박, Perplexity MCP 실왕복 미확인, LLM이 허용 목록 밖 업종명을 냄, 장중 미확정 봉으로 순위가 흔들림 |
| **SUCCESS** | KIS 정상 회차의 브리프 생성 100%, 업종 강도 확정 90% 이상, shadow에서 진입 결정이 기존과 동일, 브리프 실패해도 회차 done, Perplexity 회차당 1회 이하 |
| **SCOPE** | m1 도메인(강도·보정 정책) → m2 설정·V10x 마이그레이션 → m3 업종 강도 수집 → m4 시장 브리프 역할·파싱 → m5 회차 배선·결정 기록 → m6 API → m7 화면 → m8 평일 장중 실측 |

---

## 1. Overview

### 1.1 Purpose

시장 분석 회차에 "그날 시장" 층을 하나 더한다.

1. 업종 강도는 코드가 계산한다.
2. 리스크 이벤트와 테마는 빌더 에이전트가 검색으로 보강한다.
3. 보정값은 코드가 정한다. 처음에는 기록만 하고 진입 결정에 쓰지 않는다.

### 1.2 Background

- 현재 코드에서 확인한 사실(2026-11-30, master 396bfa3):
  - `application/market_analysis/regime.py` — 회차 시작 시 KOSPI 80봉으로 체제를 5단계로 정한다. 업종 정보는 쓰지 않는다.
  - `domain/market_analysis/judgement_facts.py` `_sector_up()` — 분석 종목 업종의 20봉 등락이 시장보다 크고 업종지수가 20일선 위면 `SECTOR_UP` 신호 1개를 켠다. 다른 업종과의 비교나 순위는 없다.
  - `domain/market_analysis/sector.py` `SECTOR_INDEX_CODES` — 코스피 24개, 코스닥 22개 업종 지수 코드가 이미 있다.
  - `application/market_analysis/evidence.py:69` — 업종 지수는 KIS `get_index_history`로 조회한다(`INDEX_BARS = 25`).
  - `application/market_analysis/evidence.py:144` — Perplexity `research`는 기업·산업 섹션 사전 수집에 이미 연결돼 있다. 실왕복은 아직 확인하지 않았다.
  - `application/market_analysis/round_runner.py` — ① 체제 → ② 보유 관리 → ③④⑤ 후보·스캔·상한 → ⑤-1 섹터 → ⑥ 분석·매수 판단 순서다.
  - `domain/market_analysis/account.py` `EntryGatePolicy.check()` — 최소 점수는 `verdict.score`와 비교한다. 보정 개념은 없다.
- prism-insight(AGPL) 비교 조사에서 매크로 층(주도·소외 섹터, `macro_adjustment` ±1)을 확인했다. **구조만 참고하고 코드·프롬프트 문장·수치는 옮기지 않는다.** prism은 LLM이 주도 섹터를 정하지만, 이 기능은 가점 근거를 업종지수 계산으로 둔다.

### 1.3 Related Documents

- 선행 기능: `docs/archive/2026-11/stock-analysis-agents/`, `docs/archive/2026-11/ma-judgement-criteria/`
- 위키: `docs/wiki/backend/market-analysis/overview.md`
- 규칙: `idt/docs/rules/tool-and-mcp.md`, `idt/docs/rules/testing.md`, `idt/docs/rules/db-session.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] **S1 업종 강도 계산**: 회차마다 코스피·코스닥 전 업종 지수(약 46개)를 조회한다. 업종 N봉 수익률에서 소속 시장 N봉 수익률을 뺀 값으로 시장별 순위를 매긴다. 장중 회차는 `PROVISIONAL`, 조회 실패 업종은 `SOURCE_UNAVAILABLE`로 둔다.
- [ ] **S2 시장 브리프 역할**: 12번째 빌더 역할 `market_brief`를 만든다.
  - 입력은 체제·지수 맥락과 S1 강도표다.
  - Perplexity `research`를 회차당 최대 1회 부른다.
  - 출력은 JSON이다: 리스크 이벤트(제목·심각도·피해 업종·출처 날짜), 수혜 테마.
  - 업종명은 `KIS_SECTOR_NAMES` 안에서만 고른다. 목록 밖 값은 코드가 버린다.
  - 국면은 다시 판정하지 않는다.
- [ ] **S3 브리프 저장**: 회차 ID 단위로 강도표, LLM 결과, 근거 상태, 비용을 저장한다.
- [ ] **S4 보정 정책**: 종목 섹터와 브리프로 −1/0/+1을 계산한다.
  - +1: 강도 상위 N개 업종이다.
  - −1: 강도 하위 N개 업종이거나, 심각도 high 리스크 이벤트의 피해 업종이다.
  - +1과 −1이 겹치면 −1이 이긴다.
  - 추세 게이트에 걸린 종목은 +1을 받지 못한다.
  - 섹터를 모르거나 브리프가 없으면 0이다.
  - 근거(어느 규칙인지)를 함께 남긴다.
- [ ] **S5 shadow 기록**: 매수 판단 결정 행에 보정값, 근거, `effective_score`, "보정을 적용했다면 게이트를 통과했을지"를 기록한다. shadow에서 진입 결정은 지금과 같다.
- [ ] **S6 live 적용**: 모드가 live이면 `EntryGatePolicy`가 최소 점수를 `effective_score`와 비교한다. 다른 게이트 조건은 바꾸지 않는다.
- [ ] **S7 설정**: `ma_setting`에 모드(off/shadow/live, 기본 shadow), 강도 봉 수, 상위·하위 N개를 둔다. 설정 검증 규칙도 추가한다.
- [ ] **S8 API**: 회차 상세에 브리프를 넣고, 결정 응답에 보정 필드를 넣고, 설정 조회·수정에 새 필드를 넣는다. 프론트 타입도 함께 맞춘다.
- [ ] **S9 화면**: 대시보드에 회차별 브리프 카드를 둔다. 매수 판단 상세에 보정값·근거·"live였다면 진입" 표시를, 설정 화면에 모드와 N 값을 둔다.
- [ ] **S10 부트스트랩**: 기존 설치에서도 `market_brief` 역할 에이전트를 만들 수 있게 한다. 역할별 "기본 지침으로 바꾸기"도 지원한다.

### 2.2 Out of Scope

- 후보 선정 변경(주도 섹터 종목 추가·우선순위 조정)
- 섹션·투자 시나리오 참고 자료에 브리프 주입
- 매수 판단 지침 변경. 보정은 코드가 계산하고, LLM은 브리프를 보지 않는다.
- 테마 맵(뉴스 동반 등락 묶음), 업종별 F 기준, 넓은 업종명 겹침 처리
- 미국 시장

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 회차마다 체제 계산 직후 업종 강도를 계산한다. 시장별로 업종 N봉 수익률 − 시장 N봉 수익률 순으로 순위를 매긴다 | High | Pending |
| FR-02 | 업종 지수 조회는 동시 호출 수를 제한한다. 업종 하나가 실패해도 나머지로 계속하고, 실패 업종은 순위에서 뺀 뒤 상태를 남긴다 | High | Pending |
| FR-03 | 같은 회차의 종목 분석은 브리프 계산 때 받은 업종 지수 봉을 다시 쓴다. 같은 지수를 두 번 조회하지 않는다 | Medium | Pending |
| FR-04 | `market_brief` 역할 에이전트가 강도표와 체제를 받아 검색 1회 이내로 리스크 이벤트·테마 JSON을 낸다 | High | Pending |
| FR-05 | 브리프 JSON의 업종명은 `KIS_SECTOR_NAMES`로 거른다. 심각도는 high/medium/low만 받고, 파싱 실패는 보조 구조화 추출(기존 `StructuredExtractor`)로 한 번 더 시도한다 | High | Pending |
| FR-06 | `market_brief` 역할이 매핑되지 않았거나 실행이 실패하면 강도표만으로 브리프를 만든다. LLM 부분 상태는 `NOT_REQUESTED`/`SOURCE_UNAVAILABLE`이다. 회차는 실패하지 않는다 | High | Pending |
| FR-07 | 보정 정책(S4)을 도메인 순수 함수로 두고 근거 코드를 함께 돌려준다(`TOP_STRENGTH`, `BOTTOM_STRENGTH`, `RISK_HIGH`, `PLUS_BLOCKED_TREND_GATE`, `SECTOR_UNKNOWN`, `SECTOR_NOT_RANKED`, `NO_BRIEF` — 설계 §3.1) | High | Pending |
| FR-08 | 매수 판단마다 보정값·근거·사용한 브리프 ID·`effective_score`·shadow 통과 여부를 결정 행에 저장한다 | High | Pending |
| FR-09 | 모드 off는 브리프를 만들지 않고 보정도 기록하지 않는다. shadow는 기록만 한다. live는 최소 점수 비교에 `effective_score`를 쓴다 | High | Pending |
| FR-10 | 설정 API·화면에서 모드, 강도 봉 수, 상위·하위 N을 바꾼다. 범위 검증은 `setting_validation.py`에 둔다 | Medium | Pending |
| FR-11 | 회차 상세 API에 브리프(강도표 요약·리스크 이벤트·테마·상태)를 넣고, 결정 API에 보정 필드를 넣는다 | Medium | Pending |
| FR-12 | 대시보드 브리프 카드, 매수 판단 상세 보정 표시, 설정 화면 필드를 추가한다 | Medium | Pending |
| FR-13 | 부트스트랩이 빠진 `market_brief` 역할만 새로 만들 수 있다. 기존 11개 역할 에이전트와 운영자가 고친 지침은 건드리지 않는다 | High | Pending |
| FR-14 | 브리프 실행 비용(ai_run + Perplexity 추정)을 회차 비용에 더한다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | Perplexity 회차당 1회 이하, 하루 3회 이하 | 회차 추적 span·ai_run 집계 |
| 지연 | 브리프 단계가 회차를 60초 이상 늘리지 않는다(지수 조회 + LLM 1회) | 회차 span 시간 |
| KIS 한도 | 업종 지수 조회 동시 호출 상한을 설정으로 두고, 호출 한도 오류(RATE_LIMITED)는 그 업종만 실패로 처리한다 | 단위 테스트 + 실측 로그 |
| 격리 | 시장 분석 모듈 밖의 코어 코드는 바꾸지 않는다(위키: 독립 모듈, 코어 import 0) | `verify-architecture` |
| 지침 상한 | `market_brief` 기본 지침은 4,000자 이하 | 기존 지침 길이 테스트 |
| 재현성 | 같은 강도표와 같은 브리프 JSON이면 보정값이 항상 같다 | 도메인 단위 테스트 |
| 로깅 | 새 서비스·어댑터는 LOG-001(구조화 로거, request_id, 스택 트레이스) | `verify-logging` |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: KIS가 정상인 회차에서 브리프가 100% 생성된다(LLM 부분이 실패해도 강도표 브리프는 생성)
- [ ] SC-2: 실측 회차에서 업종 강도 확정 업종 비율이 90% 이상이다(46개 기준, 순위 대상 44개 — '제조' 2개 제외. 장중 PROVISIONAL 도 확정으로 센다)
- [ ] SC-3: shadow 모드에서 진입 결정(`GateResult`)이 이 기능 전과 같다. 같은 입력의 회귀 테스트로 고정한다
- [ ] SC-4: 브리프 JSON의 허용 목록 밖 업종명이 100% 버려진다(테스트)
- [ ] SC-5: 브리프 단계가 예외·타임아웃이어도 회차는 done이고, 보정은 0(`NO_BRIEF`)으로 기록된다
- [ ] SC-6: 실측 회차에서 **브리프 단계의** Perplexity 호출이 회차당 1회 이하다 (종목별 기업·산업 섹션 사전 수집의 `research` 는 기존 동작이라 세지 않는다 — Check I-2)
- [ ] SC-7: 평일 장중 회차 3회(10:00·14:00·18:10) 실측에서 브리프 3건이 생성되고, 결정 행마다 보정값이 기록된다. 보정 분포와 "live였다면 진입이 달라졌을" 건수를 보고서에 남긴다
- [ ] SC-8: live 모드 단위 테스트에서 `effective_score`로 최소 점수를 비교하고, 추세 게이트 종목은 +1을 받지 못한다
- [ ] SC-9: 화면에서 브리프 카드·판단 보정값·설정 필드가 보인다(실브라우저 확인)

### 4.2 Quality Criteria

- [ ] 새 도메인·애플리케이션 코드 테스트 먼저 작성(TDD), 새 모듈 테스트 파일 존재(`verify-tdd`)
- [ ] 마이그레이션 DDL 전 컬럼 COMMENT(`tests/db/test_migration_ddl_comments.py`)
- [ ] 백엔드 시장 분석 테스트 묶음 통과, master 대비 새 실패 0
- [ ] 프론트 타입·서비스·훅 동기화, 관련 Vitest 통과, `tsc`·lint 새 오류 0
- [ ] 함수 40줄·if 중첩 2단계 규칙 준수

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 회차당 지수 조회 약 46회가 KIS 호출 한도에 걸린다 | High | Medium | 동시 호출 상한을 둔다. 실패 업종만 빼고 계속한다. FR-03으로 종목 분석의 중복 조회를 없앤다. m3에서 실측한다 |
| Perplexity MCP(8012) 실왕복이 안 된다 | Medium | Medium | m4 시작 전에 `verify-mcp-connections`로 확인한다. 안 되면 LLM 부분은 `SOURCE_UNAVAILABLE`로 두고, 강도표만으로 S4의 상위·하위 규칙은 동작한다 |
| LLM이 허용 목록 밖 업종명이나 지어낸 이벤트를 낸다 | Medium | High | 업종명은 목록으로 거른다. 이벤트에는 출처 날짜를 필수로 두고, 없으면 버린다. −1에만 쓰므로 가점이 생기지 않는다 |
| 장중 미확정 봉으로 10:00·14:00 순위가 18:10과 다르다 | Medium | High | 회차별로 저장하고 `PROVISIONAL`을 표시한다. 판단 행에 사용한 브리프 ID를 남겨 비교할 수 있게 한다 |
| 업종 수 차이(코스피 24·코스닥 22)로 상위 N 비율이 달라진다 | Low | High | 순위는 시장별로 매긴다. N은 설정값이다. 설계에서 비율 기준(예: 상위 20%)과 비교해 정한다 |
| live에서 −1이 너무 많이 붙어 진입이 사라진다 | High | Medium | 기본은 shadow다. SC-7 분포를 보고 live 전환 여부를 따로 정한다 |
| 마이그레이션 번호 충돌: master는 V106이 마지막이지만 로컬 DB에는 사이드바 기능의 V107이 적용돼 있다 | Medium | High | 이 기능은 V108을 쓴다. 배포 시 V107(사이드바)이 없으면 outOfOrder가 필요하다는 점을 보고서에 남긴다 |
| 역할 12번째 추가로 "역할 11개" 가정 테스트·화면이 깨진다 | Medium | Medium | 6.2 소비처 전수 확인. `JUDGE_ROLES`에는 넣지 않아 미매핑이어도 회차가 실패하지 않게 한다 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `ma_market_brief` (신규) | DB Table | 회차별 브리프: round_id UNIQUE, trade_date, provisional, 강도표 JSON, LLM 결과 JSON, 상태, 비용 |
| `ma_setting` | DB Table | 브리프 모드·강도 봉 수·상위/하위 N 컬럼 추가 |
| `ma_decision` | DB Table | 컬럼 추가 없음 — 보정 기록은 기존 `gate` JSON 의 `macro` 키 (설계 v0.1 §3.5) |
| `AgentRole` | Enum | `MARKET_BRIEF` 추가 |
| `ROLE_PROMPTS`·`ROLE_NAMES`·`ROLE_TOOLS`·`ROLE_TOKEN_LIMITS`·`ROLE_REASONING_EFFORTS` | Config dict | 새 역할 항목 |
| `MarketAnalysisSetting` | Domain | 새 필드 |
| `EntryGatePolicy.check()` | Domain Policy | live일 때 최소 점수 비교 대상 변경(선택 인자, 기본은 기존 동작) |
| `MarketAnalysisRoundRunner._run()` | Application | ①과 ② 사이에 브리프 단계 추가, ⑥에 브리프 전달 |
| 시장 분석 API 스키마 | API | 회차 상세·결정·설정 응답 필드 추가 |
| `idt_front` 시장 분석 타입·서비스·훅·페이지 | Frontend | 브리프 카드, 판단 보정 표시, 설정 필드 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `ma_setting` | READ/UPDATE | `infrastructure/market_analysis/repositories.py`, `application/market_analysis/commands.py`, `domain/market_analysis/setting_validation.py`, `api/routes/market_analysis_router.py` | 필드 추가 — 매핑·검증·스키마 갱신 필요 |
| `ma_decision` | CREATE/READ | `application/market_analysis/judgement.py`, `infrastructure/market_analysis/query_repository.py`, 결정 조회 API | 컬럼 추가(NULL 허용) — 기존 행 영향 없음, 조회 매핑 갱신 |
| `AgentRole` 전체 순회 | READ | `bootstrap_agents.py`, `default_prompts.py` dict들, `ma_role_agent` 저장소, 역할 매핑 화면 | 새 역할이 모든 dict에 있어야 함 — 누락 시 KeyError. 기존 테스트의 "11개" 가정 확인 |
| `JUDGE_ROLES` | READ | `round_runner.py:70` | 변경 없음 — 브리프 역할은 필수 역할이 아님 |
| `EntryGatePolicy.check()` | CALL | `application/market_analysis/judgement.py` | 새 인자는 기본값으로 기존 동작 유지 — shadow 동일성 테스트(SC-3) |
| 업종 지수 조회 | CALL | `application/market_analysis/evidence.py` `plan_prefetch`/`run_prefetch` | FR-03 재사용 경로 추가 — 브리프가 없으면 기존처럼 조회 |
| 회차 비용 집계 | UPDATE | `round_runner.py` `RoundCounts` | 브리프 비용 합산 |

### 6.3 Verification

- [ ] 위 소비처가 새 필드·새 역할에서 동작하는지 테스트로 확인
- [ ] 권한(MARKET_ANALYSIS_MANAGE / 조회 권한) 변경 없음
- [ ] 기존 회차·결정 조회가 새 NULL 컬럼에서 깨지지 않음

---

## 7. Architecture Considerations

### 7.1 Project Level Selection

| Level | Characteristics | Recommended For | Selected |
|-------|-----------------|-----------------|:--------:|
| **Starter** | Simple structure | Static sites | ☐ |
| **Dynamic** | Feature-based modules | Web apps with backend | ☐ |
| **Enterprise** | Strict layer separation, DI | Complex architectures | ☑ (Thin DDD) |

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 주도·소외 판정 | LLM 판정 / 업종지수 계산 / 둘 다 | 업종지수 계산 + LLM 보강 | 가점 근거를 재현 가능하게 둔다(사용자 결정 2026-11-30) |
| LLM 보강 담당 | 서버 내부 구조화 호출 / 빌더 역할 | 새 빌더 역할 `market_brief` | 기존 11개 역할과 같은 구조. 운영자가 지침을 고치고, 비용이 ai_run에 잡힌다 |
| 계산 범위 | 코스피만 / 양 시장 | 코스피·코스닥 전 업종 | 코스닥 전용 업종도 순위를 얻는다 |
| 보정 규칙 | 둘 중 하나 / 둘 다 일치 / +1 코드·−1 코드 또는 LLM | +1은 코드, −1은 코드 또는 LLM | 가점은 재현 가능한 근거로만, 악재는 뉴스까지 반영 |
| 쓰임새 | 후보 선정 / 참고 자료 / 점수 보정 | 매수 점수 보정만 | 영향 범위를 점수 하나로 좁혀 shadow 비교를 쉽게 한다 |
| 빈도 | 하루 1회 / 회차마다 | 회차마다 | 장중 변화를 반영한다. 호출이 하루 3회로 늘어나는 비용을 감수한다 |
| 켜는 방식 | 바로 live / shadow | shadow 기본 | 효과를 기록으로 확인한 뒤에 진입에 쓴다 |
| 매수 LLM에 브리프 노출 | 노출 / 비노출 | 비노출 | 매수 지침 4,000자 상한을 지키고, 이중 반영(LLM 점수 + 코드 보정)을 막는다 |

### 7.3 Layer 배치 (예상)

```
domain/market_analysis/
  macro_brief.py        강도 순위 · 브리프 값 타입 · MacroAdjustmentPolicy (순수 규칙)
application/market_analysis/
  sector_strength.py    업종 지수 조회 → 강도표 (MarketTools 포트)
  macro_brief.py        브리프 단계: 강도표 + market_brief 역할 실행 + 파싱 + 저장
  round_runner.py       ①과 ② 사이 배선, ⑥에 브리프 전달
  judgement.py          보정 계산·기록, live면 effective_score 전달
infrastructure/market_analysis/
  brief_repository.py   ma_market_brief 저장·조회
db/migration/V108__ma_market_brief.sql
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- [x] `CLAUDE.md` 3종(루트·idt·idt_front) 코딩 규칙
- [x] `idt/docs/rules/` 세부 규칙(DB 세션·로깅·도구/MCP·테스트)
- [x] 지침 문장은 이 프로젝트에서 새로 쓴다(AGPL 경계, `default_prompts.py` 머리 주석)
- [x] idt_front는 prettier 일괄 적용 금지(메모리), 컴포넌트 파일에서 런타임 상수 export 금지

### 8.2 Conventions to Define/Verify

| Category | Current State | To Define | Priority |
|----------|---------------|-----------|:--------:|
| 근거 코드 | `RejectionCode`·`EvidenceStatus` 있음 | 보정 근거 코드 목록(FR-07) | High |
| 마이그레이션 번호 | master V106, 로컬 V107 적용됨 | V108 사용, 배포 순서 기록 | High |
| 역할 추가 절차 | 11개 고정 | 새 역할 추가 시 갱신할 dict·테스트 목록을 설계에 명시 | Medium |

### 8.3 Environment Variables Needed

새 환경변수 없음. 설정은 `ma_setting`(DB)에 둔다(Plan §8.3 선행 기능 원칙).

---

## 9. Next Steps

1. [ ] Perplexity MCP(8012) 실왕복 확인(`verify-mcp-connections`) — 설계 전에 결과를 반영
2. [ ] 설계 문서 작성 (`/pdca design macro-sector-brief`) — 상위·하위 N 기준(개수/비율), 강도 봉 수 기본값, 브리프 JSON 스키마, 화면 배치 확정
3. [ ] worktree `../wt/macro-sector-brief`에서 구현 (master 체크아웃에 이 계획서를 untracked로 두면 pull이 막히므로 worktree로 옮긴다)

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.2 | 2026-11-30 | Check 반영: SC-6 은 브리프 단계 호출만 센다(I-2), FR-07 근거 코드명, §6.1 ma_decision 컬럼 → gate.macro JSON, SC-2 '확정'은 순위가 매겨진 업종(PROVISIONAL 포함) | 배상규 |
| 0.1 | 2026-11-30 | Initial draft — 사용자 결정 8건 반영(판정 방식·쓰임새·빈도·켜는 단계·담당·범위·보정 규칙·화면) | 배상규 |
