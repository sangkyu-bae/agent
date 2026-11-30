# macro-sector-brief Analysis Report

> **Analysis Type**: Gap Analysis (정적 — 테스트는 별도 실행: 백엔드 시장 분석 회귀 760 통과, 프론트 75 통과, tsc 기준선 동일)
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front
> **Analyst**: 배상규 (gap-detector 결과 + 주요 항목 코드 재확인)
> **Date**: 2026-11-30
> **Design Doc**: [macro-sector-brief.design.md](../02-design/features/macro-sector-brief.design.md) (v0.5)

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 매수 점수에 시장 전체의 업종 흐름과 리스크 이벤트가 빠져 있다 |
| **WHO** | 시장 분석 운영자(MARKET_ANALYSIS_MANAGE 권한자) |
| **RISK** | KIS 호출 한도, Perplexity 실왕복, LLM 업종명 오류, 장중 순위 흔들림 |
| **SUCCESS** | 브리프 생성 100%, 강도 확정 90%+, shadow 동일, 실패해도 회차 done, Perplexity 회차당 1회 |
| **SCOPE** | m1~m7 구현 완료, m8 평일 장중 실측 남음 |

## 재확인 메모 (메인 세션)

- I-1 확인: `sector_strength.py` `describe()`/`_describe_row()` 는 순위를 basis(기본 median)로 매기면서 행 값은 늘 `rel_pct`(시장 대비)만 찍고, `rel_pct` 가 없으면 순위가 있어도 "데이터 없음"으로 쓴다.
- M-1 확인: `macro_brief.py` `laggards` 의 `ranked[len(ranked) - n:]` 은 n > 순위 수일 때 음수 시작이 된다.
- M-4 확인: `round_runner._fail` 은 `RoundCounts()`(0)로 끝내 브리프 이후 실패한 회차의 브리프 비용이 회차에 남지 않는다(`ma_market_brief.cost_usd` 에는 남는다).

---

# macro-sector-brief Gap 분석 (Check)

> 대상: worktree `C:\Users\tkdrb\project\agent\wt\macro-sector-brief` (미커밋)
> 기준: Plan v0.1, Design v0.5 (§Version History·§12 O1/O2 결정이 최신)
> 분석일: 2026-11-30 · 정적 분석만(테스트 미실행 — 실행 필요 항목은 따로 표시)

## 1. 점수

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural | 97 | 설계 §9.1 파일 전부 존재. `query_repository.py` 수정 대신 `BriefStore` 를 queries 에 주입(동등 기능) |
| Functional | 93 | §5.4 체크리스트 15/16(회차 시각 부분), 테스트 케이스 27개 중 22 완전·5 부분, 결함은 Minor/Important 수준 |
| Contract | 94 | 서버 `brief_view`·`gate.macro`·설정 5필드 ↔ 프론트 타입 일치. 설계 §4.2 대비 `created_at` 누락, `mode`·`basis`·`dropped`·`rel_median_pct` 추가 |
| **Overall** | **94.2** | 97×0.2 + 93×0.4 + 94×0.4 = 19.4 + 37.2 + 37.6 |

Critical 결함 없음(확신도 80% 이상 기준).

## 2. 결함 후보

### Important

| # | 내용 | 근거 | 확신도 |
|---|---|---|:-:|
| I-1 | LLM 참고 자료 강도표(`describe`)가 기준(basis)을 무시한다. 기본값 median 에서 순위는 중앙값 대비로 매기지만 각 행은 "시장 대비 %p"(rel_pct)를 찍는다. 시장 지수 조회가 실패하면 순위가 있는 업종도 "데이터 없음"으로 나온다. 지침은 "강도표 수치는 그대로 인용"이라 요약이 화면(중앙값 대비)과 다른 숫자를 인용한다. 보정값에는 영향 없음 | `idt/src/application/market_analysis/sector_strength.py:154-170` (특히 168-170), 지침 `default_prompts.py:210` | 85% |
| I-2 | SC-6 측정 정의가 모호하다(문서 이슈지만 실측 판정에 영향). 기존 종목 사전 수집이 종목마다 Perplexity `research` 를 부르므로(`evidence.py:144-156`) "회차당 Perplexity 1회 이하"를 글자 그대로 재면 실패한다. 브리프 단계 호출만 세도록 계획 SC-6·NFR 비용 행을 고쳐야 한다 | `idt/src/application/market_analysis/evidence.py:144-156`, `macro_brief.py:156-180`(application) | 90% |

### Minor

| # | 내용 | 근거 | 확신도 |
|---|---|---|:-:|
| M-1 | `MarketBrief.laggards` 가 하위 N 보다 순위 매긴 업종 수가 적을 때 음수 슬라이스로 일부만 돌려준다(예: 8개, n=10 → 마지막 2개만). 보정(`_strength_codes`)은 전부 −1 대상이라 화면 '약한 업종'과 보정이 어긋난다. 지수 대량 실패 때만 생김 | `idt/src/domain/market_analysis/macro_brief.py:170` vs `:385-387` | 95%(동작), 영향 낮음 |
| M-2 | `brief` 객체에 설계 §4.2 의 `created_at` 이 없다. 카드는 회차 시각 대신 `trade_date` 만 보인다(§5.4 "회차 시각") | `application/market_analysis/macro_brief.py:257-283`, `MarketBriefCard.tsx:96-99` | 95% |
| M-3 | 브리프 조회가 예외면 대시보드·회차 상세 전체가 실패한다(저장소가 다시 던지고 queries 가 감싸지 않음) | `application/market_analysis/queries.py:106-110, 237-241`, `infrastructure/market_analysis/brief_repository.py:174-185` | 75% |
| M-4 | 브리프 뒤에 회차가 실패(SCAN_FAILED 등)하면 브리프 토큰·비용이 회차 집계에 더해지지 않는다(FR-14 부분). `_fail` 이 counts 를 받지 않는다고 추정 — 추측 | `round_runner.py:227-230, 297-300` | 60%(추측) |
| M-5 | 예외·타임아웃 시 이미 쓴 Perplexity/LLM 비용이 회차에 남지 않는다(`BriefOutcome.empty()`) | `application/market_analysis/macro_brief.py:119-131` | 90%(동작), 설계상 허용 범위 |
| M-6 | `BriefModel.summary` max_length=2000 을 넘으면 JSON 전체 파싱이 실패해 이벤트·테마까지 버려진다(보조 추출도 같은 스키마) — 추측 | `application/market_analysis/verdict_parser.py:230` | 65%(추측) |
| M-7 | 테스트 공백: L1(`GET /rounds/{id}` TestClient)·L2(PUT `macro_mode="on"` → 422 API) 는 각각 application(`test_queries.py:220,239`)·domain(`test_setting_validation.py:89`) 수준만 있다. A7(회차 전체 shadow 동일성)은 판단 단위 테스트(`test_buy_judgement.py:534`)로만 고정 | 위 파일 | 100% |

## 3. 설계 대조

### 3.2 `MacroAdjustmentPolicy.decide` 10단계

| 단계 | 구현 | 테스트 |
|---|---|---|
| 1 brief None → NO_BRIEF | `domain/.../macro_brief.py:416-417` ✅ | `test_no_brief` |
| 2 sector/name None → SECTOR_UNKNOWN | `:418-419` ✅ | `test_unknown_sector` |
| 3 강도표 없음·rank None → SECTOR_NOT_RANKED (board None 포함) | `:379-382` ✅ | `test_unranked_sector_still_takes_risk`, `test_missing_board_skips_strength_rules`, `test_o2_aggregate_sector_stock_gets_only_risk_rules` |
| 4 rank≤top_n & rel>0 → TOP_STRENGTH | `:383-384` ✅ (rel 은 brief.basis 기준 — v0.4) | `test_top_strength_gives_plus_one`, D3 |
| 5 rank > ranked−bottom_n & rel<0 → BOTTOM_STRENGTH | `:385-387` ✅ (bottom_n=0 가드) | `test_bottom_strength_gives_minus_one`, D7 |
| 6 high & 업종 포함 → RISK_HIGH | `:391-396` ✅ | D4, `test_medium_risk_is_ignored` |
| 7 minus 있으면 −1 | `:423-424` ✅ | D4, `test_trend_gate_does_not_block_minus` |
| 8 plus & trend_gate_hit True → 0 + PLUS_BLOCKED_TREND_GATE | `:427-429` ✅ | D5 |
| 9 plus → +1 | `:430` ✅ | |
| 10 그 밖 0 | `:425-426` ✅ | `test_middle_sector_is_zero` |

O1(c)·O2(b): `StrengthBasis`·`rel_median_pct`·`AGGREGATE_SECTORS` (`:27-45, 78-82, 227-252`) — 최신 결정과 일치. 설정 `macro_basis` 기본 median(`setting.py:86`, V108:33).

### 3.3 EntryGatePolicy
`account.py:142, 154-157, 171-173` — `effective_score` clamp 1~10, adjustment 0 이면 문자열 동일(`verdict.score` 가 1~10 으로 검증됨 `verdict_parser.py:65` → clamp 영향 없음). D9 `test_account_policies.py:351`, D10 `:381,385,390`.

### 3.4 DB
V108 = 설계 DDL + `basis`(브리프)·`macro_basis`(설정) (v0.4 결정과 일치). ORM `models.py:168-190, 757-762`, 설정 매핑 `repositories.py:74-79, 142-146`. COMMENT 쉼표 제거(v0.2) 확인.

### 3.5 gate.macro
`judgement.py:467-488` — mode·value·codes·brief_id·score·effective_score·min_score·would_pass·actual_pass 전부. off 면 키 없음(`:456-457, 476-477`). 시세 실패 시 would/actual None(`:319-326`). shadow 실제 게이트는 보정 0(`:347-348`), would 는 보정 적용(`:349-355`).

### 4 API

| 항목 | 구현 | 판정 |
|---|---|---|
| GET dashboard `brief`(compact) | `queries.py:105-110` | ✅ |
| GET rounds/{id} `brief`(전체) | `queries.py:237-241`, 라우터 `market_analysis_router.py:394-400`(response_model 없음 → 필드 유지) | ✅ |
| decisions `gate.macro` | JSON 안 | ✅ |
| settings GET/PUT 4(+basis) 필드, 기본값 | `market_analysis_router.py:181-186, 223-227, 266-270` | ✅ |
| role-agents `market_brief`, reset-prompt | `value_objects.py:25`, `default_prompts.py:199-221,236,268,275`(일반 경로) | ✅ |
| `brief` 객체 필드 | top/bottom/ranked/strengths/risk_events/themes/summary/상태 ✅, `created_at` ❌, `mode`·`basis`·`dropped`·`rel_median_pct` 추가 | ⚠ M-2 |
| 검증 422 | `setting_validation.py:120-128` | ✅ (API 테스트는 M-7) |

프론트 타입 `types/marketAnalysis.ts:696-756` ↔ `brief_view` 필드 1:1 일치(created_at 없음도 양쪽 동일).

### 5.4 Page UI Checklist

| 화면 | 항목 | 판정 | 근거 |
|---|---|:-:|---|
| 대시보드 | 제목 + 회차 시각 + 장중 미확정 배지 | ⚠ | 시각 대신 trade_date (`MarketBriefCard.tsx:97,143`) |
| | 모드 배지 | ✅ | `:144-146` |
| | 코스피·코스닥 N봉 등락 | ✅ | `:97` |
| | 강한/약한 업종 | ✅ | `:100-101` |
| | 리스크(심각도 배지·제목·업종·날짜) | ✅ | `:102-117` |
| | 테마 | ✅ | `:118-125` |
| | 요약 + 보강 없음 문구 | ✅ | `:126-131` |
| | 빈 상태 | ✅ | `DashboardTab.tsx:155`, 테스트 `macroBrief.test.tsx:62` |
| 회차 상세 | 같은 카드 / 없음 문구 | ✅ | `RoundsTab.tsx:55`, 테스트 `:106` |
| | 접는 전체 강도표 | ✅ | `MarketBriefCard.tsx:56-92` (+중앙값 대비 열, 순위 제외 표시) |
| 판단 근거 | 보정 한 줄 | ✅ | `utils/marketAnalysis.ts:229-243`, `DecisionEvidence.tsx:28,53` |
| | macro 없으면 미표시 | ✅ | `utils/marketAnalysis.ts:231` |
| 설정 | 모드 select | ✅ | `SettingsTab.tsx:300-312` |
| | 봉 수 5~60 | ✅ | `:328-329` |
| | 상위/하위 N | ✅ | `:331-335` |
| | 역할 표 시장 브리프 행 | ✅(서버 목록 순회, v0.5) | 실브라우저 확인 필요 |

### 6 오류 처리

| 상황 | 구현 | 판정 |
|---|---|:-:|
| mode off | `application/.../macro_brief.py:117-118`, `judgement.py:456` | ✅ |
| KIS 일부 실패 | `sector_strength.py:45-60, 73-74` (오류=SOURCE_UNAVAILABLE, 빈 봉=NOT_IN_INPUT) | ✅ |
| 시장 지수 실패 | market 기준이면 순위 없음 ✅. median(기본)이면 업종 순위는 매겨짐 → 설계 §6 문구 갱신 필요 | 문서 |
| 지수 전부 실패 | 빈 강도 브리프 저장 + 경고 로그 `sector_strength.py:116-123` | ✅ |
| 역할 미매핑 | NOT_REQUESTED + 검색도 생략(v0.3) `:163-164, 191-192` | ✅ |
| Perplexity 미설정/실패 | NOT_REQUESTED / SOURCE_UNAVAILABLE `:163-178`, 날짜 근거 없음 → 이벤트 전부 버림 | ✅ |
| LLM 실패·파싱 실패 | SOURCE_UNAVAILABLE, run_id 보존 `:200-207` | ✅ |
| 저장 실패 | 경고 로그 + id None 계속 `:209-228` | ✅ |
| 예외·타임아웃 90초 | `:46, 119-131` | ✅ |

### 8.2 테스트 케이스 존재 확인 (실행은 "실행 필요")

| # | 파일 · 함수 | 판정 |
|---|---|:-:|
| D1 | `tests/domain/market_analysis/test_macro_brief.py` `test_d1_change_needs_bars_plus_one_closes` 외 2 | ✅ |
| D2 | 같은 파일 `test_d2_rank_is_per_board_descending_and_skips_missing`, `test_d2_ties_break_by_sector_name` | ✅ |
| D3 | `test_d3_top_rank_without_positive_rel_is_zero` | ✅ |
| D4 | `test_d4_top_and_high_risk_conflict_minus_wins` | ✅ |
| D5 | `test_d5_trend_gate_blocks_plus` | ✅ |
| D6 | `test_d6_uses_the_stocks_own_board` | ✅ |
| D7 | `test_d7_zero_n_turns_the_rule_off` | ✅ |
| D8 | `test_d8_*` 9개 (날짜 표기 확장 v0.3 포함) | ✅ |
| D9 | `tests/domain/market_analysis/test_account_policies.py` `test_d9_zero_adjustment_keeps_the_old_result` | ✅ |
| D10 | 같은 파일 `test_d10_*` 3개 | ✅ |
| A1 | `tests/application/market_analysis/test_sector_strength.py` `test_a1_failed_sectors_are_unranked_and_the_rest_continue` (상태는 NOT_IN_INPUT; SOURCE_UNAVAILABLE 는 `test_tool_errors_are_source_unavailable`) | ⚠ |
| A2 | `test_a2_concurrency_is_capped` | ✅ |
| A3 | `test_macro_brief_service.py` `test_a3_unmapped_role_*`, `test_a3_failed_run_*`, `test_a3_unparseable_answer_*` (+ Perplexity 미설정은 A4) | ✅ |
| A4 | `test_a4_research_is_called_exactly_once`, `test_a4_no_perplexity_server_means_no_research_call` | ✅ |
| A5 | `test_a5_unexpected_error_is_absorbed`, `test_a5_timeout_is_absorbed` | ✅ |
| A6 | `test_round_runner.py` `test_a6_without_brief_service_targets_have_no_brief` + `test_off_mode_does_nothing` + `test_buy_judgement.py` `test_off_mode_leaves_no_macro_record` | ⚠ (회차 단위 off 테스트는 아님) |
| A7 | `test_round_runner.py` `test_a7_brief_is_built_once_and_handed_to_every_target` + `test_buy_judgement.py:534` `test_a8_shadow_gate_matches_the_no_brief_gate` | ⚠ |
| A8 | `test_buy_judgement.py` `test_a8_live_plus_one_lifts_entry`, `test_a8_live_minus_one_blocks_entry`, `test_a8_shadow_records_but_does_not_change_the_decision` | ✅ |
| A9 | `test_a9_quote_failure_still_records_the_adjustment` | ✅ |
| A10 | `test_pipeline.py:319` `test_a10_index_bars_from_the_brief_are_reused` | ✅ |
| A11 | `test_default_prompts.py:164` `test_a11_market_brief_role_has_no_tools_and_a_json_contract` (4,000자는 기존 공통 길이 테스트 — 실행 필요) | ✅ |
| A12 | `test_bootstrap_agents.py:151` `test_a12_only_the_new_brief_role_is_created_for_old_installs` | ✅ |
| I1 | `tests/infrastructure/market_analysis/test_brief_repository.py` 6개 | ✅ |
| I2 | `test_models_match_migration.py:19-41`(V108·ma_market_brief 등록), DDL COMMENT 공통 테스트 | ✅ |
| L1 | `test_queries.py:220,239` (application 수준) | ⚠ |
| L2 | `test_setting_validation.py:89` (domain 수준) | ⚠ |
| F1 | `idt_front/src/pages/MarketAnalysisPage/macroBrief.test.tsx:40,62,73` | ✅ |
| F2 | `macroBrief.test.tsx:120`, `utils/marketAnalysis.test.ts:195-196` | ✅ |
| F3 | `macroBrief.test.tsx:154` | ✅ |

합계: 완전 22 · 부분 5 · 없음 0.

## 4. 계획 FR / SC

### FR

| FR | 근거 | 판정 |
|---|---|:-:|
| FR-01 체제 직후 강도·시장별 순위 | `round_runner.py:198-201`, `sector_strength.py:99-129`, `domain/.../macro_brief.py:208-224` | ✅ (기준은 median 기본 — v0.4) |
| FR-02 동시 호출 상한·부분 실패 | `sector_strength.py:25, 137-151, 116-123` | ✅ |
| FR-03 지수 봉 재사용 | `evidence.py:163-183`, `pipeline.py:176,184`, `round_runner.py:469` | ✅ |
| FR-04 market_brief 역할·검색 1회 | `application/.../macro_brief.py:141-207`, `default_prompts.py:199-221,268` | ✅ (검색은 서버가 — 설계 v0.1) |
| FR-05 업종명·심각도 필터, 보조 추출 | `domain/.../macro_brief.py:298-358`, `verdict_parser.py:235-239` | ✅ |
| FR-06 미매핑·실패 시 강도표 브리프 | `application/.../macro_brief.py:191-207` | ✅ |
| FR-07 도메인 순수 보정 + 근거 코드 | `domain/.../macro_brief.py:48-60, 376-430` | ✅ (코드명 `PLUS_BLOCKED_TREND_GATE`·`SECTOR_NOT_RANKED` — 계획 문서 갱신 필요) |
| FR-08 결정 행 기록 | `judgement.py:321-365, 467-488` (gate.macro JSON) | ✅ |
| FR-09 off/shadow/live | `application/.../macro_brief.py:117`, `judgement.py:347-348, 456` | ✅ |
| FR-10 설정 API·화면·검증 | `setting_validation.py:120-128`, `market_analysis_router.py:181-186`, `SettingsTab.tsx:294-335` | ✅ |
| FR-11 회차 상세 브리프·결정 보정 | `queries.py:237-241`, gate.macro | ✅ |
| FR-12 화면 3곳 | `MarketBriefCard.tsx`, `DashboardTab.tsx:155`, `RoundsTab.tsx:55`, `DecisionEvidence.tsx:28,53` | ✅ |
| FR-13 빠진 역할만 생성 | `bootstrap_agents.py:92-95` | ✅ |
| FR-14 브리프 비용 회차 합산 | `round_runner.py:297-300`, `brief_repository.py:132-137` | ⚠ (M-4·M-5) |

### SC

| SC | 코드로 보장 | 남은 것 |
|---|---|---|
| SC-1 KIS 정상 회차 브리프 100% | LLM·검색 실패여도 강도 브리프 저장 `application/.../macro_brief.py:141-154` | 실측 필요(평일 장중 회차, module-8 미실행). 단 `tools.call` 이 오류 결과 대신 예외를 던지면 브리프 전체가 None |
| SC-2 강도 확정 ≥90% | 부분 실패 격리 | 실측 필요(module-8). v0.3 1회 46/46(장중 전부 PROVISIONAL) — "확정"의 정의(OK만인지 PROVISIONAL 포함인지) 문서에 명시 필요 |
| SC-3 shadow 동일 | `judgement.py:347-348`, `account.py:154-157`; D9·`test_a8_shadow_gate_matches_the_no_brief_gate` | ✅ (실행 필요) |
| SC-4 목록 밖 업종 100% 버림 | `domain/.../macro_brief.py:258-262`; `test_d8_unknown_sector_names_are_dropped_one_by_one` | ✅ |
| SC-5 예외·타임아웃에도 done + NO_BRIEF | `application/.../macro_brief.py:119-131`, `judgement.py:458-464`; A5·`test_missing_brief_records_no_brief` | ✅ (회차 done 단위 테스트는 없음) |
| SC-6 Perplexity ≤1/회차 | 브리프 단계는 코드상 최대 1회 `:156-180`, A4 | 실측 필요(module-8) + I-2(종목별 research 와 구분) |
| SC-7 3회차 실측·분포 | 기록 구조(gate.macro would/actual) 준비됨 | 실측 필요(module-8 미실행) |
| SC-8 live effective_score·추세 게이트 | `judgement.py:347`, D5, A8 live 2건 | ✅ |
| SC-9 실브라우저 | Vitest `macroBrief.test.tsx` 6건 | 실브라우저 확인 필요(미실행) |

## 5. 최신 결정 반영 확인 (v0.2~v0.5, O1·O2)

| 결정 | 구현 | 판정 |
|---|---|:-:|
| v0.2 필터 입력 원시 dict | `_brief` 가 `model_dump()` 전달 `application/.../macro_brief.py:317-322` | ✅ |
| v0.2 cost DECIMAL(12,6)·COMMENT 쉼표 제거·재저장 덮어쓰기 | V108:21, `brief_repository.py:141-150` | ✅ |
| v0.3 날짜 표기 확장 | `domain/.../macro_brief.py:265-277`, D8 2건 | ✅ |
| v0.3 미매핑이면 검색 생략 | `application/.../macro_brief.py:163` | ✅ |
| v0.4 O1(c) 둘 다 저장 + macro_basis(기본 median) | domain `:39-45,78-82`, V108:10,33, `setting.py:86` | ✅ |
| v0.4 O2(b) 제조 순위·중앙값 제외 | `AGGREGATE_SECTORS` `:27, 228, 240, 249` | ✅ |
| v0.4 reuse_index_bars(실패 지수 재조회) | `evidence.py:179` | ✅ |
| v0.4 leaders/laggards = 보정과 같은 부호 조건 | `domain/.../macro_brief.py:162-171` | ⚠ M-1 경계 |
| v0.5 화면 구성·라벨 상수 types 에 | `types/marketAnalysis.ts:758-790` | ✅ |

## 6. 문서 갱신 필요 (결함 아님)

- 계획 §6.1·§6.2·FR-08·FR-11: `ma_decision` 컬럼 → `gate.macro` JSON(설계 v0.1).
- 계획 FR-04·S2: 에이전트가 검색 → 서버가 Perplexity 1회 후 넘김, 역할 도구 없음.
- 계획 FR-07: `TREND_GATE_BLOCKS_PLUS` → `PLUS_BLOCKED_TREND_GATE`, `SECTOR_NOT_RANKED` 추가.
- 계획 SC-6·NFR 비용: 브리프 단계 호출만 센다고 명시(I-2). SC-2 "확정" 정의.
- 계획 S7·FR-10: 설정에 `macro_basis` 추가(v0.4).
- 설계 본문 §3.1(`rel_median_pct`, `MarketBrief.basis`), §3.4 DDL(`basis`·`macro_basis`), §4.1 설정 5필드, §4.2 brief 객체(`mode`·`basis`·`dropped`·`rel_median_pct` 추가, `created_at` 처리 결정), §6 "시장 지수 실패" 행(median 기준이면 순위 유지), §8.2 A1 기대 상태(NOT_IN_INPUT/SOURCE_UNAVAILABLE 구분) — 본문이 Version History 만 갱신된 상태.
- 설계 §9.1: `query_repository.py` 수정 없음(BriefStore 주입으로 대체).

## 7. 권장 조치

1. I-1: `describe` 에 basis 를 넘겨 기준 값으로 찍고, rank 가 있으면 "데이터 없음"으로 빠지지 않게(테스트 1건 추가).
2. M-1: `laggards` 슬라이스를 `ranked[max(0, len(ranked) - n):]` 로(경계 테스트 1건).
3. M-2: `created_at` 을 도메인·뷰에 싣거나 설계에서 빼기로 결정.
4. M-3: queries 에서 브리프 조회 예외를 로그 후 null 로.
5. I-2 및 §6 문서 갱신 후 module-8 실측(SC-1·2·6·7)·실브라우저(SC-9).

## 8. Runtime Verification Plan (사용자가 실행)

| 층 | 항목 |
|---|---|
| L1 | `GET /api/v1/market-analysis/rounds/{id}` → `.brief` 객체(strengths 포함) 또는 null · `GET /dashboard` → `.brief` 에 strengths 없음 · `PUT /settings` `{"macro_mode":"on"}` → 422 |
| L2 | 대시보드 카드 배지·강약 업종 · 회차 상세 "전체 업종 강도" 펼침 · 관심종목 "판단 근거 보기" 보정 한 줄 · 설정 모드 변경 저장 |
| L3 | 평일 10:00·14:00·18:10 회차 → `ma_market_brief` 3행, 결정 행마다 `gate.macro`, ai_run/추적에서 브리프 단계 Perplexity 1회 |


---

## Act-1 (2026-11-30, 사용자 결정: Important + Minor 핵심 수정)

| 항목 | 처리 | 근거 |
|---|---|---|
| I-1 강도표 기준 | 수정 — `describe(snapshot, bars, basis)` 가 순위 기준 값을 인용, 집계 지수는 '순위 제외', 시장 지수 실패여도 중앙값 순위는 남음 | `test_i1_describe_uses_the_ranking_basis_and_survives_missing_market` |
| I-2 SC-6 문구 | 계획서 수정 — 브리프 단계 호출만 센다 | plan v0.2 |
| M-1 laggards | 수정 — `max(0, len - n)` | `test_m1_laggards_with_n_larger_than_ranked_rows` |
| M-3 조회 실패 | 수정 — `queries._brief` 가 예외를 로그 후 None | `test_m3_brief_lookup_failure_keeps_the_page` |
| M-4 실패 회차 비용 | 수정 — SCAN_FAILED 회차에 브리프 토큰·비용 기록 | `test_m4_failed_round_after_brief_keeps_brief_cost` |
| M-6 긴 요약 | 수정 — 2000자에서 자름 | `test_m6_long_summary_is_clipped_not_rejected` |
| M-2·M-5·M-7 | 이월 (설계 v0.6 기록) | — |
| 문서 갱신 | 계획 FR-07 코드명·§6.1 gate.macro·SC-2 정의 | plan v0.2 |

회귀: 백엔드 시장 분석 묶음 765 통과(+5), ruff 통과. 남은 SC: SC-1·2·6·7(평일 장중 module-8), SC-9(실브라우저).

## SC-9 실브라우저 확인 (2026-11-30, worktree 백엔드 8000 + 프론트 5173)

| 화면 | 결과 |
|---|---|
| 설정 › 시장 브리프 보정 | 모드 기록만 · 강도 기준 업종 중앙값 대비 · 20봉 · 상위/하위 3 표시 ✅ |
| 설정 › 역할별 에이전트 | "시장 브리프 · 미지정" 행 → "기본 에이전트 만들기" 결과 "시장 브리프: 새로 만듦", 나머지 11개 "그대로" ✅ |
| 대시보드 › 시장 브리프 카드 | 장중 미확정·기록만 배지, 코스피 −10.89%/코스닥 +0.30%, 강·약 업종(중앙값 대비 %p), 이벤트 5(중간), 테마 5, 요약 ✅ |
| 회차 상세 › 전체 업종 강도 | 46행, 제조 2행 "순위 제외" ✅. 발견: 서버 순서(업종 코드 순)로 나와 읽기 어려움 → 시장별 순위 순 정렬로 수정(테스트가 정렬 없이 실패함을 확인) |
| 판단 근거 › 보정 행 | 미확인 — 이 코드로 나온 매수 판단이 아직 없음(module-8 장중 회차에서 확인) |

브리프 생성 실측(회차 #215, 종목 분석 없이 브리프 단계만): 57.1초, LLM OK·검색 OK, 이벤트 5·테마 5 모두 필터 통과(dropped 0 — 날짜 표기 확장 덕분에 11-29 이벤트 유지), 토큰 7,838, 비용 $0.037. NFR "60초 이내"에 근접 — 장중 실측에서 다시 본다.
