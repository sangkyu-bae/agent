# ma-fundamental-gate Analysis Report

> **Feature**: ma-fundamental-gate (prism 비교 §4 후보 7 — 약세장 펀더 하드 게이트)
> **Date**: 2026-12-01
> **Code**: worktree `wt/ma-fundamental-gate` (feat/ma-fundamental-gate, 미커밋, base 3b5836b)
> **Docs**: Plan v0.1, Design v0.2
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V112·로컬 기록 재판정

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 재무 미달 종목이 점수만 넘으면 진입할 수 있다 — 재무 필터가 LLM 점수표에만 있다 |
| **WHO** | 시장 분석 운영자(P2) — 진입 결과와 매수 근거를 보는 사람 |
| **RISK** | 표본 0건(규칙 효과 미검증), live 전환 시 약세장 진입 감소, LLM 재무 판정 흔들림이 게이트로 번짐, V112 배포 순서 |
| **SUCCESS** | 판정 표 테스트, shadow 에서 진입 판정 불변 + `gate.fundamental_gate` 기록, live 에서 사유 추가, 로컬 기록 재판정 |
| **SCOPE** | 약세·강한 하락 체제, fail 1개 이상(체제별 허용 수 JSON 조정), 모드 off/shadow/live. 점수표·지침·F 판정 방식은 바꾸지 않음 |

---

## Strategic Alignment

- 약세장 재무 필터를 코드 규칙으로 판정해 기록(shadow)하고 live 면 막는다. 매수 지침·점수표는 그대로(LLM 입력 불변).
- shadow 진입 판정 불변(fg_j2), live 사유는 브리프 가정 게이트에도 같은 인자로 들어간다(코드 확인), live F2(서버 값)로 덮어쓴 뒤 센다(fg_j7).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 판정 표 | ✅ | `test_fundamental_gate.py` U1·U2 |
| SC-2 shadow 무영향 + 기록 | ✅ | fg_j2 |
| SC-3 live 사유·would 반영 | ✅ | fg_j3·fg_j6, would 는 같은 `gate_args` (확인 테스트는 G-1 로 보강) |
| SC-4 로컬 기록 재판정 | ✅ | 강한 하락 45건 중 8건 막힘 대상(드림시큐리티 4·모베이스전자 2·삼현·다우기술), 그중 점수 통과 0 · 중립 23건 대상 아님 |
| SC-5 회귀·계약 | ✅ | 백엔드 관련 1112 passed, 프론트 MarketAnalysis 537 passed, API·설정 저장소·모델↔DDL |
| SC-6 장중 shadow 실측 | ⏸ | 이월 — 약세·강한 하락 체제 회차 필요 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 100% | 97% | 100% | **98.8%** |

정합 확인: `regime` 은 늘 `Regime` enum(`judgement.py`), `check()` 40줄 유지·섹터 다음 순서, 재무 확인 None·빈 dict·문자열·리스트 → 판정 불가, 프론트 GATE 사유 분리 정규식이 `, strong_bear` 앞에서 자르지 않음, 도메인은 도메인만 import, V112 COMMENT·`_ALTERS`.

## Gap List (Critical 0 · Important 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Minor | 85% | `test_buy_judgement.py` | live 재무 게이트가 브리프 가정 게이트(would)도 막는지 확인하는 테스트 없음 | fg_j8 추가 |
| G-2 | Minor | 95% | Plan Summary·FR-03·FR-08 | 사유 코드 `FUNDAMENTAL_FAIL`·"라벨은 기존 것" — Design·코드는 `FUNDAMENTAL_GATE`·새 라벨 '약세장 재무 미달' | Plan 정정 |
| G-3 | Minor | 90% | Design §5 | "약세·강한 하락" — 코드는 `REGIME_LABELS` 와 같게 "하락·강한 하락" | Design 정정 |
| G-4 | Minor | 70% | `fundamentalGate.test.tsx` | 라벨 값만 확인, 보류 사유 문자열(`GATE: FUNDAMENTAL_GATE(...)`) 번역은 미확인 | 단언 추가 |
| G-5 | Minor | 60% | `fundamental_gate.py` 시그니처 | `check: Any`(Design 은 `Mapping \| None`) — 형식 오류 입력을 받기 위한 것 | Design 정정 |

## Act-1 (2026-12-01, 사용자 결정: 지금 모두 수정)

| # | 조치 | 테스트 |
|---|---|---|
| G-1 | live 재무 게이트 사유가 브리프 가정 게이트(would)도 막는지 확인 — 코드는 이미 같은 `gate_args`, 확인 테스트 추가 | fg_j8 |
| G-2 | Plan v0.2 — 사유 코드 `FUNDAMENTAL_GATE`·라벨 '약세장 재무 미달' | — |
| G-3 | Design v0.3 §5 — 체제 표기 '하락·강한 하락'(`REGIME_LABELS`) | — |
| G-4 | 보류 사유 문자열 `GATE: …, FUNDAMENTAL_GATE(F2·F3, strong_bear)` 가 한 줄로 번역되는지 확인 | fundamentalGate.test.tsx |
| G-5 | Design v0.3 §3.1 — `check: Any`(형식 오류 입력 허용) | — |

추가 정정: Design v0.2 기록의 SC-4 건수("37건 중 8건" → "강한 하락 45건 중 8건").

재확인: 백엔드 관련 1113 passed, 프론트 MarketAnalysis·utils·types 537 passed(첫 재실행의 9건 실패는 시스템 부하 시간 초과 — 같은 묶음 재실행 0 실패), 변경 파일 ruff·eslint 0. **일치율 98.8% → 100%(정적)**.

## Quality

- 커버리지: `fundamental_gate.py` 100%, `fundamental_gate_check.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음. `_gate_and_enter` +3줄(기존 부채).
- 로컬 V112 적용(ma_setting.fundamental_gate_mode=shadow).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-01 | 초안 — 정적 98.8%, Minor 5 |
| 0.2 | 2026-12-01 | Act-1 — Minor 5건 반영, 100% |
