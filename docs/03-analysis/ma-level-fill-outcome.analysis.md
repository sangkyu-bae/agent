# ma-level-fill-outcome Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.1 ↔ 구현, 정적 분석 + 실측 일부)
>
> **Project**: sangplusbot (idt · idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-26
> **Design Doc**: [ma-level-fill-outcome.design.md](../02-design/features/ma-level-fill-outcome.design.md)
> **대상**: worktree `wt/ma-level-fill-outcome` (미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | shadow 로 남긴 채움 값이 사후 추적과 이어지지 않아 live 전환 근거가 없다 (ma-missing-price-levels 분석 G-2) |
| **WHO** | 시장 분석의 판단 장치를 shadow 에서 live 로 바꿀지 정하는 관리자 |
| **RISK** | 표본이 14건 안팎으로 작다 · 끝난 판단은 다시 측정하지 않아, 12건이 20거래일을 채우기 전에 넣지 않으면 빠진다 |
| **SUCCESS** | 채움 값이 있는 판단 전부에 채운 가격 기준 도달이 저장된다 · 기존 도달·수익률 값은 한 건도 바뀌지 않는다 |
| **SCOPE** | 채움 값 읽기 → 도달 측정·저장(V124) → 집계·카드 표시 → 과거 12건 소급. live 전환 결정과 판단 지침 수정은 제외 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|---|---|---|
| Structural | 94% | §11.1 의 18개 중 17개가 있다. 비교 문서 §4.3 갱신만 남았다 (module-5 잔여) |
| Functional | 96% | FR-01~12 구현. 차이는 G-2·G-3 과 설계와 다르게 둔 4건(§4.2) |
| Contract | 100% | 응답 `level_fill` 키 ↔ 프론트 타입 ↔ 목 데이터가 같다. 새 엔드포인트 없음 |
| **Overall (정적)** | **97%** | 0.2·94 + 0.4·96 + 0.4·100 |
| Runtime (§8.4) | 2/9 완료 | R1·R3 완료, R5 는 소급 쪽만. 나머지는 이 브랜치 코드로 뜬 서버에서 갱신을 돌려야 한다 |

실행한 검사 (2026-12-26):

| 검사 | 결과 |
|---|---|
| 시장 분석 백엔드 테스트 | 1,710 통과 |
| ruff check·format (변경 파이썬 21개) | 통과 |
| 프론트 MarketAnalysisPage 테스트 | 155 통과 (첫 전체 실행에서 2건 실패, 코드 변경 없이 재실행 두 번은 통과. 실패한 테스트 이름은 기록하지 못했다) |
| eslint (변경 프론트 6개) | 통과 |
| tsc | 오류 216건, master 와 같은 수. 이번 변경 파일에는 없다 |
| 변이 확인 | module-2 `_fill_stale` 1건만. module-3·4 는 하지 않았다 |

---

## 2. 전략 정합성

- 판단 기록(`ma_decision`)은 읽기만 한다. 소급 저장소가 쓰는 곳은 `ma_decision_outcome` 의 채움 열뿐이다.
- 후보 계산·가격 검사·도달 판정은 기존 함수를 그대로 부른다. 규칙을 새로 쓴 곳이 없다.
- 기존 `reach` 줄과 채움 블록은 따로 센다 (테스트 `test_level_fill_does_not_change_the_plain_reach_line`).
- 범위 밖 항목(live 전환, 지침 수정, 목록 줄 표시, 11월 25건)은 손대지 않았다.

---

## 3. Plan Success Criteria

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 채움 판단 전부에 채움 측정 저장 | ⚠️ 일부 | 소급 12건의 채움 값은 저장됐다. 도달 측정은 갱신 전이라 비어 있다. 회차 #1524 의 2건(123·125)은 사후 추적 행이 아직 없다 |
| SC-2 소급 12건이 이전 설계 §1.3 표와 같다 | ✅ | 미리보기 12/12 일치 (채움 값·가격 조건. 통과는 73번 1건) |
| SC-3 채움 없는 판단의 값 불변 | ⚠️ 일부 | V124·소급 뒤 109행을 적용 전 파일과 대조: 달라진 것은 소급 12행의 `updated_at` 뿐. 갱신 뒤 대조(R2)는 남았다 |
| SC-4 다시 실행해도 같다 | ⚠️ 일부 | 소급 재실행은 저장 0행. 갱신 재실행은 남았다 |
| SC-5 KIS 손 대조 2건 이상 | ❌ 미실시 | 갱신 뒤에 한다 |
| SC-6 끝난 판단 소급은 한 번만 측정 | ⚠️ 테스트로만 | `test_finished_backfill_is_a_target_once`, `test_finished_gate_fill_is_not_measured_again`. 로컬 109행이 모두 `tracking` 이라 실물로는 볼 수 없다 (설계 R7 이 허용한 대체) |
| SC-7 집계 = DB 직접 집계 | ❌ 미실시 | 갱신 뒤에 한다 |
| SC-8 화면 확인 | ❌ 미실시 | 서버가 필요하다 |

충족 1 · 일부 4 · 미실시 3. 미실시·일부는 코드 결함이 아니라 실측 순서가 남은 것이다.

---

## 4. 차이 목록

### 4.1 고칠 것

| 번호 | 심각도 | 내용 | 위치 |
|---|---|---|---|
| G-1 | Important | 실측 R2·R4~R9 가 남았다. SC-1·3·4·5·7·8 을 닫지 못했다 | §8.4 |
| G-2 | Minor | 프론트가 `level_fill` 없는 응답을 받으면 `data.n` 에서 예외가 나 카드가 그려지지 않는다. 배포 순서(§11.4 백엔드 먼저)로 막히지만, 개발 중 master 서버에 새 프론트를 붙이면 바로 난다 | `OutcomeCard.tsx` 의 `<OutcomeLevelFill data={data.level_fill} />` |
| G-3 | Minor | `OutcomeRepository.targets()` 가 44줄이다 (함수 40줄 규칙) | `outcome_repository.py` |
| G-4 | Minor | 비교 문서 §4.3 순서 1·2 완료 표시가 아직 없다 | `docs/research/prism-insight-comparison.md` |

### 4.2 설계와 다르게 둔 것 (설계 문서를 맞출 항목)

| 번호 | 설계 | 구현 | 이유 |
|---|---|---|---|
| D-1 | `BackfillCandidate` 는 `level_fill_backfill.py` (application) | `domain/level_fill.py` | 소급 저장소가 돌려주는 타입이다. infrastructure 는 application 을 import 하지 않는다 (§9) |
| D-2 | `LevelFillBackfill(store=, settings=)` | `now_utc=` 인자 추가 | 저장 시각을 테스트에서 고정한다. 기존 `OutcomeUpdater` 와 같은 방식 |
| D-3 | `level_fill.n` 은 제외 행 포함, 도달 합계는 제외 행을 뺀 값 | `n`·`backfilled` 도 제외 행을 뺀다. `n` = 도달 여섯 키 합계 | 화면이 "N건" 과 도달 숫자를 나란히 보인다. 합이 안 맞으면 읽는 사람이 헷갈린다 |
| D-4 | 안내 문장 한 줄 | 문장에 "나중에 계산한 건의 가격 조건은 계산 시점 설정 기준" 추가 | FR-09 의 주의를 화면에도 적었다 |

---

## 5. 직접 확인해 문제없던 것

- 계층: 소급 저장소·`level_fill.py`·`outcome_stats.py` 는 domain·infrastructure 만 import 한다.
- V124 열 자릿수는 기존 `base_price DECIMAL(14,2)` 와 같다. 모델 일치 테스트 통과.
- 채움 없는 초안은 채움 열이 NULL 이고 `fill_last_day` 만 찬다 (`test_save_without_fill_only_marks_the_measured_day`).
- 제외 판단은 채움 값은 싣고 도달은 비운다 (`test_excluded_decision_keeps_its_fill_without_a_result`).
- 판단 당시 기록이 있는 판단은 소급 후보가 아니다. 오류 기록도 마찬가지다.
- `save_fills` 는 `fill_source IS NULL` 인 행만 바꾼다. 판단 당시 값을 덮어쓰지 않는다.
- 로컬 실행: 소급 저장 12행, 채움 없는 97행은 채움 열이 모두 비어 있다.
- 파일마다 `Design Ref` 주석이 있다. `targets()` 외에 40줄을 넘는 함수는 없다.

---

## 6. 확인하지 못한 것

- 갱신이 실제 KIS 일봉으로 채움 도달을 맞게 계산하는지 (R4·R6).
- 갱신 뒤 기존 열이 그대로인지 (R2).
- 화면에서 영역이 실제 숫자로 어떻게 보이는지 (R9).
- 프론트 전체 실행에서 한 번 나온 2건 실패의 원인.
- 다른 작업(`ma-high-position`, V125)과 병합할 때 `test_models_match_migration.py` 의 `_ALTERS` 줄이 겹칠 수 있다.

---

## 7. Act-1 (2026-12-29)

| 번호 | 조치 | 확인 |
|---|---|---|
| G-2 | `OutcomeLevelFill` 이 `data` 가 없으면 그리지 않는다 | 테스트 1건 추가. 고치기 전에는 `data.n` 에서 예외로 실패, 고친 뒤 통과 |
| G-3 | `targets()` 의 열 목록을 `_TARGET_COLUMNS` 로 뺐다. 44줄 → 26줄 | 조회 내용은 같다. 시장 분석 백엔드 1,710건 통과 |
| D-1~D-4 | 설계 문서 v0.2 가 구현을 따른다 | 설계 §3.7·§3.8·§5.1·§5.2·§8 |
| G-1 | 그대로 남음 | 이 브랜치 코드로 뜬 서버에서 갱신 1회가 필요하다 |
| G-4 | 그대로 남음 | 실측(G-1)을 마친 뒤 숫자와 함께 적는다 |

Act-1 뒤 점수: Structural 94% (비교 문서만 남음) · Functional 100% · Contract 100% → 정적 **99%**. 실측은 2/9 그대로다.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-26 | 첫 분석. 정적 97%, 실측 2/9 | 배상규 |
| 0.2 | 2026-12-29 | Act-1 반영 (§7). G-2·G-3 수정, 설계 v0.2 로 D-1~D-4 해소. 정적 99%, 실측은 그대로 2/9 | 배상규 |
