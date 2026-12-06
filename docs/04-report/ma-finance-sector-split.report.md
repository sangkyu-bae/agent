# ma-finance-sector-split Completion Report

> **Summary**: KIS 종목 마스터가 업종을 '금융' 대분류로만 준 종목을 DART 업종코드(KSIC)와 DART 회사명으로 지주회사·스팩·증권·보험·금융으로 다시 나눈다. 섹터 한도가 사업 지주사·스팩·은행을 한 업종으로 묶어 엉뚱한 진입을 막던 문제를 없앴다. 이미 '금융'으로 저장된 열린 포지션은 배포 때 일회성 스크립트로 보정한다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-06
> **Status**: Completed (미커밋 — PR 대기)
> **Plan / Design / Analysis**: [plan v0.3](../01-plan/features/ma-finance-sector-split.plan.md) · [design v0.2](../02-design/features/ma-finance-sector-split.design.md) · [analysis](../03-analysis/ma-finance-sector-split.analysis.md)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | ma-finance-sector-split (prism 비교 문서 §4.2 후보 C) |
| 출처 | sector-broad-overlap(#172) 이월 — KIS '금융' 대분류는 지주사·스팩이 대부분이라 겹침 규칙에서 뺐던 항목 |
| 기간 | 2026-12-05 ~ 2026-12-06 |
| 변경 규모 | 신규 domain 1·script 1·테스트 2(+패키지), 수정 domain 1·application 2·프론트 타입 1·테스트 4. 마이그레이션 0 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 93.2% → Act-1 **95.95%** |
| Success Criteria | **6/7 충족** (SC-6 평일 실회차 이월) |
| 반복 | Act-1 1회 (프론트 출처 라벨, 경고 로그, 테스트 3건, 문서 정정) |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | '금융' 대분류만 있는 종목 201개 중 실제 금융사는 51개뿐이었다. LG 를 보유하면 기업은행 진입이 섹터 한도에 막히고, 스팩도 같은 업종으로 묶였다. |
| **Solution** | domain 순수 함수 하나(`classify_finance`)가 회사명·KSIC 로 규칙 6개를 위에서부터 적용한다. `SectorResolver` 는 '금융' 대분류 종목과 DART 보충으로 '금융'이 된 종목에만 DART 를 조회하고, 우선주는 보통주 코드로 다시 조회한다. 결과에 원래 업종(`refined_from`)과 규칙(`rule`)을 남긴다. |
| **Function/UX Effect** | 201개를 실제 KIS·DART MCP 로 재현한 결과: 지주회사 77 · 스팩 69 · 금융 51 · 증권 2 · 보험 2 (설계 실측과 같음). 우선주 20개 중 19개 분류. 지주회사 보유가 은행 후보를 막지 않고, 지주회사끼리는 한도에 셈. 리포트 상세 섹터 줄에 'KIS 금융 → DART 재분류' 출처 표시. '금융' 외 업종 종목은 추가 호출 없음. |
| **Core Value** | 섹터 한도가 실제 업종 집중을 막는다. 운영자는 판단 기록에서 어떤 규칙으로 재분류됐는지 보고 확인할 수 있다. 설정·모드 없이 바로 적용되고, DART 가 실패하면 지금처럼 '금융'으로 남는다. |

---

## 2. Key Decisions & Outcomes

| 단계 | 결정 | 따름 | 결과 |
|------|------|:---:|------|
| Plan | 지주사 → 새 업종 '지주회사', 스팩 → '스팩' | ✅ | 지주회사 77·스팩 69. 둘 다 업종 지수 코드 없음 → 업종 지수 사실·브리프 강도는 '순위 없음' |
| Plan | 증권·보험은 KIS 업종명에 맞춤 | ✅ | 코스피 증권 0024·보험 0025 지수 코드가 붙음 |
| Plan | 바로 적용(모드·마이그레이션 없음) | ✅ | 마이그레이션 0 |
| Plan | 보유 포지션은 배포 때 한 번 보정 | ✅ | `scripts/reclassify_finance_positions.py` dry-run 기본, `--apply` 한 트랜잭션 |
| Design | 판별 입력은 DART 회사명 + KSIC (Resolver 는 종목 이름을 받지 않음) | ✅ | 우선주도 보통주 회사명으로 분류 |
| Design | 금융지주는 '금융'(회사명 '금융' 규칙이 지주 규칙보다 먼저) | ✅ | KB·신한·하나·우리 등 10개 '금융' |
| Design | KSIC 649 를 지주로 보는 규칙은 넣지 않음 | ✅ | 창투(캡스톤파트너스·컴퍼니케이) 오탐 없음. 대신 효성·HDC·HS효성·해성산업+우 5개는 '금융'으로 남음(알려진 한계) |
| Design | C안 — domain 함수 + Resolver 확장 | ✅ | 층 배치 설계 §9 그대로 |
| Check | 프론트 출처 라벨 추가(설계는 "프론트 변경 없음") | 정정 | Design v0.2 §4 반영 |

---

## 3. Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 분류 규칙 단위 테스트 | ✅ | `test_finance_sector.py` |
| SC-2 | 201개 재현 + 10종목 수기 대조 | ✅ | 분포 설계와 같음, 수기 대조 불일치 0 |
| SC-3 | 지주회사 보유 + 은행 후보 → 한도 미적용, 지주끼리 셈 | ✅ | `test_buy_judgement.py` 3건 |
| SC-4 | DART 실패·우선주·'금융' 외 불변 | ✅ | `test_sectors.py` 10건 |
| SC-5 | 보정 스크립트 dry-run·`--apply`·재실행 | ✅ | SQLite 테스트 7건, 로컬 dry-run(열린 포지션 0 → 대상 0) |
| SC-6 | 실회차 판단 기록 | ⏳ | 2026-12-06 일요일 → 평일 이월 |
| SC-7 | 회귀 없음 | ✅ | 전체 백엔드 신규 실패 0(시간 flaky 1 재실행 통과), 시장 분석+scripts 1,256, 프론트 판단 기준 화면 15 |

**6/7 충족.**

---

## 4. 배포·운영

1. 백엔드 → 프론트 배포 (마이그레이션 없음, MCP 변경 없음 — DART MCP `find_corp` 기존 도구).
2. 시장 분석 설정에 DART 서버가 연결돼 있어야 재분류가 일어난다(`dart_server_id` 없으면 지금처럼 '금융').
3. `uv run python -m scripts.reclassify_finance_positions` dry-run 으로 바뀔 목록 확인 → `--apply`.
4. 다음 회차부터 새 후보는 재분류 업종으로 한도·분포가 계산된다.

---

## 5. 이월

- SC-6 평일 실회차: `gate.sector` 의 `refined_from`·`rule`, 지주회사 보유 + 은행 후보 겹침 0.
- 리포트 상세 화면에서 재분류 종목 표시 확인.
- M-3 판단 기록에 KSIC 원문, M-4 `ma_position.sector_source` String(8)·주석, M-5 보정 스크립트가 `sector_code`·`sector_source` 도 맞추기.
- 알려진 한계: 효성·HDC·HS효성·해성산업(+우) 은 '금융'.

---

## 6. 학습 포인트

- 분류 규칙은 종목 이름이 아니라 DART 회사명으로 정했다. 섹터 확정 코드는 종목 코드만 받기 때문이다. 입력이 실제 코드 경로에서 무엇인지 먼저 확인한 덕분에 Design 단계에서 바로잡았다.
- 새 업종명을 만들면 `sector_distribution` 처럼 허용 목록으로 이름을 거르는 곳을 함께 찾아야 한다(Plan FR-10 정정).
- 재현은 실제 MCP 에 Resolver 를 그대로 연결하는 어댑터 하나로 충분했다. 사전 실측(scratchpad 규칙)과 코드 경로 결과가 같아 규칙 구현 오류가 없음을 확인했다.
- 백엔드 source 값을 새로 만들면 프론트 라벨 표도 계약 동기화 대상이다(Check I-1).

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-06 | 완료 보고서 | 배상규 |
