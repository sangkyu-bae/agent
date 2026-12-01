# sector-broad-overlap Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan 성공 기준
>
> **Project**: sangplusbot (idt — 시장 분석)
> **Analyst**: 배상규
> **Date**: 2026-11-30
> **Design Doc**: [sector-broad-overlap.design.md](sector-broad-overlap.design.md)
> **기준**: worktree `wt/sector-broad-overlap` (브랜치 `feat/sector-broad-overlap`, master c59d706 기반, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 대분류 이름으로 들어온 종목이 하위 업종 보유분과 따로 세어져 섹터 집중 한도를 피한다 |
| **WHO** | 시장 분석 운영자(P2) — 회차 결과·미진입 사유를 보는 사람 |
| **RISK** | 겹침 표가 실제 KIS 업종 계층과 다르면 엉뚱한 종목이 막힌다. 양방향 계산이라 "제조"·"금융" 후보가 쉽게 막힌다 |
| **SUCCESS** | 넓은 이름 후보·하위 업종 후보 양쪽에서 겹침 수가 한도·비율·보유 줄·gate 기록에 같게 반영되고, 정확 일치만 있는 기존 경우는 결과가 그대로다 |
| **SCOPE** | 도메인 겹침 표·계산 함수 → 한도 정책 → 참고 자료 보유 줄·gate 기록. 마이그레이션·설정·프론트 변경 없음 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|---|:-:|---|
| Structural (파일·구성) | 100% | 설계 §11.1 의 6개 파일 모두 변경, 새 파일 없음 |
| Functional (로직 완성도) | 100% | 표·함수 2개·정책·gate 기록·보유 줄 모두 설계 §3·§4 와 같은 동작 |
| Contract (기록·문장 형식) | 100% | gate.sector 키(`name·held_same·overlap·reasons`), 사유 문자열 형식, 보유 줄 문장 모두 설계 §4 와 일치 |
| Runtime (테스트) | 100% | 아래 §3 |
| **Overall** | **100%** | L1~L3 해당 없음(API·UI 변경 없음) — 단위 테스트를 런타임 검증으로 본다 |

구조상 차이는 없다. 다만 Do 단계 끝에 확인한 데이터에서 **설계 전제 하나가 틀렸다**(§4 I-1).

---

## 2. 설계 ↔ 구현 대조

| 설계 항목 | 구현 위치 | 일치 |
|---|---|:-:|
| §3.1 `SECTOR_PARENT` (제조 13 · 금융 2) | `idt/src/domain/market_analysis/sector.py:72-87` | ✅ |
| §3.1 `sectors_overlap` | `sector.py:89-95` | ✅ |
| §3.1 `overlapping_holdings` (None 후보 → `{}`, None 보유 제외, 보유 순서) | `sector.py:98-112` | ✅ |
| §3.2 정책 개수 = 겹침 합계, 사유 형식 유지 | `sector.py:190-191` | ✅ |
| §4.1 gate `held_same`·`overlap`(항상 존재) | `idt/src/application/market_analysis/judgement.py:168-175` | ✅ |
| §4.2 보유 줄 — 다른 이름과 겹칠 때만 괄호 | `idt/src/application/market_analysis/criteria_block.py:175-191` | ✅ |
| §9 레이어 — domain 은 application 을 참조하지 않음 | `sector.py` import 는 `setting` 뿐 | ✅ |
| 비기능 — 정확 일치 개수 계산이 남지 않음 | `grep "== sector.name\|n == known.name" src/` 0건 | ✅ |
| §6 섹터 미확인 — 사유 없음, gate `SECTOR_UNKNOWN`, `held_same` 0 | 기존 테스트 통과 | ✅ |

설계와 다르게 구현한 것: 테스트 A-4 와 A-5 를 한 테스트(`test_a_broad_sector_counts_child_holdings_in_gate_and_context`)에서 함께 확인했다. 검증 내용은 같다.

---

## 3. 테스트

| 묶음 | 결과 |
|---|---|
| `tests/domain/market_analysis` + `tests/application/market_analysis` | 592 passed → I-1 반영 후 594 passed |
| 그 밖의 테스트 중 `-k "market_analysis or sector"` | 163 passed (8분 40초) |
| ruff check · format (변경 6파일) | 통과 |
| TDD 순서 | 도메인 import 오류 → 구현 → 43 passed / 응용 3 failed → 구현 → 통과 |

실행: 메인 체크아웃 `.venv` python, cwd 는 worktree `idt`, `PYTHONPATH=.`.

---

## 4. Plan 성공 기준

| SC | 내용 | 상태 | 근거 |
|---|---|:-:|---|
| SC-1 | 보유 [전기·전자, 화학, 제약] + 제조 → `SECTOR_LIMIT(제조 3>=3)` | ✅ | `test_a_broad_candidate_counts_its_child_holdings` |
| SC-2 | 보유 [제조, 전기·전자, 화학] + 전기·전자 → 겹침 2, 통과 | ✅ | `test_a_child_candidate_counts_broad_and_same_holdings_only` |
| SC-3 | 보유 [화학, 제약, 유통, 건설] + 제조 → `SECTOR_RATIO(제조 0.60>0.30)` (I-1 로 예시 변경) | ✅ | `test_the_ratio_uses_the_overlap_count` |
| SC-4 | 기존 정확 일치 테스트 그대로 통과 | ✅ | 기존 17건 포함 592 passed |
| SC-5 | gate `held_same`·`overlap` 과 보유 줄 수 일치 | ✅ | `test_a_broad_sector_counts_child_holdings_in_gate_and_context` |
| SC-6 | 미확인·표준 밖 업종명 동작 불변 | ✅ | `test_an_unknown_sector_is_never_blocked`, `test_free_text_sectors_of_old_positions_do_not_match`, `test_unknown_sector_is_recorded_but_not_blocked` |
| SC-7 | 겹침 표 이름 ⊂ `KIS_SECTOR_NAMES` | ✅ | `test_parent_table_uses_only_kis_sector_names` |

7/7 충족.

---

## 5. 발견 사항

### I-1 (Important, 해결) "금융" 대분류만 있는 종목 대부분은 금융사가 아니다

- **사실**: KIS 종목 마스터(2026-11-30)에서 지수업종 대분류가 금융이고 중분류가 없는 종목 이름을 뽑았다.
  - 코스피 100개: LG·SK·CJ·GS·롯데지주·HD현대·HD한국조선해양·한진칼 등 **사업 지주사가 대부분**이다. 동아제약·샘표·서연 같은 사업회사도 섞여 있다. 금융사(은행·금융지주·카드)는 일부다.
  - 코스닥 104개: 스팩·창투사가 대부분이다. 에코프로·비츠로테크 같은 회사도 들어 있다.
- **설계 전제와의 차이**: Design §0 은 "금융" 대분류 종목을 증권·보험의 상위 업종에 속하는 금융사로 보았다. 실제로는 KIS 가 지주회사를 금융업으로 분류한 결과다.
- **영향**: 지주사 3종목(예: LG·SK·롯데지주)을 보유하면 증권·보험 후보가 `SECTOR_LIMIT(증권 3>=3)` 으로 막힌다. 반대로 증권·보험 보유가 지주사 후보를 막는다.
- **이번 변경과 무관한 기존 문제**: 지주사끼리, 지주사와 은행이 같은 "금융"으로 세어지는 것은 master 에서도 같다.
- **선택지**
  1. `SECTOR_PARENT` 에서 금융(증권·보험) 두 줄을 빼고 "제조"만 남긴다. "제조" 대분류만 있는 종목은 코스피 8개다. D-2·D-3·D-9 테스트와 Plan SC-3 을 함께 고친다.
  2. 지금대로 둔다(Plan 의 보수적 처리를 그대로 받아들임).

- **결정·조치 (2026-11-30)**: 선택지 1. `SECTOR_PARENT` 에서 금융 줄을 뺐다(`sector.py` 주석에 근거). D-2·D-3·D-4·D-9 를 고치고 D-11 `test_broad_finance_does_not_overlap_securities_or_insurance` 를 추가했다. 고친 테스트가 먼저 실패하는 것을 확인한 뒤 구현했고, 594 passed · ruff 통과.

### 참고 (Minor)

- Design §0 의 "실제로 자주 생기는 쪽은 금융이다"라는 문장은 종목 수만 보면 맞다. 다만 그 종목들이 금융사가 아니라는 사실이 빠져 있다. Design §0 에 결정 문단을 추가했다(v0.2).

---

## 6. Decision Record 확인

| 결정 | 지켜졌나 | 비고 |
|---|:-:|---|
| [Plan] 겹침 표만, 세분화 제외 | ✅ | DART 호출 추가 없음 |
| [Plan] 양방향 | ✅ | D-7·D-8·D-10 |
| [Plan] 바로 적용 + gate 기록, 마이그레이션 없음 | ✅ | 설정·DDL 변경 없음 |
| [Design] C안 — 함수 하나를 세 호출부가 공유, 시그니처 유지 | ✅ | 정책·`render_criteria`·`sector_check` 시그니처 불변 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-11-30 | 첫 분석 | 배상규 |
| 0.2 | 2026-11-30 | I-1 해결(금융 겹침 제외) | 배상규 |
