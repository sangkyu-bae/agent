# ma-server-f1-f3 Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 실측
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-04
> **Design Doc**: [ma-server-f1-f3.design.md](../02-design/features/ma-server-f1-f3.design.md) (v0.2)
> **대상 코드**: worktree `wt/ma-server-f1-f3` (base `24f6b1f`, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 숫자로 정해지는 F1·F3 를 LLM 이 판정해 흔들릴 수 있고, 재무 게이트가 그 값을 쓴다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | 계정 이름이 회사마다 달라 서버가 no_data 를 많이 내거나, 3개월 값·누적 값을 섞어 판정이 틀어진다 |
| **SUCCESS** | 실측 표본에서 서버 판정 가능 비율 ≥ 90%, 수기 대조 불일치 0, shadow 기록 100%, live 에서 F1·F3 덮어쓰기와 [판단 사실] 줄 확인 |
| **SCOPE** | 도메인 판정 → 판단 사실(손익 수집) → 매수 판단 기록·live → 설정·V117·API·프론트 → 판단표 장치 행 → 실측 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 설계 §9 의 파일·층 배치 그대로 (domain 1개 신규, V117, facts·judgement·criteria_block·shadow_review·설정·API·프론트) |
| Functional | 97% | 규칙·모드·기록·판단표 동작이 설계대로. `_server_f13` 42줄(G-1), 금융업 표시 범위(G-2) |
| Contract | 100% | 설정 API `fundamental_server_mode`(Literal, 기본 shadow) ↔ 프론트 타입·저장 본문, 기록 `gate.fundamental_f13` ↔ `FundamentalF13Record` 일치 |
| Runtime | 96% | 신규 테스트 백엔드 47·프론트 5, 재현 31종목, 실회차 597. 판단표 화면은 테스트로만 확인(G-3) |
| **Overall** | **97.9%** | 15 + 24.25 + 25 + 33.6 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 규칙 단위 테스트 | ✅ | `tests/domain/market_analysis/test_fundamental_server.py` 28건 (흑자·적자·누적 없음·금융업·ROE 경계 5.0·계정 분류·금액 표기) |
| SC-2 | 판정 가능 비율 F1 ≥ 95%, F3 ≥ 90% | ✅ | 31종목 코드 경로 재현 F1 30/31·F3 30/31 = 96.8% (§2.1) |
| SC-3 | 수기 대조 불일치 0 (5종목) | ✅ | 삼성전자·KB금융·카카오뱅크·에코프로비엠·카카오게임즈 금액·증감률·ROE 일치 |
| SC-4 | off·shadow 에서 판단 불변, shadow 기록 100% | ✅ | `test_f13_off_*`·`test_f13_shadow_only_adds_the_gate_record`(컨텍스트·점수·판단 동일), 실회차 597 매수 3/3 기록 |
| SC-5 | live 덮어쓰기·[판단 사실] 줄·재무 게이트 반영 | ✅ | `test_f13_live_puts_the_lines_and_overrides_f1_f3`, `test_f13_live_server_f1_fail_feeds_the_fundamental_gate`(`FUNDAMENTAL_GATE(F1, strong_bear)`) |
| SC-6 | 판단표 F1·F3 행 | ⚠️ | 도메인 `test_f13_counts_*`·프론트 T1 통과. 실제 화면 확인은 안 함(G-3) |
| SC-7 | 실회차 shadow 기록 | ✅ | 회차 597(done, 3건, $0.957) §2.2 |
| SC-8 | 회귀 없음 | ✅ | 백엔드 15,715 통과 / 63 실패 = 기준 57 + worktree blueprint 6, 신규 0. 프론트 2,477 통과 / 10 실패 = 기준 10건·5파일과 동일 |

### 2.1 코드 경로 재현 (scratchpad `f13/f13_repro.py`)

prefetch 와 같은 근거 3개(find_corp, 2026 q3, 2025 사업보고서, CFS 비면 OFS)를 받아 `compute_facts → server_f1·f3`.

| | pass | fail | no_data |
|---|:-:|:-:|:-:|
| F1 | 29 | 1 (카카오게임즈) | 1 (맥쿼리인프라) |
| F3 | 27 (매출 20·ROE 7) | 3 (에코프로비엠 4.54%·에코프로·카카오게임즈) | 1 (맥쿼리인프라) |

설계 §1.1 모의 판정과 종목별 불일치 0.

### 2.2 실회차 597 (worktree 백엔드, shadow)

| 종목 | 판단 | 서버 F1 / LLM | 서버 F3 / LLM | 불일치 |
|---|---|---|---|:-:|
| 쏠리드 | skip 6 | pass / pass (65.5억 흑자) | pass / pass (매출 +10.84%) | 0 |
| 성호전자 | skip 5 | pass / pass (144.3억) | pass / pass (+34.75%) | 0 |
| 브이엠 | skip 6 | pass / pass (800.9억) | pass / pass (+163.00%) | 0 |

서버 근거의 금액·증감률이 LLM 문장과 같다. 오류 0.

---

## 3. 설계 대조

| 설계 | 구현 | 일치 |
|---|---|:-:|
| §3.1 `EarningsFacts`·`server_f1`·`server_f3`·`account_kind` | `src/domain/market_analysis/fundamental_server.py` (+`annual_roe`·`format_won`) | ✅ |
| §3.1 F3: 매출 비교(최신→연간) → ROE, 매출 감소+ROE 불명 = no_data | `server_f3`·`_revenue`·`_roe_check` | ✅ |
| §3.1 손익 묶음은 프롬프트(to_dict)에서 제외 | `JudgementFacts.to_dict` 가 `earnings` 제외, `test_earnings_stay_out_of_the_prompt_dict` | ✅ |
| §3.1 수집은 근거 블록과 같은 누적 기준 | `facts._earnings`·`_income` → `evidence.filing_of`·`amount_pair` | ✅ |
| §3.2 `min_roe_pct` 기본 5, 0~100 | `JudgementParams`·`_RANGES` | ✅ |
| §3.3·§3.4 모드·V117 | `setting.fundamental_server_mode`, `V117__…sql`(COMMENT), models·repositories | ✅ |
| §3.5 기록 `gate.fundamental_f13` (오류 시 mode·error 만) | `judgement._server_f13`·`_f13_item` | ✅ |
| §2.1 F2 뒤 처리, live 덮어쓰기 → 재무 게이트 | `reconcile(..., f13_mode)` | ✅ |
| §4 API | 라우터 `SettingsBody`·`_settings_out` | ✅ |
| §5 UI 카드·근거 줄·판단표 | `SettingsTab`, `decisionF13Note`, `DeviceTable`, `SHADOW_DEVICE_LABELS` | ✅ |
| §10 함수 40줄 | `_server_f13` 42줄 | ⚠️ G-1 |

---

## 4. Gap 목록

| ID | 심각도 | 내용 | 제안 |
|----|:-:|------|------|
| G-1 | Minor | `judgement._server_f13` 42줄 — 규칙 40줄 초과 | 기록 조립을 `_f13_record` 로 분리 |
| G-2 | Minor | FR-03 "근거에 금융업 표시"는 F3(ROE)만. 금융업 F3 가 ROE 불가일 때 근거가 "계정 없음: 매출액 비교·ROE"(매출을 안 보는데 매출을 언급) | 금융업 no_data 근거를 "금융업 — 계정 없음: ROE" 로 |
| G-3 | Minor | SC-6 판단표 실제 화면 미확인 (프론트 테스트로만) | 프론트 띄울 때 미진입 사유 카드에서 확인 — 기록 3건이라 표본 부족 표시 예상 |

Critical·Important 없음.

---

## 5. 범위 밖 관찰

- 금융업 판별은 F2 규칙(KSIC 64992 지주회사 = 일반)을 그대로 쓴다. KB금융·신한지주는 일반 기업으로 분류되지만 매출액 계정이 없어 결과적으로 ROE 로 F3 판정 — 결과는 같고 근거 머리말만 없다. FR-03 의 "F2 판별과 같은 기준"대로라 결함은 아니다.
- 기존 함수 중 40줄 초과(`_settings_out`·`to_setting`·`_setting_values` 등 설정 매핑)는 이번 변경 전부터 넘어 있었고 한 줄씩 늘었다.
- 실회차 표본은 3건 모두 pass — 서버만 fail 로 보는 사례는 재현(카카오게임즈 F1 등)과 테스트로만 확인. live 전환 판단은 판단표 표본 20건 이상 쌓인 뒤.

---

## 6. 처리 (2026-12-04, Act-1)

- G-1: 기록 조립을 `judgement._f13_record` 로 분리 → `_server_f13` 31줄.
- G-2: 금융업 ROE 불가 근거를 `금융업 — 계정 없음: ROE` 로 (`test_f3_financial_without_roe_says_so_without_revenue`, 먼저 실패 확인).
- G-3: 이월 — 프론트를 띄울 때 미진입 사유 카드에서 확인.
- 재실행: 시장 분석 domain·application 1,121 통과.

Functional 97 → 100%. **Overall 98.6%** (15 + 25 + 25 + 33.6).

## 7. 결론

Act-1 후 98.6%. 남은 Gap 은 G-3(화면 확인) 1건. 계획한 SC 8개 중 7개 충족, SC-6 은 화면 확인만 남았다.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-04 | 초안 — 재현 31종목·실회차 597·전체 회귀 | 배상규 |
| 0.2 | 2026-12-04 | Act-1 — G-1·G-2 수정, 98.6% | 배상규 |
