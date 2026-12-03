# ma-journal-recall Completion Report

> **Feature**: ma-journal-recall (prism 비교 문서 §4 후보 8 — 매매일지 기억)
> **Date**: 2026-12-02
> **Author**: 배상규
> **Code**: worktree `wt/ma-journal-recall` (미커밋, base 8e1a988)
> **Docs**: Plan v0.1 · Design v0.3 · Analysis v0.2

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 청산 저널에서 비슷한 과거 거래를 최대 3건 골라 매수·매도 판단 참고 자료에 사실로만 넣는다 |
| 기간 | 2026-12-02 (Plan → Design → Do 4모듈 → Check → Act-1) |
| 범위 | 백엔드(도메인 고르기·응용 블록·새 포트·저장소 조회·매수/매도 판단 연결·지침 2문장·설정·V113) + 프론트(설정 모드·판단 근거 줄) |

### 1.2 Results Summary

| 항목 | 값 |
|---|---|
| 일치율 | 97.8% → **100%** (Act-1, 정적) |
| Success Criteria | 5/6 충족, SC-6 장중 실측 이월 |
| 테스트 | 백엔드 시장 분석·DB 1149 passed, 프론트 MarketAnalysis·utils·types 541 passed(Act-1 후 utils·과거 거래 457 재확인) |
| 커버리지 | `journal_recall.py` 100%, `journal_recall_check.py` 100% |
| 마이그레이션 | V113 (`ma_setting.journal_recall_mode`, 기본 shadow) — 로컬 적용됨 |
| 지침 | 매수 3024→3081자, 매도 1626→1683자 (배포 후 둘 다 초기화 필요) |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 청산마다 저널을 쓰지만 판단은 저널을 보지 않았다. 과거 경험은 원칙으로 바뀌어 운영자가 켜야만 판단에 닿았다(로컬 원칙 9개 모두 비활성) |
| **Solution** | 저널을 같은 종목 3 · 같은 섹터 2 · 같은 진입 체제 1 점수로 골라(동점은 최근 청산 순, 최대 3건) `[비슷한 과거 거래]` 블록에 청산일·종목·진입 체제·청산 사유·수익률·보유일·한 줄 요약·교훈 2개를 넣는다. 지침에는 "참고 사례이며 규칙으로 따르지 않는다" 한 문장. 모드 off/shadow/on, 기본 shadow 는 고른 결과만 `gate.journal_recall` 에 남긴다 |
| **Function/UX Effect** | 로컬 재현: 강한 하락·다른 종목 매수 → HC홈센타 '같은 체제', 삼성전자 → [E2E] 삼성전자 '같은 종목', 강세 → 없음. 판단 근거에 `과거 거래 — 2건 (같은 종목 1·같은 체제 1) · 기록만` 한 줄, 설정 탭에 모드 카드 |
| **Core Value** | 사례(사실)와 규칙(원칙)을 나눠, 원칙을 켜지 않아도 과거 거래가 판단에 닿을 길을 만들었다. LLM 입력을 바꾸는 기능이라 shadow 로 고르는 품질부터 본다 |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 고르기 표 | ✅ | `test_journal_recall.py` R1 (종목 우선·섹터 없음·점수 0 제외·동점 최근 순·3건 상한) |
| SC-2 shadow 입력 불변 | ✅ | 매수 jr2, 매도 `test_s1_shadow_input_equals_off_input` (Act-1) |
| SC-3 on 블록 | ✅ | jr3(매수 위치), s1_on(매도 위치), R2 문구(사실만·3건) |
| SC-4 로컬 재현 | ✅ | 위 세 경우 |
| SC-5 회귀·계약·지침 길이 | ✅ | 백엔드 1149·프론트 541, 지침 길이 기대값 갱신 |
| SC-6 장중 shadow 실측 | ⏸ | 이월 — 회차 기록으로 고른 사례의 관련성 확인 |

**Success Rate: 5/6 (SC-6 계획상 이월 허용)**

## 1.5 Decision Record Summary

| 결정 | 근거 | 결과 |
|---|---|---|
| 사례는 사실만, 규칙은 원칙 | 교훈이 지시처럼 읽혀 판단을 끌고 갈 위험 | 블록에 지시 문장 없음, 지침 한 문장으로 "참고 사례" 명시 |
| 같은 종목 > 섹터 > 체제 | 단순하고 설명 가능한 매칭(임베딩 범위 밖) | 점수 3·2·1, 매칭 이유를 gate 에 기록 |
| 매수·매도 둘 다 | 보유 판단에도 과거 손절 경험이 유효 | 매수는 판단마다 1회, 매도는 회차당 1회 조회 |
| V113 모드, 기본 shadow | 표본 2건 — 고르는 품질 먼저 확인 | off·shadow LLM 입력 불변(테스트로 보장) |
| Design C안 + 새 포트 `JournalRecallReader` | 기존 `JournalRepository` 재사용, 도메인/응용 분리 | 저장소 하나를 저널 쓰기·조회가 공유 |
| 대상 체제 없으면 체제 매칭 안 함 (Act-1) | 매수·매도 동작 일치 | 진입 판단의 neutral 기본값과 분리 |

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-journal-recall.plan.md` |
| Design | `docs/02-design/features/ma-journal-recall.design.md` |
| Analysis | `docs/03-analysis/ma-journal-recall.analysis.md` |
| 출발점 | `docs/research/prism-insight-comparison.md` §4-8 |

## 3. Completed Items

### 3.1 Functional Requirements

| FR | 상태 | 비고 |
|---|:-:|---|
| FR-01 점수·상한 | ✅ | 섹터·체제는 양쪽 값이 있을 때만 |
| FR-02 매수·매도 입력 | ✅ | 저장소가 `status=closed` 만 읽어 보유 중 포지션 제외 |
| FR-03 블록 줄 | ✅ | KST 청산일, 한 줄 요약 120자·교훈 80자×2 자름 |
| FR-04 모드 | ✅ | off 조회 없음 · shadow 기록 · on 기록+블록 |
| FR-05 gate 기록 | ✅ | `{mode, candidates, picked:[{journal_id, symbol, score, match}]}` |
| FR-06 조회 실패 | ✅ | 경고 로그, `{mode, error: "저널 조회 실패"}`, 판단 계속 |
| FR-07 지침 | ✅ | 매수·매도 각 한 문장 |
| FR-08 설정·화면 | ✅ | 설정 카드(끔·기록만·적용), 판단 근거 한 줄 |

### 3.2 Non-Functional

- 진입·청산 판정은 모든 모드에서 불변. off·shadow 에서 LLM 입력 불변.
- 조회는 매수 판단마다 1회(후보 50건), 매도 회차당 1회.
- 새 함수 40줄·if 2단계 이내, 도메인은 도메인만 import.

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 신규 | `domain/market_analysis/journal_recall.py`, `application/market_analysis/journal_recall_check.py`, `V113__ma_setting_journal_recall_mode.sql`, 테스트 3개(`test_journal_recall.py`·`test_journal_recall_check.py`·`test_journal_recall_sell.py`), `journalRecall.test.tsx` |
| 수정(백엔드) | `ports.py`(`JournalRecallReader`), `journal_repository.py`(`recall_cases`·`_lessons`), `judgement.py`, `positions.py`, `default_prompts.py`, `market_analysis_di.py`, 설정 4계층·라우터 |
| 수정(프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`(`decisionJournalRecallNote`), `SettingsTab.tsx`, `DecisionEvidence.tsx`, 목 데이터 |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 |
|---|---|
| SC-6 장중 shadow 실측 | 회차 기록에서 고른 사례가 판단과 관련 있는지 표본 확인 |
| on 전환 판단 | 교훈 문장이 지시처럼 읽히는지 실측 후 운영자 결정 |
| 매수 판단 실패 경로 기록 | JUDGE_FAILED·PARSE_FAILED 경로엔 gate 기록이 없음(재진입·재무 게이트와 같은 방식) — 표본 해석 때 감안 |

### 4.2 On Hold

- 임베딩 유사도·태그 매칭, 원칙 자동 활성화, 섹터 없는 과거 포지션 섹터 채우기.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 100% | 100% | **100%** (Act-1 후, 정적) |

### 5.2 Resolved Issues (Act-1)

| # | 내용 |
|---|---|
| G-1 | 매도 off·shadow 참고 자료 비교 테스트 |
| G-2 | 교훈 JSON 이 리스트일 때만 문자열 항목 사용 |
| G-3 | 프론트 기존 JSDoc 위치 복원 |
| G-4 | 저장소 서식 정리 |
| G-5 | 매수에서 대상 체제 없음은 체제 매칭 안 함 |
| G-6 | Design §3.5 라벨 출처 정정 |

## 6. Lessons Learned

### 6.1 Keep
- off·shadow 입력 불변을 "코드상 보장"에 두지 않고 매수·매도 모두 비교 테스트로 묶었다.
- 매수·매도가 같은 응용 헬퍼(`recall_enabled`·`load_cases`·`check_journal_recall`)를 써서 모드·실패 처리가 한 곳에 있다.

### 6.2 Problem
- 매수 쪽에서 진입 판단용으로 만든 `Regime`(없으면 NEUTRAL)을 그대로 넘겨 매도와 매칭 기준이 어긋났다. 기본값이 들어간 값을 다른 용도에 재사용하면 의미가 바뀐다.
- 저장소 JSON 컬럼을 `or []` 로만 받아 문자열이면 글자 단위로 쪼개질 수 있었다.

### 6.3 Try
- 판단 입력에 기존 변수를 재사용할 때 기본값 대체가 들어갔는지 먼저 확인한다.
- JSON 컬럼을 읽을 땐 타입을 확인하는 작은 함수를 둔다.

## 7. Process Improvement Suggestions

- 판단 gate 기록이 넷(재진입·재무·과거 거래·공시)으로 늘었다. 판단 근거 화면의 줄이 많아지면 접기·묶기를 검토한다.

## 8. Next Steps

### 8.1 Immediate
1. 커밋·PR (idt + idt_front, 한 PR).
2. 배포 순서: **V113 → 백엔드 → 프론트 → 매수·매도 지침 초기화(3081·1683자)**.

### 8.2 Next PDCA Cycle
- SC-6 실측 후 on 전환 여부 결정.
- 청산 표본이 쌓이면 섹터 매칭이 실제로 쓰이는지 확인.

## 9. Changelog

### v1.0.0 (2026-12-02)
- 추가: 비슷한 과거 거래(매매일지) — 모드 off/shadow/on(기본 shadow), `gate.journal_recall`, on 이면 매수·매도 참고 자료에 `[비슷한 과거 거래]` 블록, 설정 카드, 판단 근거 줄.
- 변경: 매수·매도 기본 지침에 한 문장씩.
- DB: V113 `ma_setting.journal_recall_mode`.

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-02 | 완료 보고 — 100%, SC 5/6(SC-6 이월) | 배상규 |
