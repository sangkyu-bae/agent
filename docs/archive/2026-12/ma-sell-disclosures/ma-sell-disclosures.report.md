# ma-sell-disclosures Completion Report

> **Feature**: 매도 판단에 보유 중 공시 주입 (prism 비교 §4 후보 2)
> **Project**: sangplusbot — idt 시장 분석
> **Period**: 2026-11-30 ~ 2026-12-01
> **Author**: 배상규
> **Status**: 구현·Check 완료, 미커밋. SC-5 장중 실측 이월

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 출처 | `docs/research/prism-insight-comparison.md` §4 후보 2, §4.1 단계 1(1·5와 병렬) |
| 작업 위치 | worktree `../wt/ma-sell-disclosures`, 브랜치 `feat/ma-sell-disclosures` (base master c59d706) |
| 설계안 | C — 도메인 판별 정책 + application 조회·블록 함수, `PositionManager` 생성자 불변 |
| 마이그레이션 | 없음 (`ma_decision.gate` JSON 키 추가) |

### 1.2 Results Summary

| 지표 | 결과 |
|---|---|
| 정적 매치율 | 98.4% (Structural 100 / Functional 96 / Contract 100) → Act-1 후 남은 갭은 범위 밖 참고 1건 |
| 요구사항 | FR-01~FR-10 10/10 |
| 성공 기준 | SC 5/6 충족, SC-5(장중 실측) 이월 |
| 테스트 | 시장 분석 묶음 769 passed (신규·추가 테스트 57건) |
| 커버리지 | `disclosure.py` 100%, `sell_disclosures.py` 99%, `positions.py` 97% |
| 변경 규모 | 신규 코드 2파일, 수정 3파일, 테스트 신규 2·추가 2 |

### 1.3 Value Delivered

| 관점 | 내용 |
|---|---|
| **Problem** | 매도 지침은 "상장폐지·거래정지 사유 공시면 sell"이라고 예시했지만, 매도 에이전트의 참고 자료와 도구에는 공시가 없었다. |
| **Solution** | 회차 ② 보유 관리에서 서버가 종목마다 DART `list_disclosures` 를 일봉 조회와 함께 1회 호출하고, 진입일(KST) 이후 공시만 남긴다. 보고서명 키워드로 9개 범주의 중대 공시를 코드가 판별한다. |
| **Function/UX Effect** | 매도 참고 자료의 `[포지션]` 다음에 `[중대 공시 — 서버 판별]`·`[보유 중 공시 — 진입 이후]` 블록이 들어간다(합계 2,000자 이내). 매도 판단 reason 에 `공시:` 줄이 생긴다. 결정론 청산·판단 생략을 포함한 매도 기록 8개 경로 모두 `gate.disclosures` 를 남긴다. |
| **Core Value** | 지침과 입력이 맞춰졌다. 판별은 재현 가능한 코드이고 표시만 하므로 청산 규칙·진입 수·에이전트 도구는 바뀌지 않는다. DART 가 없거나 실패해도 결과는 이전과 같다. |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 진입 이후 공시 블록 포함, 진입 전 제외 | ✅ | T10 (`test_sell_disclosures.py`), T17 (`test_position_manager.py`) |
| SC-2 중대 범주 판별 표 | ✅ | T1~T5, G3·G4 테스트 (`test_disclosure_policy.py`) |
| SC-3 모든 매도 경로 `gate.disclosures` | ✅ | T18 — 결정론 청산·ROLE_UNMAPPED·JUDGE_FAILED·PARSE_FAILED·hold·sell·adjust·ADJUST_REJECTED |
| SC-4 DART 미설정·오류·예외에서 결과 동일 | ✅ | T19, T9·T12·T13·T14 |
| SC-5 장중 실측 1회 | ⏸ 이월 | 평일 장중, 매도 지침 reset 후 |
| SC-6 지침 상한·묶음 통과 | ✅ | 매도 지침 1,398 → 1,626자(상한 4,000), 769 passed |

**성공률: 5/6 (SC-5 이월)**

## 1.5 Decision Record Summary

| 단계 | 결정 | 따랐는가 | 결과 |
|---|---|:-:|---|
| Plan | 중대 공시는 표시만, 매도는 LLM | ✅ | `ExitPolicy`·`ExitReason` 불변. 오탐(G4)이 실제 청산으로 이어지지 않았다 |
| Plan | 조회 기간은 진입일 이후 최대 30일 | ✅ | `window_days`·`since_entry` (KST) |
| Plan | 모든 매도 기록에 gate 기록 | ✅ | `_base()` 한 곳에서 넣어 8개 경로가 이어받음 |
| Design | C안 (생성자 불변) | ✅ | 조립 코드·테스트 대역 변경 없음. 기존 테스트 17개 수정 없이 통과 |
| Design | 서버 호출, 에이전트 도구 불변 | ✅ | ROLE_TOOLS[SELL_JUDGE] = KIS 2개 (T22) |
| Do | 중대 블록 제목을 도메인 상수 `CRITICAL_HEADER` 로 | (변경) | 지침과 참고 자료 블록 이름이 같은 상수를 쓴다(T21). `default_prompts` 가 application 모듈을 import 하지 않게 도메인에 둠 |
| Check | Minor 7건 모두 수정 | ✅ | G1 합계 상한, G4 철회·종결·종료 등 — §5.2 |

---

## 2. Related Documents

| 단계 | 문서 |
|---|---|
| Plan | `docs/01-plan/features/ma-sell-disclosures.plan.md` (v0.2) |
| Design | `docs/02-design/features/ma-sell-disclosures.design.md` (v0.3) |
| Analysis | `docs/03-analysis/ma-sell-disclosures.analysis.md` |
| 출처 | `docs/research/prism-insight-comparison.md` §4 |

---

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|:-:|
| FR-01 | DART 조회, days = 경과일 1~30, 일봉과 `asyncio.gather` | ✅ |
| FR-02 | 진입일(KST) 이전 공시 제거, 최신순 유지 | ✅ |
| FR-03 | 9개 범주 판별 (상장폐지·매매거래정지·관리종목·공개매수·감사의견 비적정·회생·부도·횡령배임·불성실공시) | ✅ |
| FR-04 | 정정 접두어 제거·`corrected` 기록, 판별 실패는 일반 | ✅ |
| FR-05 | 블록 위치(`[포지션]` 다음), 20줄·합계 2,000자 상한 | ✅ |
| FR-06 | 상태별 문구 ok·empty·failed·off | ✅ |
| FR-07 | `gate.disclosures` = status·since·count·truncated·error·critical | ✅ |
| FR-08 | 실패 흡수, 경고 로그(request_id·position_id·error_code·exception) | ✅ |
| FR-09 | 매도 지침 `[공시]` 3줄, reason `공시:`, sell 예시 교체("실적 악화 공시" 삭제) | ✅ |
| FR-10 | 프론트 `DisclosureGateRecord`·`DisclosureGateFlag` | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 재현성 | 판별은 키워드 표(코드) — LLM 판단 없음 |
| 안정성 | DART 실패·미설정에서 결정 동일 (T19) |
| 비용 | LLM 호출 수 변화 없음. 참고 자료 증가 ≤ 2,000자 |
| 지연 | 일봉과 동시 조회 — 실측은 SC-5 에서 |
| 규칙 | 함수 40줄·if 2단계 준수, 도메인 외부 의존 없음, ruff 0건 |

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 도메인 (신규) | `idt/src/domain/market_analysis/disclosure.py` |
| application (신규) | `idt/src/application/market_analysis/sell_disclosures.py` |
| application (수정) | `positions.py` (`_track` gather, `_base`, `_context`), `default_prompts.py` (SELL_JUDGE) |
| 프론트 (수정) | `idt_front/src/types/marketAnalysis.ts` |
| 테스트 | `test_disclosure_policy.py`(신규), `test_sell_disclosures.py`(신규), `test_position_manager.py`(T17~T20), `test_default_prompts.py`(T21·T22) |

---

## 4. Incomplete Items

### 4.1 Carried Over

| 항목 | 이유 | 다음 |
|---|---|---|
| SC-5 장중 실측 | 평일 장중·보유 포지션 필요 | 매도 지침 reset → 회차 1회. 참고 자료 블록, `gate.disclosures`, ② 단계 시간 확인 |
| DART 실응답 확인 | 로컬 8011 MCP 직접 호출이 `Session terminated` 로 거절 | SC-5 회차 로그에서 거래소 공시(I 유형, 비고 `유`·`코`) 포함 여부 확인 |
| 판별 표 보정 | 표본 없음 | SC-5 표본으로 키워드·해제어 보정(테스트 표와 함께) |
| 커밋·PR | 사용자 요청 전 | 1번 갈래(`macro-brief-high-scope`)와 매도·매수 지침 파일이 겹침 → 나중 머지 쪽 rebase |

### 4.2 Out of Scope (그대로 둠)

- 중대 공시 자동 청산(새 ExitReason) — 표본을 본 뒤 별도 결정
- 판단 기록 화면에 공시 표시 UI — 타입만 추가
- G8: 기존 결정론 청산 gate 의 `peak` 키가 프론트 타입에 없음 (이 기능 이전부터)

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 후 |
|---|:-:|:-:|
| Structural | 100% | 100% |
| Functional | 96% | 100% |
| Contract | 100% | 100% |
| 종합 | 98.4% | 100% (G8 참고 제외) |

### 5.2 Resolved Issues (Act-1)

| # | 문제 | 조치 |
|---|---|---|
| G1 | 중대 블록을 자르지 않아 합계 2,537자 재현 | 중대 블록 1,200자 상한 + 공용 `_fit()` |
| G2 | 제출인 줄바꿈 미정리 | `_one_line()` 적용 |
| G3 | ASCII 공백만 제거 | `"".join(text.split())` |
| G4 | `공개매수철회신고서`·`회생절차종결결정` 오탐 재현 | 해제어에 철회·종결·종료 |
| G5 | 테스트 단언 누락 | empty 모양, 로그 1회 |
| G6·G7 | Plan days 식·SC-6 문구, Design 함수 누락 | Plan v0.2, Design v0.3 |

---

## 6. Lessons Learned

### 6.1 Keep

- **지침이 가리키는 블록 이름을 상수로 묶고 테스트로 대조한다.** 처음 블록 제목(`…, 제목 기준]`)과 지침 문구가 달랐던 것을 구현 중에 잡았다.
- **모든 기록 경로를 초안 하나(`_base`)에서 파생시킨다.** 8개 경로를 개별 수정하지 않아도 됐고 T18 한 테스트로 확인했다.
- **독립 검토자의 갭을 메인에서 재현한 뒤 고친다.** G1·G4 는 실제 값(2,537자, 오탐 제목)으로 확인했다.

### 6.2 Problem

- 설계 단계에서 "중대 블록은 자르지 않음"과 "합계 2,000자"를 함께 적어 서로 충돌했다.
- Plan 의 반대 키워드(종료·철회)가 Design 표로 옮겨지지 않았다.
- gap-detector 는 Write·Bash 가 없어 파일 출력이 실패했고, 본문은 하위 에이전트 transcript 에서 꺼냈다.
- bash heredoc 안의 `\n` 이 실제 줄바꿈으로 들어가 테스트 문자열이 두 번 깨졌다.

### 6.3 Try

- Plan 위험 완화 항목을 Design 표로 옮길 때 항목별로 대조한다.
- 상한·자르기 규칙은 설계에 "합계 상한 + 블록별 몫"으로 한 번에 적는다.
- 한글·이스케이프가 들어간 테스트 추가는 Edit/Write 도구로 한다.

---

## 7. Process Improvement Suggestions

| 영역 | 제안 |
|---|---|
| Check | gap-detector 에 파일 출력 대신 "최종 메시지에 전문"을 처음부터 요구하고, 비면 transcript 경로(`subagents/agent-<id>.jsonl`)에서 바로 추출 |
| Do | worktree 테스트는 메인 `idt/.venv` + `PYTHONPATH=.`, API 테스트는 `OPENAI_API_KEY=dummy` |
| 병렬 갈래 | 지침 파일을 고치는 갈래끼리는 머지 순서를 먼저 정한다(§4.1 규칙 그대로) |

---

## 8. Next Steps

### 8.1 Immediate

1. 커밋·PR (`feat/ma-sell-disclosures`)
2. 머지 후 로컬 매도 지침 reset → SC-5 장중 실측
3. `prism-insight-comparison.md` §1·§4 표의 2번 상태 갱신

### 8.2 Next PDCA Cycle

- prism §4.1 단계 2 — 후보 3(목표가·손익비 충돌) 미진입 사유 분포 집계
- SC-5 표본 후 판별 표 보정, 자동 청산 여부 재결정

---

## 9. Changelog

### 2026-12-01

- 추가: 보유 중 DART 공시 조회·중대 공시 판별(9범주), 매도 참고 자료 공시 블록, 매도 기록 `gate.disclosures`
- 변경: 매도 판단 지침 — `[공시]` 블록, reason `공시:` 줄, sell 예시
- 프론트: `gate.disclosures?` 타입

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-01 | 완료 보고서 — Check 98.4% → Act-1 후 갭 해소, SC-5 이월 | 배상규 |
