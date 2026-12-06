# ma-finance-sector-split Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + Act-1
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-06
> **Design Doc**: [ma-finance-sector-split.design.md](../02-design/features/ma-finance-sector-split.design.md) (v0.2)
> **대상 코드**: worktree `wt/ma-finance-sector-split` (base `1befe9c`, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | '금융' 대분류만 있는 종목 201개 중 실제 금융사는 약 50개뿐이라, 섹터 한도가 지주사·스팩·은행을 한 업종으로 묶어 엉뚱한 진입을 막는다 |
| **WHO** | 시장 분석 운영자(P2) — 섹터 한도·분포를 보고 진입을 관리하는 사람 |
| **RISK** | ① KSIC·회사명만으로 지주사를 다 못 잡음(효성·HDC 등 5) ② 우선주는 DART 에서 회사를 못 찾음 ③ 새 업종명은 업종 지수·브리프 허용 목록에 없음 ④ 이미 '금융'으로 저장된 보유 포지션 |
| **SUCCESS** | 201개 재현 분포가 §1.1 과 일치, 지주사 보유가 은행 후보를 막지 않음, DART 실패 시 '금융' 유지, 보정 스크립트 dry-run·적용 |
| **SCOPE** | domain 분류 규칙 → SectorResolver 재분류 → 기록·분포 → 보유 포지션 보정 스크립트 → 재현·실회차 |

---

## 1. 결과 요약

| 축 | 1차 | Act-1 후 | 근거 |
|----|:---:|:---:|------|
| Structural | 100% | 100% | 설계 §9 구성요소 5개·테스트 파일 모두 있음 |
| Functional | 95% | 98% | FR 10건 구현. §8 테스트 27건 중 3건 누락 → 추가. FR-07 은 rule 만 기록(M-3, 이월) |
| Contract | 89% | 97% | 프론트 출처 라벨(I-1)·DART 실패 경고 로그(M-1) 보완. 보정 스크립트가 sector_code·sector_source 는 그대로(M-5, 이월) |
| Runtime | 92% | 92% | 201개 재현 §1.1 일치·10종목 수기 대조·테스트 통과·전체 회귀 신규 실패 0. 평일 실회차(SC-6) 미실행 |
| **Overall** | **93.2%** | **95.95%** | 15 + 24.5 + 24.25 + 32.2 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 분류 규칙 단위 테스트 | ✅ | `tests/domain/market_analysis/test_finance_sector.py` (0220W0 → None 추가) |
| SC-2 | 201개 재현 + 10종목 수기 대조 | ✅ | 실제 KIS(8009)·DART(8011) MCP 로 `SectorResolver` 재현: 지주회사 77·스팩 69·금융 51·증권 2·보험 2 (§1.1 과 같음), find_corp 220회(우선주 19 재조회) |
| SC-3 | 지주회사 보유 + 은행 후보 → 한도 미적용, 지주끼리는 셈 | ✅ | `test_buy_judgement.py` 재분류 테스트 3건 |
| SC-4 | DART 실패·우선주·'금융' 외 불변 | ✅ | `test_sectors.py` (Act-1: KIS '증권' mid 불변·보충 경로 64992·경고 로그 추가) |
| SC-5 | 보정 스크립트 dry-run·`--apply` | ✅ | SQLite 테스트 7건, 로컬 dry-run 실행(로컬 열린 포지션 0건 → 대상 0) |
| SC-6 | 실회차 1회 — 판단 기록 섹터·근거 | ⏳ | 2026-12-06 일요일 → 평일 이월 |
| SC-7 | 회귀 없음 | ✅ | module-1·2 후 전체 백엔드 15,925 통과·64 실패 = 기존 63 + 시간 flaky 1(재실행 통과). 시장 분석+scripts 1,256 통과, 프론트 판단 기준 화면 15 통과 |

**6/7 충족, 1 이월.**

---

## 3. 갭 목록과 처리

| ID | 등급 | 내용 | 처리 |
|----|:---:|------|------|
| I-1 | Important | 리포트 상세 섹터 줄에 새 source `kis+dart` 가 라벨 없이 원문으로 보임(`SECTOR_SOURCE_LABELS` 에 없음) | ✅ 라벨 'KIS 금융 → DART 재분류' 추가, `ReportSector` 에 `refined_from`·`rule`(선택) 추가, 화면 테스트 1건 |
| M-1 | Minor | DART 실패·회사 없음일 때 경고 로그 없음(Design §6) | ✅ `SectorResolver._dart` 경고 로그 + 테스트 |
| M-2 | Minor | 보통주 재조회가 `CORP_NOT_FOUND` 외 오류에도 일어남 — DART 장애 시 우선주 호출 2회 | 유지(재조회는 우선주에서만, 비용 작음) |
| M-3 | Minor | 기록에 KSIC·회사명 원문 없음(Plan FR-07) — Design §3.2 는 rule 만 정함 | 이월 |
| M-4 | Minor | `ma_position.sector_source` 가 String(8), 주석 "kis\|dart" — `kis+dart` 는 8자로 딱 맞음 | 이월(다음 마이그레이션 때 주석·길이) |
| M-5 | Minor | 보정 스크립트가 `sector` 만 바꾸고 `sector_code`·`sector_source` 는 그대로(표시용) | 이월 |
| M-6 | Minor | 스크립트 표 출력이 `print()` — 기존 scripts 관행과 같음 | 유지 |
| M-7 | Minor | §8 테스트 3건 누락(§8.1 #11, §8.2 #3·#7) | ✅ 추가 |
| M-8 | Minor | `dart_lookup` 반환 타입 없음 | ✅ `AsyncIterator[CorpLookup]` |
| D-1 | 문서 | Plan 본문의 '종목 이름' ↔ 구현은 DART 회사명 | ✅ Plan v0.3 |
| D-4 | 문서 | Design §1.1 의 `0220W0` 표기 — 실제 종목은 `0220WL` | ✅ Design v0.2 |
| D-5 | 문서 | Design §4 "프론트 변경 없음" ↔ I-1 | ✅ Design v0.2 §4 |
| D-6 | 문서 | Design §8.4 in-memory ↔ 임시 파일 SQLite | ✅ Design v0.2 |

---

## 4. 결정 기록 확인

| 결정 | 따랐나 | 근거 |
|------|:---:|------|
| 지주회사·스팩 새 업종, 증권·보험 KIS 이름 | ✅ | `finance_sector.py` 상수·규칙 |
| 금융지주는 '금융'(회사명 '금융' 규칙이 지주 규칙보다 먼저) | ✅ | 재현에서 KB·신한·하나 등 10개 '금융' |
| 판별 입력은 DART 회사명 + KSIC | ✅ | `SectorResolver._refined` |
| 바로 적용(모드·마이그레이션 없음) | ✅ | 마이그레이션 0 |
| 보유 포지션은 배포 때 일회성 보정(dry-run 기본) | ✅ | `scripts/reclassify_finance_positions.py` |
| C안(domain 순수 함수 + Resolver 확장) | ✅ | 층 배치 §9 그대로 |

---

## 5. 이월

- SC-6 평일 실회차: 판단 기록 `gate.sector` 의 `refined_from`·`rule`, 지주회사 보유 + 은행 후보 겹침 0 확인.
- M-3 기록에 KSIC 원문, M-4 `sector_source` 주석·길이, M-5 보정 스크립트의 표시용 컬럼.
- 리포트 상세 화면 실제 표시 확인(재분류 종목이 리포트에 나왔을 때).
- 배포 순서: 백엔드·프론트 배포 → `uv run python -m scripts.reclassify_finance_positions` dry-run 확인 → `--apply`.
