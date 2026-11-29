# ma-judgement-criteria Planning Document

> **Summary**: 시장 분석 모듈의 섹터를 데이터로 정하고, 판단용 사실을 코드로 계산해 넘기고, 매수·매도 지침을 기준표 중심으로 다시 쓴다.
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front · agent_mcp(mcp-kis-server)
> **Author**: 배상규
> **Date**: 2026-11-29
> **Status**: Draft
> **Base**: origin/master d2cb0ca (PR #149 포함), worktree `../wt/ma-judgement-criteria`

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 섹터는 매수 판단 모델이 자유 문장으로 적어 묶어 셀 수 없고 집중 제한도 없다. 매수 점수 기준이 한 줄뿐이라 같은 종목에도 점수가 흔들리고, 추세·수급 해석을 모델이 원자료에서 매번 다시 한다. |
| **Solution** | KIS 종목 마스터의 업종으로 섹터를 정하고(agent_mcp), 이동평균 위치·거래량 배수·연속 순매수·52주 고점 근접·섹터 흐름을 코드로 계산해 "판단 사실"로 넘긴다. 점수 기준표·국면별 조건은 설정값에서 코드가 만든 블록으로 주입하고, 서버 진입 규칙이 같은 기준을 다시 적용한다. |
| **Function/UX Effect** | 같은 섹터 보유 한도(종목 수 + 비율), 대시보드 섹터 분포, 건너뜀 사유가 정해진 코드로 남는다. 운영자는 설정 화면에서 역할별로 "기본 지침으로 바꾸기"를 할 수 있다. |
| **Core Value** | 판정에 쓰는 사실은 코드가 계산하고 모델은 기준표에 따라 해석만 한다. 판단이 재현 가능해지고, 왜 들어갔는지·왜 건너뛰었는지를 따질 수 있다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 섹터가 데이터가 아니라 모델 문장이고, 매수 점수 기준이 비어 있어 판단을 재현·설명할 수 없다 |
| **WHO** | 시장 분석 운영자(MARKET_ANALYSIS_MANAGE 권한자) — 기준값을 설정하고 판단 결과를 검토하는 사람 |
| **RISK** | KIS 마스터 업종 필드 위치 오인, 기준이 엄격해져 모든 후보가 skip, 시스템 지침 4,000자 상한 |
| **SUCCESS** | 실제 회차 후보의 섹터 확정률 95% 이상, 섹터 한도가 규칙으로 동작, 같은 입력 반복 시 점수 편차 1점 이내, 건너뜀 사유 100% 코드화 |
| **SCOPE** | m1 KIS 업종(agent_mcp) → m2 도메인·설정·V106 → m3 판단 사실 계산 → m4 매수·섹션 지침 + 기준 블록 → m5 매도 트레일링·래칫 → m6 API·화면 → m7 실회차 실측 |

---

## 1. Overview

### 1.1 Purpose

시장 분석 파이프라인(PR #137~#149)의 틀은 이미 "근거 사전 수집 → 모델은 점수 → 서버 결정론 규칙"이다. 이번 기능은 그 틀 안의 **내용**을 채운다.

1. 섹터를 데이터로 바꾼다.
2. 판단에 쓰는 사실을 코드가 계산한다.
3. 매수·매도 지침을 기준표 중심으로 다시 쓰고, 코드가 같은 기준을 다시 적용한다.

### 1.2 Background

- 현재 코드에서 확인한 사실(2026-11-29):
  - `verdict_parser.py:47` — `sector` 는 매수 판단 JSON 의 자유 문자열(≤100자). 그대로 포지션에 저장된다.
  - `report.py:64` — "시장·섹터" 섹션의 근거는 `QUOTE` 와 회차 시장 맥락(지수·체제)뿐이다.
  - `account.py:122` `EntryGatePolicy` — 점수·가격 수준·손절폭·손익비·슬롯·중복 보유·장중 진입만 본다. 섹터 조건 없음.
  - `default_prompts.py` — 섹션 6개는 "다룰 것" 3줄 + 공통 규칙. 매수 점수 기준은 한 줄.
  - 첫 실회차(#2): 분석 3건 모두 skip. 건너뛴 이유를 추적하기 어려웠다.
  - `mcp-kis-server/infrastructure/kis_master.py` — 마스터 뒤쪽 고정폭에서 증권그룹·거래정지·상장일만 읽는다. 업종 필드는 읽지 않는다.
- prism-insight(AGPL) 조사로 비교 기준을 얻었다. 조사 메모: scratchpad `prism-report.md`(세션 임시). **코드·프롬프트·수치표를 옮기지 않는다.** 공개 방법론(이동평균·거래량·수급 추세 판단, CAN SLIM 일반 개념)을 참고해 문장과 기준값은 새로 정한다.

### 1.3 Related Documents

- 선행 기능: `docs/archive/2026-11/stock-analysis-agents/` (Plan·Design·Analysis·Report)
- 신호 서버 비교: `agent_mcp/docs/signal-comparison-prism-insight.md`
- 규칙: `idt/docs/rules/tool-and-mcp.md`, `idt/docs/rules/testing.md`, `idt/docs/rules/db-session.md`

---

## 2. Scope

### 2.1 In Scope

- [ ] **S1 섹터 데이터 (agent_mcp)**: KIS 종목 마스터의 지수업종 대·중·소분류 코드 파싱 + 업종 마스터로 업종명 매핑, 섹터 조회 도구, 업종 지수 일봉 조회
- [ ] **S2 섹터 확정 (idt)**: 회차가 후보 전체의 섹터를 한 번에 조회해 리포트·판단·포지션에 저장. 매수 JSON 의 `sector` 는 모델이 쓰지 않는다
- [ ] **S3 섹터 한도**: 같은 섹터 최대 N종목 + 보유 M종목 이상일 때 한 섹터 비율 상한. 기준값은 `ma_setting`
- [ ] **S4 판단 사실 계산**: 이동평균 위치·기울기, 20일선 괴리, 거래량 배수, 주체별 연속 순매수, 52주 고점 근접, 섹터 지수 흐름, 모멘텀 신호 개수, 추세 게이트, 근거 상태 코드
- [ ] **S5 기준 블록**: 설정값(국면별 최소 점수·최소 모멘텀 신호·손익비·손절폭)으로 코드가 "판단 기준" 블록을 만들어 참고 자료에 넣는다
- [ ] **S6 지침 재작성**: 섹션 6개(분석 절차·해석 기준), 매수(점수 기준표·재무 확인 4항목·미진입 사유 코드·금지 표현), 매도(트레일링·래칫·목표가 도달 처리)
- [ ] **S7 코드 재검증**: 진입 규칙에 섹터 한도·모멘텀 신호 하한·추세 게이트 추가, 매도에 트레일링 스톱·손절가 래칫
- [ ] **S8 기본 지침으로 바꾸기**: 역할별 API + 설정 화면 버튼(확인 후 실행)
- [ ] **S9 화면**: 대시보드 섹터 분포, 포지션·리포트에 섹터 표시, 설정 화면에 새 기준값, 건너뜀 사유 라벨
- [ ] **S10 지침-코드 정렬 테스트**: 기준 블록의 수치와 `EntryGatePolicy` 가 같은 설정값을 쓰는지 테스트로 고정

### 2.2 Out of Scope

- 업종별 재무 해석(금융·지주·적자 바이오 판별, DART KSIC + 재무제표 구조) — 다음 사이클 후보
- 주도·소외 섹터를 판단하는 매크로 에이전트(웹 리서치 기반) — 이번에는 섹터 지수 수치만 쓴다
- 테마(동반 등락 묶음) 분석
- 미국 시장
- 실주문, 비중(포지션 크기) 차등 — 가상 계좌 슬롯 방식 유지
- 과거 포지션의 섹터 소급 채우기는 하지 않는다(새 포지션부터). 단, 대시보드는 섹터 없음을 "미확인"으로 묶는다

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority |
|----|-------------|----------|
| FR-01 | KIS 서버가 종목 마스터에서 지수업종 대·중·소분류 코드를 읽고, 업종 마스터 파일로 업종명을 붙인다. 날짜별 1회 다운로드·메모리 캐시(기존 마스터와 같은 방식) | High |
| FR-02 | KIS 서버 섹터 조회 도구: 종목 목록 → 종목별 `sector_code`·`sector_name`(사용할 분류 단계는 Design 에서 확정), 모르면 null + 사유 | High |
| FR-03 | KIS `get_index_history` 가 대표 지수 외 업종 지수 코드도 받는다(또는 별도 도구) | High |
| FR-04 | 회차가 후보 섹터를 일괄 조회해 리포트 머리 사실·판단·포지션에 저장. 매수 판단 JSON 에서 `sector` 필드 제거(모델 값은 무시) | High |
| FR-05 | `EntryGatePolicy` 에 `SECTOR_LIMIT(같은 섹터 n≥max)`, `SECTOR_RATIO(보유 ≥ 최소 보유수일 때 비율 초과)` 사유 추가. 섹터 미확인은 막지 않고 `SECTOR_UNKNOWN` 을 정보로 남긴다 | High |
| FR-06 | 판단 사실 계산(application 순수 함수, 도구 결과 입력): 5·20·60·120일선 대비 위치, 20일선 기울기, 20일선 괴리율, 거래량/20일 평균 배수, 외국인·기관 연속 순매수 일수와 5일 누적, 52주 고점 대비 위치, 섹터 지수 20일 등락과 KOSPI 대비 차이 | High |
| FR-07 | 모멘텀 신호(코드 판정, 5종 내외)와 추세 게이트(예: 60일선 아래 + 20일선 하락)를 코드가 판정해 개수·적중 여부를 사실로 넘긴다. 신호 정의·임계값은 설정 또는 도메인 상수 | High |
| FR-08 | 근거 상태 코드: `NOT_REQUESTED`(서버 미설정) / `SOURCE_UNAVAILABLE`(호출 실패) / `NOT_IN_INPUT`(응답에 값 없음) / `PROVISIONAL`(장중 미확정). 자료 없음 자체는 감점 사유가 아니라고 지침에 명시 | Medium |
| FR-09 | 판단 기준 블록: 현재 국면의 최소 점수·최소 모멘텀 신호·최소 손익비·최대 손절폭과 점수 기준표를 설정값에서 코드가 생성해 매수 판단 참고 자료에 넣는다 | High |
| FR-10 | 매수 판단 JSON 확장: 재무 확인 4항목(통과/미달/데이터 없음 + 근거 한 줄), `momentum_signal_count`, `rejection_codes`(정해진 코드 목록). 모델이 낸 신호 개수가 코드 값과 다르면 코드 값을 쓰고 불일치를 기록 | High |
| FR-11 | 진입 규칙에 `MOMENTUM_BELOW_MIN`, `TREND_GATE` 사유 추가(코드 사실 기준) | High |
| FR-12 | 매도: 트레일링 스톱(고점이 진입가 +a% 이상이 된 뒤, 국면별 고점 대비 −b%)과 손절가 래칫(올리기만)을 서버 청산 규칙에 추가. 목표가 도달 처리 방식은 Design 에서 결정(현행: 목표가 도달 청산) | Medium |
| FR-13 | 섹션 지침 6개 재작성: 분석 순서, 해석 기준, 판단 사실 인용 규칙. "시장·섹터" 섹션은 섹터 지수 근거를 받는다 | Medium |
| FR-14 | 역할별 "기본 지침으로 바꾸기": `POST /api/v1/market-analysis/agents/{role}/reset-prompt`(MANAGE 권한), 설정 화면 버튼 + 확인 대화상자. 운영자 수정본을 덮어쓴다는 문구 표시 | Medium |
| FR-15 | 설정 추가: `max_same_sector`(기본 3), `max_sector_ratio`(기본 0.30), `sector_ratio_min_positions`(기본 4), `min_momentum_by_regime`, 트레일링 파라미터. 화면에서 수정 | High |
| FR-16 | 대시보드 섹터 분포(보유 포지션 기준, 미확인 묶음 포함), 포지션·리포트 상세에 섹터 표시, 새 건너뜀 사유 라벨 | Medium |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 비용 | 종목당 토큰이 현재(~6만) 대비 +20% 이내 | 실회차 ai_run 합계 비교 |
| 호출량 | 섹터 조회는 회차당 1회(후보 일괄), 업종 지수는 회차당 섹터별 1회 | MCP 호출 로그 |
| 지침 길이 | 역할별 시스템 지침 ≤ 4,000자(`AgentBuilderPolicy.MAX_SYSTEM_PROMPT_LENGTH`) — 수치표는 코드 블록으로 참고 자료에 | 단위 테스트 |
| 재현성 | 같은 입력 2회 실행 시 매수 점수 편차 ≤ 1 | 실측 3종목 × 2회 |
| 라이선스 | prism-insight 문장·수치표 복사 0 | 리뷰 체크리스트 |
| 아키텍처 | domain 은 순수(외부 의존 없음), 계산 함수는 application, MCP 는 adapter | verify-architecture |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1 실회차 후보의 섹터 확정률 ≥ 95%(우선주·스팩 제외 후, 미확인은 사유 기록)
- [ ] SC-2 섹터 한도: 같은 섹터 3종목 보유 상태에서 4번째 진입이 `SECTOR_LIMIT` 로 막힌다(단위 + 로컬 시나리오)
- [ ] SC-3 판단 사실의 수치가 리포트·판단 본문에 인용될 때 원자료와 일치(오차 0, 표본 검사)
- [ ] SC-4 같은 종목·같은 입력 2회 실행 시 매수 점수 편차 ≤ 1 (3종목)
- [ ] SC-5 skip 된 판단의 사유가 100% 코드 목록(`rejection_codes` + 게이트 사유)으로 남는다. "관망", "과열 우려" 같은 막연한 사유 단독 0건
- [ ] SC-6 기본 지침으로 바꾸기가 역할 하나만 바꾸고 다른 역할·모델·도구는 그대로 둔다
- [ ] SC-7 지침-코드 정렬 테스트: 기준 블록 수치 = `EntryGatePolicy` 가 읽는 설정값
- [ ] SC-8 회귀: idt 실패 목록이 master 상시 실패와 같다, agent_mcp KIS 테스트 전부 통과, 프론트 관련 테스트 통과

### 4.2 Quality Criteria

- [ ] TDD(Red → Green), 새 모듈 테스트 파일 존재(verify-tdd)
- [ ] ruff 0 (변경 파일), 프론트 tsc·eslint 0 (prettier 금지 — 기존 규칙)
- [ ] DDL 테이블·컬럼 COMMENT (V106)

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| KIS 마스터 업종 필드 위치를 잘못 읽음(코스피·코스닥 폭 다름) | High | Medium | 한투 공식 샘플(`kis_kospi_code_mst.py`·`kis_kosdaq_code_mst.py`)로 위치 확인 + 실제 파일로 대표 종목(삼성전자·에코프로 등) 업종 검증 테스트 |
| 업종 분류 단계 선택: 대분류는 너무 넓고("제조업") 소분류는 너무 좁음 | Medium | High | Design 에서 실제 분포를 뽑아 단계 결정. 넓은 이름은 한도 계산에서 보수적으로 취급하는 규칙 검토 |
| 기준이 엄격해져 모든 후보 skip | High | Medium | 기준값은 설정, 초기값은 실측으로 조정. m7 에서 회차 2~3회 skip 사유 분포 확인 후 보정 |
| 시스템 지침 4,000자 상한 초과 | Medium | High | 수치·기준표는 코드가 만든 블록으로 참고 자료에 넣고 지침은 절차·형식만 |
| 52주 고점 계산에 250봉 필요(현재 일봉 120봉) | Medium | Medium | `get_price_history` limit 상향 가능 여부 확인(KIS 페이지 수), 안 되면 "120일 고점"으로 정의를 바꾸고 이름도 맞춘다 |
| 업종 지수 코드와 마스터 업종 코드가 1:1 이 아님 | Medium | Medium | m1 에서 매핑 실측. 지수가 없는 업종은 섹터 흐름을 `NOT_IN_INPUT` 으로 |
| 모델이 코드 사실과 다른 값을 씀 | Medium | Medium | 코드 값 우선 + 불일치 기록, 진입 규칙은 코드 사실만 본다 |
| AGPL 경계 | High | Low | 문장·수치 새로 작성, PR 리뷰 체크 항목 |
| agent_mcp 와 idt 배포 순서 | Medium | Medium | KIS 먼저 배포. idt 는 섹터 도구가 없으면 `SOURCE_UNAVAILABLE` 로 계속(회차 실패 아님) |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `mcp-kis-server` 마스터 파서·`ListedSymbol` | MCP | 업종 코드 필드 추가, 업종 마스터 파서 |
| KIS 도구 | MCP | 섹터 조회 도구 신규, 지수 조회 업종 코드 허용 |
| `ma_setting` | DB (V106) | 섹터 한도·모멘텀 하한·트레일링 컬럼 추가 |
| `ma_position`·`ma_decision`(이름은 models.py 기준 확인) | DB (V106) | `sector_code` 추가, 기존 `sector` 는 업종명 저장 용도로 유지 |
| `MarketAnalysisSetting` | Domain | 필드 추가 |
| `EntryGatePolicy`·청산 정책 | Domain | 사유 추가, 트레일링·래칫 |
| `evidence.py`·`HeaderFacts` | Application/Domain | 판단 사실·근거 상태 코드 |
| `default_prompts.py`·`verdict_parser.py` | Application | 지침·JSON 스키마 |
| `market_analysis_router.py` | API | reset-prompt, 설정 필드, 섹터 분포 |
| `idt_front` MarketAnalysisPage | Front | 설정·대시보드·포지션·리포트·사유 라벨 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| `BuyVerdict.sector` | READ | `judgement.py:220,268` → 포지션·판단 저장 | 출처를 시스템 값으로 교체 |
| `position.sector` | READ | `journal.py:230`(복기 문구), `query_repository.py:61,89`(조회 응답), `principle.py:111` | 값의 의미 유지(업종명). 확인 필요 |
| `EntryGatePolicy.check` | CALL | `judgement.py` | 인자 추가(섹터별 보유 수) — 호출부 수정 |
| `ListedSymbol` | READ | KIS 순위·조건검색 `group` 필터, ETF 필터 | 필드 추가만, 기존 동작 유지 |
| `get_index_history` | CALL | `regime.py`, `index_chart.py` | 기존 지수 코드 동작 유지 |
| 기존 11개 빌더 에이전트 지침 | DATA | 로컬 DB | 자동 변경 없음. reset 버튼으로만 교체 |

### 6.3 Verification

- [ ] 위 소비자 전부 테스트로 확인
- [ ] 기존 포지션(섹터 자유 문장) 조회·복기가 깨지지 않는다

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise 성격의 기존 모듈 확장(Thin DDD). 새 레이어·새 서비스 없음.

### 7.2 Key Architectural Decisions

| Decision | Selected | Rationale |
|----------|----------|-----------|
| 섹터 출처 | KIS 종목 마스터 업종(사용자 결정) | 업종 지수와 코드가 이어져 섹터 흐름까지 계산 가능 |
| 섹터 한도 | 종목 수 + 비율(사용자 결정) | 보유가 적을 때는 종목 수, 많을 때는 비율로 막는다 |
| 판단 기준 위치 | 지침 + 코드 재검증(사용자 결정) | 사실은 코드, 해석은 모델, 진입은 다시 코드 |
| 기준 수치 전달 | 설정값 → 코드 생성 블록 → 참고 자료 | 지침 4,000자 상한 회피, 지침-코드 불일치 방지 |
| 기존 에이전트 지침 | 역할별 기본값 되돌리기 버튼(사용자 결정) | 운영자 수정본을 몰래 덮어쓰지 않는다 |
| 판단 사실 계산 위치 | application 순수 함수(입력 = 도구 결과) | 재무 증감 계산(`evidence.financial_changes`)과 같은 방식 |

### 7.3 레이어 배치(초안, Design 에서 확정)

```
domain/market_analysis/   sector.py(한도 정책), judgement_facts.py(값 타입·신호 정의), setting.py, account.py
application/market_analysis/  facts.py(계산), criteria_block.py(기준 블록), evidence.py, judgement.py, default_prompts.py
infrastructure/market_analysis/  models.py, repositories, adapters/market_tools.py(섹터 조회)
api/routes/market_analysis_router.py
agent_mcp/mcp-kis-server/  infrastructure/kis_master.py, 섹터 도구
```

---

## 8. Convention Prerequisites

### 8.1 Existing Project Conventions

- idt: `uv run python -m pytest`(uv run pytest 차단), 회귀는 FAILED diff 로 master 와 비교
- agent_mcp: `uv run python -m pytest`, `ruff format --check` 만(남의 파일 고치지 않음)
- idt_front: prettier 금지, MSW `server.use` 는 덮어쓸 핸들러를 앞에, 컴포넌트 파일 상수 export 금지
- 로컬 DB: V100~V102·V105 적용됨(재적용 금지). document-theme V103·V104 는 다른 worktree 에서 미적용 → **이번 마이그레이션은 V106**

### 8.2 Conventions to Define/Verify

- [ ] 건너뜀 사유 코드 목록과 화면 라벨(대문자 키 — 기존 G2 규칙)
- [ ] 판단 사실 블록 형식(참고 자료 안의 섹션 이름·순서)

### 8.3 Environment Variables Needed

없음. 기준값은 `ma_setting`(DB)에 둔다.

### 8.4 Pipeline Integration

- 배포 순서: agent_mcp KIS → idt(V106) → idt_front
- 로컬: KIS 컨테이너 재빌드 필요(m1 이후)

---

## 9. Next Steps

1. [ ] `/pdca design ma-judgement-criteria` — 업종 분류 단계, 모멘텀 신호 정의·임계값, 트레일링 파라미터, 목표가 도달 처리, 테이블 컬럼 확정
2. [ ] Design 전에 확인할 Open Questions:
   - O1 KIS 마스터의 업종 코드 위치와 업종 마스터 파일 URL·형식(한투 공식 샘플)
   - O2 업종 지수 코드 = 마스터 업종 코드인지, `get_index_history` 가 그 코드로 일봉을 주는지
   - O3 `get_price_history` 일봉 250봉 가능 여부
   - O4 목표가 도달 시 청산 유지 vs 트레일링으로 전환
   - O5 worktree `../wt/ma-lookup-cache` 상태 이상(빈 master 브랜치) — 이 기능과 무관, 정리 여부는 사용자 판단

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-29 | 초안 — 사용자 결정 4건(섹터 출처 KIS, 한도 종목 수+비율, 지침+코드 재검증, 기본값 되돌리기 버튼) 반영 | 배상규 |
