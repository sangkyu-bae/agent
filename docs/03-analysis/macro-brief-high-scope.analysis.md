# macro-brief-high-scope Gap Analysis

> **기준 코드**: master 799b788 (PR #174 머지)
> **Plan**: `docs/01-plan/features/macro-brief-high-scope.plan.md`
> **Design**: `docs/02-design/features/macro-brief-high-scope.design.md`
> **Date**: 2026-12-01
> **방법**: 정적 비교(gap-detector, 독립 검토) + 테스트 결과. 장중 실측(SC-3~SC-6)은 아직 없음 — §5

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | LLM 이 거시 뉴스를 high 로 넓게 매겨 관련 없는 업종 종목에 −1 이 걸린다. live 전환 전에 막아야 한다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록으로 보정 효과를 보고 live 전환을 결정하는 사람 |
| **RISK** | 별칭·인용 대조가 너무 엄격하면 정당한 high 까지 모두 medium 이 되어 리스크 감점이 사라진다 |
| **SUCCESS** | 표본 3건 기준 RISK_HIGH 적용 이벤트 4→1 이하, 장중 3회차에서 기존·새 규칙 결과 기록 100%, 진입 결정 변화 0 (shadow) |
| **SCOPE** | 도메인 필터·보정 규칙 → LLM 출력 스키마·지침 → 원문 저장(V109) → gate.macro 비교 기록 → 화면 강등 표시 → 장중 실측 |

---

## 1. 일치율 (정적 공식)

| 항목 | 점수 | 근거 |
|---|---|---|
| Structural | 97% | 설계 §3·§9·§11 파일·클래스·필드 모두 있음. 프론트 목업 강등 이벤트(§5.3)만 인라인 픽스처로 대체 |
| Functional | 95% | §3.1 판정 순서 4단계·정규화·별칭·제외어, §3.3 legacy, §6 오류 처리 모두 설계대로. G-1 감점 |
| Contract | 100% | §4.1 이벤트 키·`downgraded`, §4.2 `gate.macro.legacy`, 백엔드↔프론트 타입·강등 코드 4종 일치 |
| **Overall** | **95%** | (Structural×0.2 + Functional×0.4 + Contract×0.4, 런타임 미실행) |

## 2. 전략 정렬

- 핵심 문제(거시 뉴스 high 의 업종 일괄 감점)를 코드가 직접 막는다 — 표본 high 4건 중 감점 1건(D-13).
- Design 결정(C안, 확인 업종에만 −1, 한국어+영문 별칭, 강등 후 이벤트 유지, legacy 병행 기록, V109 원문 저장) 모두 구현대로. 이탈 없음.

## 3. Plan 성공 기준

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 표본 4→1 이하 | ✅ | `test_macro_brief.py::test_d13_sample_high_events_four_to_one` |
| SC-2 정당한 high 유지 | ✅ | `test_macro_risk.py::test_d3…`, `test_macro_brief_service.py::test_quoted_high_event_stays_high…` |
| SC-3 장중 3회차 legacy 기록 100% | ⏳ 미측정 | §5 |
| SC-4 research_text 저장 100% | ⏳ 미측정 | §5 |
| SC-5 shadow 진입 불변 | ⚠️ 부분 | 단위 테스트 `test_legacy_records_what_the_old_high_rule_would_have_given` 통과. 실측 미측정 |
| SC-6 화면 강등 표시 | ⚠️ 부분 | `macroBrief.test.tsx` 통과. 실제 화면 미확인 |
| SC-7 회귀 없음 | ✅ | 백엔드 시장 분석 839건, 프론트 시장 분석 78건 통과(#172·#173 머지 후), 변경 파일 ruff·eslint·tsc 0. 프론트 전체 회귀는 미실행 |

## 4. 결함·차이

| ID | 심각도 | 내용 | 조치 |
|---|---|---|---|
| **G-1** | **Important** | 검색 결과가 payload 로 오면 `_body`(`evidence.py:229`)가 `json.dumps` 한 문자열이 원문이 된다. 기사 속 `"` 는 `\"`, 줄바꿈은 글자 그대로 `\n` 이 되고 `normalize`(`macro_risk.py`)는 백슬래시를 남긴다 → 따옴표가 든 문장·줄을 넘는 문장을 인용하면 정당한 인용도 `EVIDENCE_NOT_FOUND`. D-10 테스트는 평문 원문만 써서 못 잡았다. Plan RISK 그대로 | 대조 전에 `\"`·`\n`·`\t`·`\\` 를 풀어 비교 (도메인 `normalize`) + JSON 원문 테스트 추가 |
| G-2 | Minor | 별칭이 설계 표보다 많음(영문 복수형, 2차전지, steelmaker, 운송장비) | 설계 표 갱신 |
| G-3 | Minor | 판단 근거 문구 `−1`(U+2212) 대신 `-1` — 기존 보정 값 표기와 같음 | 허용 |
| G-4 | Minor | 설계 §3.3 의사코드 `confirmed or affected` 는 빈 튜플에서 전체로 돌아감. 코드는 `is None` 으로 구분(더 정확) | 설계 갱신 |
| G-5 | Minor | 설계 §6 "원문이 비면 모두 EVIDENCE_NOT_FOUND" 는 §3.1 순서와 어긋남. 실제로는 날짜 대조에서 먼저 버려짐 | 설계 갱신 |
| G-6 | Minor | 프론트 공용 목업에 강등 이벤트 미추가(테스트는 인라인) | 허용 |
| G-7 | Minor | Plan 은 MEDIUMTEXT, 설계·코드는 TEXT(12,000자 ≈ 36KB) | Plan 갱신 |
| G-8 | Minor | 재검증 스크립트가 `now_sectors` 를 계산만 하고 출력하지 않음 | 열 추가 |
| G-9 | 관찰 | "유통"(유통주식), "장비" 같은 넓은 부분 일치 오탐 가능 | shadow 표본에서 확인 |

## 5. 런타임 (장중 실측) — 미측정

2026-12-01 09:07 확인:

- 8000 서버는 다른 작업 worktree(`wt/direct-answer-grounding-policy`, 기준 c59d706 — #174 없음)에서 떠 있다.
- 그 서버의 회차 #272(09:05 시작)가 만든 브리프 id=4 는 `raw_severity`·`research_text` 가 없다 → 옛 코드. 표본으로 쓸 수 없다.
- 실측은 메인 체크아웃(799b788 이상) 서버로 회차가 돌아야 한다. 측정 항목: SC-3(legacy 비율·값이 다른 판단 수), SC-4(research_text), SC-5(actual_pass 불변), 강등 사유 분포(특히 G-1 수정 전후 `EVIDENCE_NOT_FOUND` 비율), 브리프 단계 지연(기준 32.8초)·비용(기준 $0.060), SC-6 화면.

## 6. Act-1 (2026-12-01, 사용자 결정 "지금 모두 수정")

| ID | 조치 | 확인 |
|---|---|---|
| G-1 | `macro_risk.unescape_research` — 원문만 JSON 이스케이프를 한 번에 풀고 대조. 인용은 풀지 않음(파서가 이미 풀었고, 양쪽을 풀면 원문의 실제 백슬래시가 어긋남) | `test_macro_risk.py::test_g1_*` 4건 — 수정 전 코드에서 4건 실패, 수정 후 통과 |
| G-2·G-4·G-5 | Design v0.2 — 별칭 표는 코드 기준, `confirmed_sectors` None/빈 튜플 구분, §6 빈 원문 경로, 영문 경계 표기 | 문서 |
| G-7 | Plan v0.2 — TEXT | 문서 |
| G-8 | 재검증 스크립트에 `stored_sectors`·`now_sectors` 열, 변화 판정에 업종 포함 | 로컬 DB 실행(브리프 0건, 오류 없음) |
| D-10 | 전각 문자 입력 테스트 추가 | `test_d10_full_width_characters_are_normalized` |
| G-3·G-6 | 허용 (변경 없음) | — |
| G-9 | shadow 표본에서 확인 | §5 |

Act-1 후 정적 일치율: Functional 95% → 98% (G-1 해소) → **Overall ≈ 98%**.

## 7. 다음 단계

1. Act-1 PR 머지 → 메인 서버(799b788 이후 코드)로 장중 회차 실측 → §5 갱신 → `/pdca report`.

---

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-01 | 정적 분석 95%, G-1 Important, 런타임 미측정 |
| 0.2 | 2026-12-01 | Act-1 — G-1 수정, 문서 차이 G-2·4·5·7 갱신, G-8 스크립트 열 |
