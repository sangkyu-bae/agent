# macro-brief-high-scope Completion Report

> **Feature**: 시장 브리프 high 심각도 범위 축소 (prism 비교 §4 후보 1)
> **Project**: sangplusbot (idt / idt_front)
> **Author**: 배상규
> **Date**: 2026-12-01
> **PR**: #174 (구현), #177 (Check Act-1)
> **Match Rate**: 정적 95% → Act-1 후 약 98% · 장중 실측 부분 완료

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기간 | 2026-11-30 Plan → 2026-12-01 Report |
| 범위 | 도메인 검증 규칙, LLM 출력·지침, V109 원문 저장, 판단 기록 legacy, 브리프 카드 표시, 재검증 스크립트 |
| 변경 | 백엔드(도메인·응용·인프라·마이그레이션), 프론트(타입·카드·판단 근거) |

### 1.2 Results Summary

| 구분 | 결과 |
|---|---|
| 성공 기준 | 충족 5 / 부분 2 (SC-1·2·3·4·7 충족, SC-5·6 부분) |
| 테스트 | 백엔드 시장 분석 844건, 프론트 시장 분석 78건 통과 |
| 실측 | 수동 회차 2회(#273·#301). 원문 저장·legacy 기록·진입 불변 확인. 강등 실사례·화면은 이월 |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| **Problem** | 실측 브리프에서 기준금리 인상을 high 로 매겨 금융·보험·부동산·건설·유통에 일괄 −1 이 걸렸고, 증시 부양책도 high 리스크로 분류됐다. 심각도 판단을 확인하는 단계가 없었다. |
| **Solution** | high 는 업종 수(2개 이하) → 근거 인용 → 인용이 검색 원문에 그대로 있음 → 인용에 업종명·별칭 순서로 코드가 확인하고, 통과하지 못하면 medium 으로 낮춘다. 감점은 인용에서 확인된 업종에만 준다. 지침에 "악재만, 거시 사건은 medium 이하, high 는 원문 인용"을 넣었다. |
| **Function/UX Effect** | 표본 high 4건 중 감점 대상이 1건(전기·전자)으로 줄었다. 장중 실측 브리프에서는 4개 업종에 걸친 금리 사건이 처음부터 medium 으로 나왔다. 판단 기록에 기존 규칙 결과가 함께 남고(5/5건), 브리프 카드에 강등 사유가 보인다. |
| **Core Value** | LLM 이 매긴 심각도를 코드가 원문으로 확인한 뒤에만 감점에 쓴다. live 전환 전 필수 조건(비교 문서 §4)을 채웠고, 원문 저장으로 규칙을 바꿀 때 지난 브리프에 다시 적용해 볼 수 있다. |

---

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|---|---|
| SC-1 표본 RISK_HIGH 이벤트 4→1 이하 | ✅ | `test_macro_brief.py::test_d13_sample_high_events_four_to_one` |
| SC-2 정당한 high 유지 | ✅ | `test_macro_risk.py::test_d3…`, `test_g1_*`(JSON 원문 인용), `test_macro_brief_service.py::test_quoted_high_event_stays_high…` |
| SC-3 legacy 기록 100% | ✅ | 실측 매수 판단 5/5건에 `gate.macro.legacy` (#273 3건, #301 2건). 값이 다른 판단은 0건 — 강등 이벤트가 없었음 |
| SC-4 research_text 저장 100% | ✅ | #301 브리프 id=5, 3,961자 (원문 OK 브리프 1/1) |
| SC-5 shadow 진입 불변 | ⚠️ 부분 | 단위 테스트 + 실측 5건 shadow 영향 없음. 강등이 일어난 회차에서의 확인은 이월 |
| SC-6 화면 강등 표시 | ⚠️ 부분 | `macroBrief.test.tsx` 통과. 실데이터 강등 이벤트가 없어 실제 화면 미확인 |
| SC-7 회귀 없음 | ✅ | 백엔드 844·프론트 78 통과, 변경 파일 ruff·eslint·tsc 0. 프론트 전체 회귀는 미실행 |

**성공률**: 5/7 충족, 2/7 부분 충족.

## 1.5 Decision Record Summary

| 단계 | 결정 | 지켜졌나 | 결과 |
|---|---|---|---|
| Plan | 인용 대조 + 업종 수 상한 + 지침 강화를 모두 넣음 | ✅ | 지침만으로 장중 표본의 거시 사건이 medium. 코드 검증은 표본 테스트에서 4→1 |
| Plan | 미통과 high 는 버리지 않고 medium 강등 + 사유 기록 | ✅ | 카드에 사유 표시, 재검증 스크립트에서 비교 가능 |
| Plan | 기존·새 규칙 결과를 함께 기록 | ✅ | `gate.macro.legacy` 5/5 |
| Plan | V109 로 검색 원문 저장 | ✅ | 실측 1/1 저장, 재검증 스크립트가 실데이터로 동작 |
| Design | C안 — 검증 규칙만 `macro_risk.py` 로 분리 | ✅ | 규칙 테스트가 독립(35건), `macro_brief.py` 증가 작음 |
| Design | O1 확인된 업종에만 −1 | ✅ | `penalized_sectors` |
| Design | O2 한국어 + 영문 별칭 | ✅ | Do 에서 복수형 등 추가, 표 키 = KIS 업종 테스트 고정 |
| Design | O4 강등 건수 비저장 | ✅ | `brief_view` 가 이벤트에서 셈 |
| Check | G-1 원문 JSON 이스케이프는 원문 쪽만 푼다 | ✅ | 인용 쪽까지 풀면 실제 백슬래시가 어긋남을 구현 중 발견 |

---

## 2. Related Documents

| 문서 | 위치 |
|---|---|
| Plan v0.2 | `docs/01-plan/features/macro-brief-high-scope.plan.md` |
| Design v0.2 | `docs/02-design/features/macro-brief-high-scope.design.md` |
| Analysis | `docs/03-analysis/macro-brief-high-scope.analysis.md` (§5 실측) |
| 출처 | `docs/research/prism-insight-comparison.md` §4 후보 1 |
| 선행 | `docs/archive/2026-11/macro-sector-brief/` |

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|---|
| FR-01 | `BriefEventModel.evidence` (300자, 거부 없이 자름) | ✅ |
| FR-02 | 업종 수 상한 → `TOO_MANY_SECTORS` | ✅ |
| FR-03 | 인용 원문 대조 → `EVIDENCE_MISSING`·`EVIDENCE_NOT_FOUND` (JSON 원문 포함) | ✅ |
| FR-04 | 인용 업종 언급 → `SECTOR_NOT_IN_EVIDENCE`, 일부면 확인 업종만 | ✅ |
| FR-05 | 강등 이벤트 유지, `raw_severity`·`downgrade`·`evidence`·`confirmed_sectors` | ✅ |
| FR-06 | `market_brief` 지침 (1,409자) | ✅ |
| FR-07 | V109 `research_text` | ✅ |
| FR-08 | `gate.macro.legacy` | ✅ |
| FR-09 | 응답 `downgraded`, 프론트 타입·카드·판단 근거 | ✅ |
| FR-10 | 재검증 스크립트 (감점 업종 열 포함) | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 기준 | 결과 |
|---|---|---|
| 재현성 | 같은 입력이면 같은 결과 | ✅ 순수 함수, 도메인 테스트 |
| 지연 | 브리프 단계 증가 1초 이내 | ⚠️ 검증 자체는 문자열 대조뿐. 다만 장중 첫 회차(#273)가 검색·지수 조회 67초로 90초 제한 초과 — 이 기능이 바꾼 구간은 아님. #301 은 62초(체제 계산 포함) |
| 비용 | +20% 이내 (기준 $0.060) | ✅ $0.032 (#301) |
| 저장 | TEXT, 12,000자 이내 | ✅ 3,961자 |
| 호환 | 옛 행 복원 | ✅ 저장소 테스트, 옛 브리프 카드 표시 테스트 |

### 3.3 Deliverables

| 구분 | 내용 |
|---|---|
| 신규 | `idt/src/domain/market_analysis/macro_risk.py`, `idt/db/migration/V109__ma_market_brief_research_text.sql`, `idt/scripts/replay_macro_brief_risk.py`, `idt/tests/domain/market_analysis/test_macro_risk.py` |
| 수정 (백엔드) | 도메인 `macro_brief.py`, 응용 `verdict_parser.py`·`macro_brief.py`·`judgement.py`·`default_prompts.py`·`ports.py`, 인프라 `models.py`·`brief_repository.py`, 테스트 7개 |
| 수정 (프론트) | `types/marketAnalysis.ts`, `utils/marketAnalysis.ts`, `MarketBriefCard.tsx`, 테스트 2개 |
| 로컬 환경 | V109 적용, `market_brief` 지침 초기화(1,409자) |

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 | 조건 |
|---|---|---|
| 강등 실사례(실데이터) | 장중 브리프 1건에 high 이벤트가 0건 | high 가 나오는 회차 — 수동 회차 반복 또는 자동 회차 스위치 켬 |
| SC-6 실제 화면 | 위와 같음 | 강등 이벤트가 생긴 회차 |
| 브리프 단계 장중 지연 | 첫 장중 회차에서 90초 제한 초과(검색·지수 67초) | 반복되면 단계별 시간 측정 후 제한 조정 — 별도 작업 |
| live 전환 판단 | shadow 표본이 적음 | 강등 분포·legacy 차이 표본이 쌓인 뒤 |
| 배포 | — | V109 → 백엔드 → 프론트 → `market_brief` 지침 되돌리기(1,409자) |

### 4.2 범위 밖 관찰

- 회차 #301 이 매수 판단 실행 `4f9c5707-daae-4faf-8253-ff86239757f0`(삼성중공업)의 `direct_answer` 노드(#178 경로)에서 10:16 부터 멈춤. 브리프 단계와 무관 — 해당 작업에서 확인하기로 함.
- 로컬 자동 회차 스위치가 꺼져 있어 예약 회차는 `skipped(DISABLED)`.

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 항목 | Check | Act-1 후 |
|---|---|---|
| Structural | 97% | 97% |
| Functional | 95% | 98% |
| Contract | 100% | 100% |
| Overall | 95% | ≈ 98% |

### 5.2 Resolved Issues

| ID | 내용 | 해결 |
|---|---|---|
| G-1 (Important) | JSON 원문의 `\"`·`\n` 이 정당한 인용을 막음 | `unescape_research` — 원문만 한 번에 풂, 테스트 4건(수정 전 실패 확인) |
| G-2·4·5·7 | 설계·계획 문서와 코드 차이 | Plan·Design v0.2 |
| G-8 | 재검증 스크립트 감점 업종 미출력 | 열 추가 |
| 병합 충돌 | #172·#173 선머지로 `test_default_prompts.py` 충돌 | 양쪽 테스트 유지, force push 대신 merge |

## 6. Lessons Learned

### 6.1 Keep

- 날짜 원문 대조와 같은 방식(LLM 값은 원문에 있을 때만 쓴다)을 심각도에도 적용해 설계 판단이 빨랐다.
- 기존·새 규칙을 함께 기록해 두니 shadow 표본에서 바로 비교할 수 있는 구조가 됐다.
- 독립 갭 분석이 실데이터 형식(JSON 원문)에서만 드러나는 결함을 실측 전에 잡았다.

### 6.2 Problem

- 표본 테스트 원문을 평문으로 만들어 실제 원문 형식(`json.dumps`)을 놓쳤다(G-1).
- 셸 heredoc 이 `\\` 를 `\` 로 바꿔 백슬래시 테스트가 탭을 검사하고 있었다.
- 실측 당일 8000 서버가 다른 작업 worktree 코드로 떠 있었고, 자동 회차 스위치도 꺼져 있었다 — 환경 확인에 시간이 들었다.

### 6.3 Try

- 원문을 다루는 규칙 테스트는 실제 수집 경로(`_body`)와 같은 형식의 픽스처를 쓴다.
- 백슬래시·한글이 든 테스트 문자열은 Edit/Write 도구로만 쓴다.
- 실측 시작 전 체크: 서버 코드 경로(`psutil.Process(pid).cwd()`), 대시보드 응답의 새 키, 자동 회차 스위치.

## 7. Process Improvement Suggestions

| 항목 | 제안 |
|---|---|
| 실측 단계 | Design 의 실측 모듈에 "서버 코드 경로·스위치 확인"을 첫 항목으로 넣는다 |
| 병렬 갈래 | 같은 지침 테스트 파일 끝에 각자 추가하는 패턴은 충돌이 잦다 — 머지 순서를 미리 정한다 |
| 서브에이전트 | 결과 본문이 유실되면 파일 출력으로 다시 받는다 |

## 8. Next Steps

### 8.1 Immediate

1. 이 보고서·분석 문서 갱신을 커밋 (archive 와 함께)
2. `/pdca archive macro-brief-high-scope`

### 8.2 Next

- 강등 실사례·화면 확인 (수동 회차 또는 자동 회차 켠 뒤)
- 비교 문서 §4 다음 순서: 3번(목표가·손익비 충돌 데이터 집계)

## 9. Changelog

### v1.0.0 (2026-12-01)

- 시장 브리프 high 리스크를 원문 인용으로 확인한 뒤에만 감점 (PR #174)
- JSON 원문 이스케이프 대조 수정, 문서 v0.2 (PR #177)

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-01 | 완료 보고서 — 정적 95%→98%, 실측 #273·#301 | 배상규 |
