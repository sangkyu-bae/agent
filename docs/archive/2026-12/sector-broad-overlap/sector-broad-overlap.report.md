# sector-broad-overlap 완료 보고서

> **Summary**: 섹터 한도가 넓은 업종명 "제조"를 하위 업종과 겹친 것으로 센다. "금융"은 실제 데이터 확인 후 제외했다
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Author**: 배상규
> **Date**: 2026-12-01
> **Status**: 완료 — PR #172 머지(2026-11-30, 커밋 1819b52 · 머지 e2e1334), 2026-12-01 보관
> **출처**: `docs/research/prism-insight-comparison.md` §4 후보 5

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기능 | 섹터 집중 한도의 넓은 업종명 겹침 |
| 기간 | 2026-11-30 ~ 2026-12-01 (Plan → Design → Do → Check → Report) |
| 변경 | 코드 3파일 · 테스트 3파일, 새 파일·마이그레이션·설정·프론트 변경 없음 |

### 1.2 Results Summary

| 항목 | 결과 |
|---|---|
| Match Rate | 100% (Check 1회, I-1 해결 후 유지) |
| Plan 성공 기준 | 7/7 |
| 테스트 | 시장 분석 도메인·응용 594 passed, 그 밖의 `market_analysis·sector` 163 passed, ruff 통과 |
| 반복(Act) | 0회 — Check 에서 나온 I-1 은 설계 전제 수정으로 해결 |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | KIS 종목 마스터에 중분류가 없는 종목은 대분류 이름이 섹터가 된다. 섹터 한도는 업종명이 정확히 같을 때만 세서, "제조" 종목이 화학·전기·전자 보유분과 따로 세어졌다 |
| **Solution** | `sector.py` 에 상위 업종 표(제조 ⊃ 하위 13개)와 겹침 계산 함수를 두고, 한도 판정·gate 기록·매수 참고 자료 보유 줄이 같은 함수를 쓴다. 양방향으로 센다 |
| **Function/UX Effect** | "제조" 후보는 제조 계열 보유 3종목이면 `SECTOR_LIMIT(제조 3>=3)`, 반대로 "제조" 보유는 하위 업종 후보를 막는다. gate 기록 `overlap` 에 겹친 보유 업종이 남고, 참고 자료에 `(상·하위 업종 포함: …)` 가 붙는다. 정확 일치만 있는 경우 결과·문장은 그대로다 |
| **Core Value** | 업종 분류 깊이(대분류/중분류)에 따라 섹터 한도가 새지 않는다. 실제 마스터를 확인해 지주사·스팩이 섞인 "금융"은 묶지 않았다 |

---

## 1.4 Success Criteria Final Status

| SC | 내용 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 보유 [전기·전자, 화학, 제약] + 제조 → `SECTOR_LIMIT(제조 3>=3)` | ✅ | `test_a_broad_candidate_counts_its_child_holdings` |
| SC-2 | 보유 [제조, 전기·전자, 화학] + 전기·전자 → 겹침 2, 통과 | ✅ | `test_a_child_candidate_counts_broad_and_same_holdings_only` |
| SC-3 | 비율 판정이 겹침 수를 씀 — [화학, 제약, 유통, 건설] + 제조 → `SECTOR_RATIO(제조 0.60>0.30)` | ✅ | `test_the_ratio_uses_the_overlap_count` (I-1 로 예시를 금융에서 제조로 바꿈) |
| SC-4 | 정확 일치 기존 테스트 그대로 통과 | ✅ | 기존 17건 포함 594 passed |
| SC-5 | gate `held_same`·`overlap` 과 보유 줄 수 일치 | ✅ | `test_a_broad_sector_counts_child_holdings_in_gate_and_context` |
| SC-6 | 미확인·표준 밖 업종명 동작 불변 | ✅ | 미확인·자유 문장 섹터 테스트 3건 |
| SC-7 | 겹침 표 이름 ⊂ `KIS_SECTOR_NAMES` | ✅ | `test_parent_table_uses_only_kis_sector_names` |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐나 | 결과 |
|---|---|:-:|---|
| Plan | 겹침 표만 (DART KSIC 세분화 제외) | ✅ | 외부 호출 추가 없음 |
| Plan | 양방향 계산 | ✅ | 넓은 후보·하위 후보 양쪽 테스트 |
| Plan | 바로 적용 + gate 기록 (설정·마이그레이션 없음) | ✅ | V 번호를 쓰지 않아 병렬 갈래(§4-1 V109)와 충돌 없음 |
| Design | C안 — 순수 함수 하나를 세 호출부가 공유, 시그니처 유지 | ✅ | 정확 일치 계산 잔존 0건 |
| Design §0 | 넓은 이름은 "제조"·"금융" | ❌ → 수정 | Check I-1: "금융" 대분류만 있는 종목은 대부분 사업 지주사·스팩. 사용자 결정으로 금융 제외 |

---

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | [sector-broad-overlap.plan.md](sector-broad-overlap.plan.md) (v0.2) |
| Design | [sector-broad-overlap.design.md](sector-broad-overlap.design.md) (v0.2) |
| Check | [sector-broad-overlap.analysis.md](sector-broad-overlap.analysis.md) (v0.2) |
| 출처 | `docs/research/prism-insight-comparison.md` §4 후보 5, §4.1 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 요구사항 | 상태 |
|---|---|:-:|
| FR-01 | 같거나 부모·자식이면 겹침, 형제·다른 넓은 이름은 아님 | ✅ |
| FR-02 | 양방향 | ✅ |
| FR-03 | `SECTOR_LIMIT`·`SECTOR_RATIO` 가 겹침 수 사용, 사유 형식 유지 | ✅ |
| FR-04 | gate `held_same`(겹침 수)·`overlap` | ✅ |
| FR-05 | 보유 줄 같은 수, 다른 이름과 겹칠 때 괄호 표시 | ✅ |
| FR-06 | 미확인·표준 밖 이름 동작 불변 | ✅ |
| FR-07 | 겹침 표 이름 ⊂ `KIS_SECTOR_NAMES` | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 일관성 | 세 호출부 모두 `overlapping_holdings` 사용, `== sector.name` 개수 계산 0건 |
| 레이어 | domain `sector.py` 는 application 을 참조하지 않음 |
| 성능 | 외부 호출 추가 없음 |
| 코딩 규칙 | 함수 40줄·중첩 2단계 이하, ruff 통과 |

### 3.3 Deliverables

| 파일 | 변경 |
|---|---|
| `idt/src/domain/market_analysis/sector.py` | `SECTOR_PARENT`, `sectors_overlap`, `overlapping_holdings`, 정책 개수 계산 |
| `idt/src/application/market_analysis/judgement.py` | `sector_check` gate 기록 |
| `idt/src/application/market_analysis/criteria_block.py` | `_holding_line` |
| `idt/tests/domain/market_analysis/test_sector_policy.py` | D-1~D-11 |
| `idt/tests/application/market_analysis/test_criteria_block.py` | A-1·A-2 |
| `idt/tests/application/market_analysis/test_buy_judgement.py` | 317행 기대값 수정, A-4·A-5 |

---

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| 항목 | 이유 |
|---|---|
| "금융" 묶음 자체의 문제 — 지주사끼리, 지주사와 은행이 같은 섹터로 세어짐 | **master 부터 있던 문제**. 해결하려면 대분류 종목을 DART KSIC 로 세분화해야 한다(Plan Out of Scope 1번) |
| 넓은 이름 종목이 시장 브리프 업종 강도 ±1 을 받지 못함 | 세분화와 함께 다룬다 |

### 4.2 Cancelled/On Hold Items

| 항목 | 이유 |
|---|---|
| 금융 ⊃ 증권·보험 겹침 | Check I-1 — 대상 종목 대부분이 금융사가 아님 |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | 점수 |
|---|:-:|
| Structural | 100% |
| Functional | 100% |
| Contract | 100% |
| Runtime (단위 테스트) | 100% |
| **Overall** | **100%** |

### 5.2 Resolved Issues

| ID | 내용 | 조치 |
|---|---|---|
| I-1 | "금융" 대분류만 있는 종목(코스피 100·코스닥 104)이 대부분 사업 지주사·스팩·창투사 — 증권·보험과 묶으면 지주사 보유가 증권·보험 진입을 막음 | 겹침 표에서 금융 제외, D-11 추가, 문서 v0.2 |

---

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- 업종 계층을 기억이나 짐작으로 정하지 않고 KIS 공개 마스터 파일로 확인했다. `idxcode.mst` 에는 계층이 없고 종목 마스터의 (대분류, 중분류) 쌍에만 있다는 사실도 이때 확인했다.
- 개수 계산이 세 곳에 흩어져 있다는 것을 Plan 단계에서 찾아 함수 하나로 모았다. 한도·기록·참고 자료가 어긋날 수 없다.

### 6.2 What Needs Improvement (Problem)

- 계층(어느 업종이 어느 업종 아래인가)만 확인하고, 그 분류에 **실제로 어떤 회사가 들어 있는지**는 Do 단계 끝에서야 봤다. Design 에서 이름 표본을 봤다면 금융은 처음부터 빠졌다.

### 6.3 What to Try Next (Try)

- 분류 표를 규칙에 쓸 때는 Design 단계에서 분류별 종목 이름 표본(10~20개)을 함께 확인한다.

---

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

| 제안 | 근거 |
|---|---|
| 외부 분류 데이터를 판정 규칙으로 쓰는 기능은 Design 체크리스트에 "분류 구성원 표본 확인"을 넣는다 | I-1 |

### 7.2 Tools/Environment

| 제안 | 근거 |
|---|---|
| KIS 마스터 집계 스크립트(계층·이름 표본)를 재사용할 수 있게 남긴다 | 이번에는 scratchpad 일회용 스크립트로 확인 |

---

## 8. Next Steps

### 8.1 Immediate

- [x] 커밋 → PR #172 머지 (2026-11-30)
- [x] 비교 문서 §1 표 "섹터 이름" 행·§4 후보 5 상태 갱신 (로컬 문서, git 미등록)
- [x] 보관 (`docs/archive/2026-12/sector-broad-overlap/`)

### 8.2 Next PDCA Cycle

| 후보 | 내용 |
|---|---|
| 대분류 종목 세분화 | KIS 가 대분류만 준 종목(금융 204·제조 8)을 DART KSIC 로 다시 찾아 지주사·스팩·은행을 구분. 시장 브리프 업종 강도 보정도 함께 받게 된다 |

---

## 9. Changelog

### v1.0.0 (2026-12-01)

- 섹터 한도: 넓은 업종명 "제조"를 하위 13개 업종과 양방향으로 겹친 것으로 센다
- 판단 기록 `gate.sector` 에 `overlap`(겹친 보유 업종 → 종목 수) 추가, `held_same` 은 겹침 합계
- 매수 참고 자료 보유 줄: 다른 업종과 겹칠 때 `(상·하위 업종 포함: …)` 표시

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-01 | 완료 보고서 | 배상규 |
| 1.1 | 2026-12-01 | PR #172 머지·보관 반영 | 배상규 |
