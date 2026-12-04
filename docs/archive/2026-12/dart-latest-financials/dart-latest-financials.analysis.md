# dart-latest-financials Analysis Report

> **Analysis Type**: Gap Analysis (Design vs Implementation, 정적 분석)
>
> **Project**: sangplusbot (idt + agent_mcp/mcp-dart-server)
> **Analyst**: 배상규 (Claude 정적 분석 — gap-detector 에이전트가 30턴 한도에서 문서를 남기지 못해 직접 수행)
> **Date**: 2026-12-01
> **Design Doc**: [dart-latest-financials.design.md](../02-design/features/dart-latest-financials.design.md)
> **대상**: idt PR #180 (ea98032·9e536e9·5273132), agent_mcp PR #7 (0a43b7e)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 재무 근거가 최대 1년 가까이 늦어 매번 판단을 보류하는 문장이 붙고, F1·F3 가 지난 실적으로 판정된다 |
| **WHO** | 시장 분석 운영자(P2) — 종목 분석 보고서와 매수 판단 기록을 보고 진입을 검토하는 사람 |
| **RISK** | 분기 손익을 연간 기준(ROE 5% 등)에 그대로 대면 판정이 틀어진다. 누적·3개월·전년 말 비교가 섞이면 증감 해석이 틀린다 |
| **SUCCESS** | 12월 회차에서 3분기보고서가 근거에 들어감 100%, "분기보고서에서 확인" 류 보류 문장 0건, F1·F3 note 에 기간 표기 100%, 종목당 DART 호출 +1(내려가기 시 +2) 이내 |
| **SCOPE** | DART MCP 누적 금액 필드 → 보고서 선택 규칙(domain) → 근거 prefetch·증감 계산 → 재무 섹션·매수 지침 → 장중 회차 실측 |

---

## 1. 요약

| 항목 | 값 |
|---|---|
| Structural Match | 100% |
| Functional Depth | 97% |
| API Contract (MCP ↔ idt) | 100% |
| **Overall (정적, S×0.2 + F×0.4 + C×0.4)** | **98.8%** |
| Critical / Important gap | 0 / 0 |
| Minor gap | 3 |
| 런타임 확인 | module-6 대기 (SC-2~SC-5, SC-6 수기 대조) |

**전략 정합성**: 문제("연간 자료 기준" 문장 + 전년 사업보고서 고정 조회)의 두 원인을 모두 제거했다 — 조회 대상은 `filing_targets`, 문장은 지침 교체. 설계 결정(설계안 C, 누적 기준, 날짜 규칙+1단계, F1·F3 최신 기간·ROE 연간)이 모두 코드에 그대로 반영됐다.

---

## 2. 테스트 실행

| 대상 | 결과 |
|---|---|
| idt `test_filing_period.py` · `test_evidence.py` · `test_default_prompts.py` | 80 passed |
| idt `tests/application/market_analysis` | 353 passed |
| idt `tests/domain/market_analysis` | 390 passed |
| agent_mcp `mcp-dart-server/tests` | 74 passed |
| 넓은 회귀 (시장 분석 + agent_builder) | 2,234 passed / 1 failed — `test_create_agent_degraded_gate.py::test_gate_rejection_maps_to_422`, worktree 에 `.env` 가 없어 OpenAI 키가 빈 환경 문제. master 체크아웃에서 통과 |

---

## 3. Plan Success Criteria

| ID | 기준 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 경계 날짜 10개에서 기대값 | ✅ | `idt/tests/domain/market_analysis/test_filing_period.py` 파라미터 10건 + 연간 4건 통과 |
| SC-2 | 12월 회차 3분기보고서 반영 100% | ⏳ pending (runtime) | 계획 단계 보장: `test_plan_fetches_latest_filing_with_one_step_fallback` (2026-12-01 → q3) |
| SC-3 | "분기보고서에서 확인" 류 문장 0건 | ⏳ pending (runtime) | 원인 문장 제거·금지 문장 추가: `test_financial_section_uses_latest_filing_and_states_periods` |
| SC-4 | F1·F3 note 기간 표기 100% | ⏳ pending (runtime) | 지침 문구: `test_buy_judge_fundamentals_use_latest_period_and_annual_roe` |
| SC-5 | 종목당 DART 재무 호출 ≤ 3, prefetch +1초 이내 | ⏳ pending (runtime) | 구조상 연간 ≤2 + 최신 ≤2 = 최대 4회(둘 다 내려가는 1~3월·기한 직후). 아래 G-3 |
| SC-6 | 증감 기준이 보고서별로 나뉘고 직접 계산과 일치 | ✅ 단위 / ⏳ 수기 대조 | `test_interim_changes_use_cumulative_for_income_and_year_end_for_balance`(삼성전자 실호출 값), `test_interim_income_without_cumulative_is_skipped_except_q1` |
| SC-7 | 회귀 없음 | ✅ | §2 (환경 실패 1건 제외) |

---

## 4. Functional Requirements

| FR | 상태 | 근거 |
|---|:-:|---|
| FR-01 MCP 누적 2필드, 하위 호환 | ✅ | `mcp-dart-server/.../domain/models.py` 기본 None, `dart_gateway.py` `_financial_item`, `schemas/__init__.py`, `views.py`, 서버 페이로드 테스트 |
| FR-02 날짜 규칙 | ✅ | `filing_period.py` `_AVAILABLE_FROM`·`_ANNUAL_FROM`·`_latest_available` |
| FR-03 빈 결과 1단계 내려가기 | ✅ | `evidence.py` `run_prefetch.one` + `_has_no_items`, `latest_fallback` 이 연간과 같으면 None |
| FR-04 최신 = 연간이면 추가 호출 없음 | ✅ | `filing_targets` `_unless`, `test_plan_skips_latest_when_it_is_the_annual_report` |
| FR-05 기간별 증감·제목 | ✅ | `_amount_pair`·`_basis`·`_row_words`·`_render_financial_changes` |
| FR-06 연간 블록 유지 + 제목 표기 | ✅ | `test_render_annual_block_names_the_year` |
| FR-07 재무 섹션이 두 근거·기간 표기 | ✅ | `report.py` `SECTION_EVIDENCE` (최신 먼저), `default_prompts.py` 재무 섹션 |
| FR-08 F1·F3 최신 기간, ROE 연간 | ✅ | `default_prompts.py` 매수 판단 순서 1 |
| FR-09 최신 실패가 회차를 막지 않음 | ✅ | 오류·미제출 모두 한 줄 표시로 끝나고 연간 근거는 그대로 |
| FR-10 결산월 12월 아닌 종목 제외 | ✅ | 설계에서 방식 변경(재무상태 기준일 대조) — plan FR-10·design §6 에 기록됨. `_fiscal_mismatch`, `test_render_drops_latest_when_fiscal_year_is_not_december` |
| FR-11 연간도 1단계 내려가기 | ✅ | `annual_fallback`, `test_plan_fetches_latest_filing_with_one_step_fallback` |

---

## 5. Gap 목록

| # | 심각도 | 내용 | 위치 | 신뢰도 |
|---|---|---|---|:-:|
| G-1 | Minor | 설계 §10 "재호출 시 `logger.info`" 미구현. `run_prefetch` 에 logger 가 주입돼 있지 않다. 실제로 받은 보고서는 블록 제목(payload year·report)과 MCP 서버 호출 로그에 남는다 — 커밋 메시지에 명시 | `idt/src/application/market_analysis/evidence.py` `run_prefetch` | 95% |
| G-2 | Minor | "보고서 미제출" 한 줄 표시가 최신뿐 아니라 연간 근거에도 적용된다(설계 §6 은 최신만 기술). 동작은 더 일관되지만 설계 문서와 다르다 | `evidence.py` `_financial_notice`, `FINANCIAL_KEYS` | 95% |
| G-3 | Minor | NFR "종목당 DART 재무 호출 최대 3회" — 연간과 최신이 둘 다 내려가면 4회(1~3월, 기한 직후). 설계 §8.2 표에서 이미 둘 다 fallback 을 갖도록 정해 plan NFR 과 어긋난다. 실측(SC-5)에서 실제 빈도 확인 후 plan 수치를 4로 고치거나 유지 | plan §3.2, design §3.1 | 90% |

참고(갭 아님):
- 블록 제목 표기가 설계 예시("2026 3분기")와 달리 "2026 3분기보고서 (1~9월 누적)" — 설계 §3.1 `label()` 정의 범위 안.
- `plan_prefetch` 67줄로 40줄 규칙 초과 — master 에서 이미 72줄이었고 이번 변경으로 5줄 줄었다(기존 결함, 범위 밖).
- 직답 경로 테스트 픽스처의 `[근거 dart_financials]` 문자열은 레이블 형식이 유지돼 영향 없음.

---

## 6. Decision Record 확인

| 결정 | 출처 | 지켜졌나 |
|---|---|:-:|
| 최신 + 전년 연간 둘 다 | Plan (사용자) | ✅ |
| 분기 손익 = 누적 vs 전년 같은 기간 누적 | Plan (사용자) | ✅ |
| 날짜 규칙 + 1단계 앞 | Plan (사용자) | ✅ |
| F1·F3 최신 기간, ROE 연간만 | Plan (사용자) | ✅ |
| 설계안 C — domain 규칙 + `PrefetchCall.fallback_args` | Design Checkpoint 3 | ✅ |
| 증감은 코드가 계산 | 기존 결정(module-10 실측) | ✅ |

---

## 7. 런타임 확인 계획 (module-6)

1. agent_mcp #7 머지 → DART MCP(8011) 재빌드
2. idt #180 머지 → 백엔드 재시작 → 재무 섹션·매수 지침 '기본 지침으로 바꾸기' (`prompt_chars` 1237 · 2903)
3. 평일 장중 회차 1회 이상:
   - SC-2: 종목별 `dart_financials_latest` 블록 제목이 "2026 3분기보고서"인 비율
   - SC-3: 재무 섹션·매수 판단 텍스트에서 "분기보고서", "확인해야" 검색
   - SC-4: 매수 판단 F1·F3 note 의 기간 표기
   - SC-5: MCP 서버 로그의 `get_financials` 호출 수(종목당), prefetch 소요
   - SC-6: 2종목 증감 수기 대조
4. G-3: 실측 호출 수로 plan NFR 수치 확정

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-01 | 정적 분석 (런타임 module-6 대기) | 배상규 |
| 0.2 | 2026-12-01 | Checkpoint 5: G-1~G-3 은 코드 그대로, plan·design 문서를 실제 동작에 맞춤 (G-3 수치는 실측 후 확정) | 배상규 |
