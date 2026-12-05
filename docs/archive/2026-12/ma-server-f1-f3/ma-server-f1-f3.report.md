# ma-server-f1-f3 Completion Report

> **Summary**: 매수 판단의 재무 확인 중 F1(수익성)·F3(성장성)을 서버가 DART 손익으로 판정한다. 기본은 shadow(기록만)이고, live 로 바꾸면 LLM 값을 서버 값으로 덮어써 재무 게이트까지 서버 값을 쓴다. F2 서버 판정과 같은 순서·같은 모드 체계이며 기록은 새 키 `gate.fundamental_f13` 에 남긴다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-04
> **Status**: Completed (미커밋 — PR 대기)
> **Plan / Design / Analysis**: [plan](../01-plan/features/ma-server-f1-f3.plan.md) · [design v0.2](../02-design/features/ma-server-f1-f3.design.md) · [analysis v0.2](../03-analysis/ma-server-f1-f3.analysis.md)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | ma-server-f1-f3 (prism 비교 문서 §4.2 후보 A) |
| 발견 경위 | 실회차 536 에서 LLM 이 "연간 ROE 데이터 없음"으로 F3 를 판정하지 못함 — 근거에 숫자가 있는데도 |
| 기간 | 2026-12-04 |
| 변경 규모 | 32파일(신규 domain 1·V117·테스트 2, 수정 domain 4·application 4·infra 2·API 1·프론트 6·테스트 8), 약 +700줄 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 97.9% → Act-1 → **98.6%** |
| Success Criteria | **7/8 충족** (SC-6 화면 확인만 남음) |
| 반복 | Act-1 (함수 분리·금융업 근거 문구) |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | F1·F3 는 숫자로 정해지는 항목인데 LLM 이 판정했다. 근거를 놓치면 no_data, 3개월 값과 누적 값을 섞으면 틀린 판정이 나고, 약세장 재무 게이트가 그 값을 그대로 썼다. |
| **Solution** | domain `fundamental_server.py` 가 판정한다 — F1 은 최신 누적 영업이익(없으면 연간) > 0, F3 는 누적 매출 증가(없으면 연간 대 전기) 또는 연간 ROE ≥ `min_roe_pct`(기본 5%), 금융업은 ROE 만. 손익은 이미 받은 DART 근거에서 꺼내고(추가 호출 0), 근거 블록과 같은 누적 기준 함수를 쓴다. |
| **Function/UX Effect** | 31종목 재현에서 판정 가능 F1·F3 각 **30/31(96.8%)**, 수기 대조 5종목 불일치 0. 실회차 597 매수 3건 모두 shadow 기록, 서버=LLM. 설정 탭에서 끔·기록만·적용을 고르고, 판단 근거에 서버 F1·F3 한 줄, 판단표에 'F1·F3 서버 판정' 행(LLM 과 다름·서버 fail 수). |
| **Core Value** | 운영자(P2)가 기록을 보고 live 를 켜면 재무 확인의 숫자 항목은 코드가 계산한 값으로 고정된다. 지금은 프롬프트·판단을 바꾸지 않고 비교 기록만 쌓는다. |

---

## 2. Key Decisions & Outcomes

| 단계 | 결정 | 따름 | 결과 |
|---|---|:-:|---|
| Plan | 전용 모드 하나(`fundamental_server_mode`, F2 모드와 별개), 기본 shadow | ✅ | V117, 판단표에서 F2 와 따로 셈 |
| Plan | F1 = 최신 영업이익 > 0(없으면 연간) | ✅ | 누적 값만 사용(1분기는 3개월=누적) |
| Plan | F3 = 누적 매출 증가 OR 연간 ROE ≥ 5% | ✅ | 매출 20·ROE 7건으로 통과 판정 |
| Plan | 금융업은 F3 ROE 만 | ✅ | F2 판별 재사용 — 지주(KB·신한)는 일반 분류, 매출액이 없어 결과적으로 ROE |
| Design | C안(새 모듈 + F2 패턴, F2 코드 불변) | ✅ | F2 기록 형식·테스트 무변경 |
| Design | 기록 키 분리 `gate.fundamental_f13` (Plan FR-07 변경) | ✅ | 기존 F2 기록·판단표 규칙 호환 |
| Do | 손익 묶음을 프롬프트 JSON 에서 제외 | ✅ | shadow 에서 프롬프트 불변(테스트로 고정) |
| Do | 매출 감소 + ROE 불명 = no_data | ✅ | "OR" 규칙상 정할 수 없음을 그대로 표시 |

---

## 3. Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 규칙 단위 테스트 | ✅ | domain 29건 |
| SC-2 | 판정 가능 F1 ≥ 95%, F3 ≥ 90% | ✅ | 96.8% / 96.8% |
| SC-3 | 수기 대조 불일치 0 | ✅ | 5종목 |
| SC-4 | off·shadow 판단 불변, 기록 100% | ✅ | 테스트 + 회차 597 3/3 |
| SC-5 | live 덮어쓰기·[판단 사실]·재무 게이트 | ✅ | `FUNDAMENTAL_GATE(F1, strong_bear)` |
| SC-6 | 판단표 F1·F3 행 | ⚠️ | 테스트 통과, 실제 화면 미확인 |
| SC-7 | 실회차 shadow 기록 | ✅ | 회차 597 |
| SC-8 | 회귀 없음 | ✅ | 백엔드 신규 실패 0(63 = 기준 57 + blueprint 6), 프론트 10/5파일 = 기준 |

---

## 4. 구현 결과

| 층 | 파일 | 내용 |
|---|---|---|
| Domain | `fundamental_server.py` (신규) | `EarningsFacts`·`Amounts`·`ServerCheck`, `server_f1`·`server_f3`·`annual_roe`·`account_kind`·`format_won` |
| Domain | `judgement_facts.py` | `min_roe_pct`(0~100), `JudgementFacts.earnings`(to_dict 제외) |
| Domain | `setting.py`·`setting_validation.py` | `fundamental_server_mode` |
| Domain | `shadow_review.py` | `DeviceKind.F13`, 장치 `fundamental_f13`(detail `f1_fail`·`f3_fail`) |
| Application | `facts.py` | `_earnings`·`_income`(계정 종류별 첫 줄) |
| Application | `evidence.py` | `filing_of`·`amount_pair` 공개(이름만) |
| Application | `judgement.py` | `_server_f13`·`_f13_record`·`_f13_item`, `reconcile(f13_mode)` |
| Application | `criteria_block.py` | live 때 `f13_lines` |
| Infra | V117, `models.py`, `repositories.py` | 컬럼·매핑 |
| API | `market_analysis_router.py` | 설정 요청·응답 |
| Front | `types`·`utils`·`SettingsTab`·`DecisionEvidence`·`DeviceTable`·mocks | 카드·근거 줄·판단표 |

---

## 5. 배포·운영

- 순서: **V117 → 백엔드 → 프론트**. 지침 변경 없음(초기화 불필요). MCP 변경 없음.
- 로컬 DB 에 V117 적용됨(재적용 금지).
- 기본 shadow 라 배포 직후 판단은 바뀌지 않는다. live 전환은 판단표 표본 20건 이상, 'LLM 과 다름'·'서버 fail' 수를 본 뒤.

## 6. 이월

| 항목 | 내용 |
|---|---|
| G-3 / SC-6 | 판단표 F1·F3 행 실제 화면 확인 |
| live 결정 | shadow 기록 20건 이상 쌓인 뒤 불일치·새 fail 수로 판단 |
| 지주사 표시 | KB·신한처럼 매출액 없는 지주는 ROE 로 판정되지만 근거에 '금융업' 머리말이 없다(F2 판별 기준대로) |
| 계정 별칭 | `수익(매출액)`·`영업수익` 은 실측 31종목에 없어 넣지 않음 — 표본이 넓어지면 재확인 |

## 7. 학습 포인트

- 판단 사실(`JudgementFacts.to_dict`)은 곧 프롬프트다. 서버 판정용 재료를 실을 때는 직렬화에서 빼야 shadow 가 정말 "기록만"이 된다.
- 근거 블록의 누적 비교 함수를 재사용해 판정 기준과 화면에 보이는 증감률이 같은 계산에서 나온다 — 실회차에서 서버 근거와 LLM 문장의 숫자가 일치했다.
- 서버 기동 위치가 다르면 새 코드가 안 올라온다. 설정 응답에 새 키가 있는지로 먼저 확인했다.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-04 | 완료 보고서 | 배상규 |
