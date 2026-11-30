# macro-sector-brief Completion Report

> **Summary**: 시장 분석 회차마다 업종 강도표(코드)와 리스크·테마(빌더 에이전트)를 묶은 시장 브리프를 만들고, 매수 판단에 −1/0/+1 보정을 기록(shadow)하는 기능을 구현했다.
>
> **Project**: sangplusbot (Agent Builder) — idt · idt_front
> **Author**: 배상규
> **Date**: 2026-11-30
> **Status**: 구현·Check 완료, 평일 장중 실측(module-8) 남음 — 미커밋, worktree `../wt/macro-sector-brief`
> **Base**: origin/master 243da72 (PR #164·#165 포함)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | macro-sector-brief (시장 브리프 · 업종 강도 보정) |
| Start Date | 2026-11-30 (prism-insight 비교 조사에서 출발) |
| End Date | 2026-11-30 (구현·Check·화면 확인) |
| Duration | 1일, 세션 5회 (module-1~7 + Check/Act-1 + 화면 확인) |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| Match Rate | 94.2% (Structural 97 · Functional 93 · Contract 94, 정적) → Act-1 로 Important 1·Minor 4 수정 |
| 성공 기준 | 9개 중 충족 4 · 부분 3 · 실측 대기 2 |
| 테스트 | 백엔드 시장 분석 묶음 765 통과, 프론트 시장 분석 75 통과, tsc 기준선 212 그대로(새 오류 0), ruff·eslint 0 |
| 실측 | KIS 업종 지수 48회 15.7초(46/46 순위), Perplexity 실왕복 7.8초 $0.0043, 브리프 단계 1회 57.1초 $0.037 |
| DB | V108 (`ma_market_brief` + `ma_setting` macro 5컬럼) — 로컬 적용 |

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 매수 판단이 종목 하나만 보고, 그날 어느 업종이 강한지·어떤 리스크가 어느 업종을 때리는지가 점수에 없었다. |
| **Solution** | 회차마다 코스피·코스닥 46개 업종 지수로 강도 순위를 코드가 계산하고(기본은 업종 중앙값 대비), 서버가 Perplexity 를 1회 호출한 원문으로 `market_brief` 에이전트가 리스크·테마를 정리한다. LLM 출력은 허용 업종명·심각도·검색 원문에 적힌 날짜로 거른다. |
| **Function/UX Effect** | 실측 브리프 1건: 순위 44/44, 이벤트 5·테마 5 모두 필터 통과, 57초·$0.037. 대시보드 카드·회차 상세 강도표(순위 순)·설정 카드를 실브라우저로 확인. 판단마다 `gate.macro` 에 보정값·근거 코드·"적용했다면 통과했을지"가 남는다. |
| **Core Value** | 가점은 재현 가능한 지수 계산으로만, 뉴스성 악재는 감점에만 쓴다. shadow 에서는 실제 진입 게이트가 사유 문자열까지 기존과 같아(테스트 고정) 기록을 보고 live 전환을 판단할 수 있다. |

---

## 1.4 Success Criteria Final Status

| # | Criteria (Plan v0.2) | Status | Evidence |
|---|---|:---:|---|
| SC-1 | KIS 정상 회차에서 브리프 100% 생성 | ⏳ 실측 대기 | 코드상 LLM·검색 실패여도 강도표 브리프 저장(`application/market_analysis/macro_brief.py` `_build`), 실제 회차 미실행 |
| SC-2 | 강도 확정 90%+ (순위 대상 44개, PROVISIONAL 포함) | ⚠️ 부분 | 2026-11-30 실측 2회 모두 44/44(100%) — 장중 회차 3회 실측은 module-8 |
| SC-3 | shadow 진입 결정 = 기존 | ✅ | `test_d9_zero_adjustment_keeps_the_old_result`, `test_a8_shadow_gate_matches_the_no_brief_gate` |
| SC-4 | 목록 밖 업종명 100% 버림 | ✅ | `test_d8_unknown_sector_names_are_dropped_one_by_one`, 실측 브리프 dropped 0 |
| SC-5 | 브리프 실패해도 회차 done, NO_BRIEF | ✅ | `test_a5_unexpected_error_is_absorbed`, `test_a5_timeout_is_absorbed`, `test_missing_brief_records_no_brief` |
| SC-6 | 브리프 단계 Perplexity ≤1/회차 | ⚠️ 부분 | 코드상 최대 1회(`test_a4_research_is_called_exactly_once`), 실측 브리프 1회 호출 — 전체 회차 실측은 module-8 |
| SC-7 | 장중 3회차 실측·보정 분포 | ⏳ 실측 대기 | 기록 구조(`gate.macro.would_pass/actual_pass`) 준비됨 |
| SC-8 | live 는 effective_score, 추세 게이트는 +1 차단 | ✅ | `test_a8_live_minus_one_blocks_entry`, `test_a8_live_plus_one_lifts_entry`, `test_d5_trend_gate_blocks_plus` |
| SC-9 | 화면(브리프 카드·보정 행·설정) | ⚠️ 부분 | 실브라우저: 설정 카드·역할 표·대시보드 카드·회차 강도표 ✅, 판단 근거 보정 행은 이 코드로 나온 매수 판단이 없어 미확인 |

**Success Rate**: 4/9 충족, 3/9 부분, 2/9 실측 대기 (코드로 보장할 수 있는 기준은 모두 충족)

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|---|---|:---:|---|
| [사용자] | 매크로·주도 섹터 층을 가장 먼저 (prism 비교 후) | ✅ | 이 기능 |
| [Plan] | 업종지수 계산 + LLM 보강, 쓰임새는 매수 점수 보정만, 회차마다, shadow 시작 | ✅ | 후보 선정·섹션 참고 자료는 그대로 |
| [Plan] | +1 은 코드, −1 은 코드 또는 LLM(high), 겹치면 −1 | ✅ | `MacroAdjustmentPolicy` 10단계 |
| [Plan] | 새 빌더 역할 `market_brief` | ✅ | 부트스트랩이 빠진 역할만 생성(화면 확인) |
| [Design] | Option C — 새 테이블 + `gate.macro` JSON | ✅ | `ma_decision` 스키마 변경 0 |
| [Design] | LLM 에 검색 도구를 주지 않고 서버가 1회 호출 | ✅ | SC-6 을 코드로 보장 |
| [Design §12 O1] | 시장 대비·중앙값 대비 둘 다 저장, 기본 median | ✅ | 실측에서 KOSPI 가 전기·전자에 끌려 22/24 업종이 "시장보다 강함" → 중앙값 기준으로 상·하위가 고르게 나옴 |
| [Design §12 O2] | 집계 지수 '제조'는 순위·중앙값에서 제외 | ✅ | 화면 "순위 제외" |
| [Do 실측] | 검색 원문 날짜 표기 확장('11월 26일' 등) | ✅ | 실측 브리프에서 11-29 이벤트 유지(dropped 0) |
| [Check] | Important + Minor 핵심 수정 | ✅ | I-1·M-1·M-3·M-4·M-6 수정, M-2·M-5·M-7 이월 |

---

## 2. Related Documents

| Phase | Document | Status |
|---|---|---|
| Plan | [macro-sector-brief.plan.md](../01-plan/features/macro-sector-brief.plan.md) v0.2 | ✅ |
| Design | [macro-sector-brief.design.md](../02-design/features/macro-sector-brief.design.md) v0.6 | ✅ |
| Check | [macro-sector-brief.analysis.md](../03-analysis/macro-sector-brief.analysis.md) (Act-1·SC-9 포함) | ✅ |
| Report | 이 문서 | ✅ |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | Requirement | Status | Notes |
|---|---|---|---|
| FR-01 | 체제 직후 업종 강도·시장별 순위 | ✅ | 기준 median 기본(O1) |
| FR-02 | 동시 호출 상한·부분 실패 | ✅ | 상한 8, 실측 15.7초 |
| FR-03 | 지수 봉 재사용 | ✅ | `reuse_index_bars`, 실패한 지수는 다시 조회 |
| FR-04 | market_brief 역할·검색 1회 | ✅ | 검색은 서버가(설계 결정) |
| FR-05 | 업종명·심각도·날짜 필터, 보조 추출 | ✅ | 날짜 표기 확장 |
| FR-06 | 미매핑·실패 시 강도표 브리프 | ✅ | 미매핑이면 검색도 생략 |
| FR-07 | 도메인 순수 보정 + 근거 코드 7종 | ✅ | |
| FR-08 | 결정 행 기록 | ✅ | `gate.macro` |
| FR-09 | off/shadow/live | ✅ | |
| FR-10 | 설정 API·화면·검증 | ✅ | `macro_basis` 포함 5필드 |
| FR-11 | 회차 상세·대시보드 brief | ✅ | 조회 실패는 brief=null(M-3) |
| FR-12 | 화면 3곳 | ✅ | 보정 행은 실데이터 미확인 |
| FR-13 | 빠진 역할만 생성 | ✅ | 화면에서 확인 |
| FR-14 | 브리프 비용 회차 합산 | ⚠️ | 정상·스캔 실패 회차 반영, 예외·시간 초과 시 유실(M-5 이월) |

### 3.2 Non-Functional Requirements

| Item | Target | Achieved | Status |
|---|---|---|---|
| 비용 | Perplexity 브리프 단계 회차당 1회 | 코드 보장, 실측 1회 | ✅ |
| 지연 | 브리프 단계 60초 이내 | 57.1초(1회 실측) | ⚠️ 여유 적음 — 장중 재측정 |
| 격리 | 시장 분석 밖 코어 변경 0 | `src/api/market_analysis_di.py`·`market_analysis_router.py` 만 | ✅ |
| 지침 상한 | 4,000자 이하 | 1,122자 | ✅ |
| 재현성 | 같은 입력 같은 보정 | 도메인 순수 함수 + 테스트 | ✅ |
| DDL COMMENT | 전 컬럼 | `test_migration_ddl_comments` 통과 | ✅ |

### 3.3 Deliverables

| Deliverable | Location |
|---|---|
| 도메인 | `idt/src/domain/market_analysis/macro_brief.py` (+ account·setting·setting_validation·report·value_objects 수정) |
| 애플리케이션 | `sector_strength.py`, `macro_brief.py` (+ round_runner·judgement·evidence·pipeline·queries·default_prompts·verdict_parser·ports 수정) |
| 인프라 | `brief_repository.py` (+ models·repositories 수정) |
| API·DI | `market_analysis_router.py`, `market_analysis_di.py` |
| DB | `idt/db/migration/V108__ma_market_brief.sql` |
| 프론트 | `MarketBriefCard.tsx` (+ DashboardTab·RoundsTab·DecisionEvidence·SettingsTab·types·utils·mocks) |
| 테스트 | 백엔드 새 파일 5 + 기존 11 파일 추가, 프론트 `macroBrief.test.tsx` + utils 테스트 |

---

## 4. Incomplete Items

### 4.1 Carried Over

| Item | Reason | Priority |
|---|---|---|
| module-8 평일 장중 3회차 실측 (SC-1·2·6·7, 보정 분포, 판단 근거 보정 행) | 장중 회차 필요 | High |
| 브리프 단계 지연(57초)이 시간 제한 90초·NFR 60초에 근접 | 1회 실측 — 장중 재측정 후 판단 | Medium |
| M-5 예외·시간 초과 시 이미 쓴 비용 유실 | 설계상 허용, 집계 정확도 문제 | Low |
| M-2 brief `created_at` | 카드는 trade_date 로 충분 | Low |
| M-7 API 수준 테스트(회차 상세 TestClient, macro_mode 422) | 하위 계층 테스트로 덮임 | Low |
| live 전환 판단 | shadow 기록 누적 후 | 다음 사이클 |
| prism 비교의 나머지 영역(매도 공시 점검, 같은 종목 반복 손절, 업종별 F 기준 등) | 범위 밖 | 다음 사이클 후보 |

### 4.2 운영·배포 메모

- 배포 순서: V107(사이드바, master 포함) → **V108** → 백엔드 → 프론트. 배포 후 설정 › 역할별 에이전트에서 "기본 에이전트 만들기"로 `market_brief` 를 만든다(안 만들면 강도표만으로 브리프 — 회차는 정상).
- 로컬 DB: V108 전체 + 추가 컬럼 2개 적용됨, `[시장 분석] 시장 브리프` 에이전트 생성됨, 회차 #215 에 브리프 id=1.

---

## 5. Lessons Learned

### 5.1 What Went Well

- 판정은 코드, 글은 에이전트라는 기존 구조를 그대로 써서 LLM 이 가점에 직접 개입하지 않게 했다.
- 실측을 구현 중간(module-3·4)에 넣어 설계에 없던 문제 2개를 일찍 찾았다: 시가총액 지수 쏠림(O1), 검색 원문의 한국어 날짜 표기.
- shadow 동일성을 사유 문자열까지 테스트로 고정해 live 전환 전 기록만 쌓는 경로를 안전하게 만들었다.

### 5.2 What Needs Improvement

- 처음 쓴 테스트 2건이 우연히 통과했다(M-1 의 n=10, 강도표 정렬 목 데이터). 결함이 드러나는 입력인지 먼저 확인해야 한다.
- 셸 히어독으로 한글·`\n` 지침을 쓰다 문자열이 깨졌다(메모리에 있던 함정). 코드 삽입은 Write 로 만든 스크립트로 한다.
- DDL COMMENT 안의 쉼표를 검사기가 컬럼 구분으로 읽었다.

### 5.3 What to Try Next

- 화면 확인을 Check 전에 한 번 넣는다 — 강도표 정렬 문제는 단위 테스트로는 보이지 않았다.

---

## 6. Next Steps

1. 평일 장중 회차 실측(module-8) — SC-1·2·6·7, 판단 근거 보정 행, 브리프 단계 지연
2. 커밋·PR (실측 전 먼저 올리고 실측 결과를 보고서에 덧붙이거나, 실측 후 한 번에)
3. 머지 후 `/pdca archive macro-sector-brief`

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-11-30 | 완료 보고서 — module-1~7, Check 94.2%, Act-1, SC-9 화면 확인 반영. module-8 실측 결과는 추가 예정 | 배상규 |

---

## 7. module-8 실측 (1차, 2026-11-30 장 마감 후) 및 지연 수정

### 7.1 회차 실측

| 항목 | 결과 |
|---|---|
| 대상 | 회차 #271 (17:06 수동, close) — #270(16:27)은 PR #166 머지 전 코드로 실행되어 브리프 없음 |
| SC-1 브리프 생성 | 1/1 (3회차 기준 미달 — 평일 장중 추가 필요) |
| SC-2 강도 확정 | 44/44 (100%), LLM·검색 OK, 필터 dropped 0 |
| SC-6 브리프 단계 Perplexity | 1회 (코드 보장 + 브리프 1건·LLM 1회 기록) |
| SC-7 보정 분포 | 매수 판단 3건: +1(강도 상위, 오락·문화) · −1(고위험 이벤트, 유통) · 0. 보정을 적용했다면 결과가 바뀌었을 판단 0건 |
| SC-9 판단 근거 보정 행 | 관심종목 화면에서 3건 모두 표시 확인 |
| 브리프 단계 지연 | 회차 시작 → 브리프 저장 67초 (NFR 60초 초과) |
| 비용 | 브리프 $0.069 (회차 $1.67 의 약 4%) |

### 7.2 지연 수정 (fix/macro-brief-latency)

- 검색(Perplexity)을 지수 46+2개 조회와 동시에 실행 (검색은 강도표가 필요 없다)
- 지수 조회 동시 호출 상한 8 → 12
- 재측정(브리프 단계만, 회차 #270 에 브리프 id=3): **32.8초**, 순위 44/44, KIS 호출 한도 오류 0, 비용 $0.060

### 7.3 남은 관찰

- 심각도 high 가 넓게 붙는다 — 두 번 모두 "기준금리 인상"을 high 로 매기고 피해 업종 5개(금융·보험·부동산·건설·유통)를 잡아 유통 종목에 −1. 정책성 뉴스(증안펀드)도 high 로 분류됨. live 전환 전 high 기준(원문 업종명 확인 또는 이벤트당 업종 수 제한) 검토 필요.
- 장 마감 후(17:06) 회차에서도 지수·종목 봉이 모두 '미확정'으로 표시 — 이 기능 이전부터의 KIS 데이터 표시 문제로 보이며 범위 밖.
- 평일 장중 10:00·14:00·18:10 회차로 SC-1·SC-7 표본 보강 필요.
