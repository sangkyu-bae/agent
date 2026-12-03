# ma-journal-recall Analysis Report

> **Feature**: ma-journal-recall (prism 비교 §4 후보 8 — 매매일지 기억)
> **Date**: 2026-12-02
> **Code**: worktree `wt/ma-journal-recall` (feat/ma-journal-recall, 미커밋, base 8e1a988)
> **Docs**: Plan v0.1, Design v0.3
> **Method**: gap-detector 정적 대조(독립) + 메인 세션 회귀·커버리지·로컬 V113·로컬 저널 재현

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 저널을 쓰지만 판단은 보지 않는다 — 과거 경험이 원칙(운영자 활성화)을 거쳐야만 판단에 닿는다 |
| **WHO** | 시장 분석 운영자(P2) |
| **RISK** | 표본 2건(고르는 품질 검증 어려움), 저널 교훈이 지시처럼 읽혀 판단을 끌고 감, 원칙과 역할 겹침, 참고 자료 길이 증가, V113 배포 순서, 매수·매도 지침 두 곳 변경 |
| **SUCCESS** | 고르기 표 테스트, shadow 에서 LLM 입력 불변 + gate 기록, on 에서 블록(최대 3건·사실만), 매수·매도 양쪽, 로컬 2건 재현 |
| **SCOPE** | 저널 고르기·블록·모드, 매수·매도 판단. 임베딩 유사도·태그 매칭·원칙 자동 활성화는 범위 밖 |

---

## Strategic Alignment

- 저널을 판단 시점에 다시 꺼내 사실로만 보여 준다. 규칙은 활성 원칙(그대로). 매수·매도 모두.
- 진입·청산 판정은 모든 모드에서 불변. off·shadow 에서 LLM 입력 불변(매수 `_context` 빈 값 거름, 매도 `filter(None, …)`).

### Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 고르기 표 | ✅ | `test_journal_recall.py` R1 |
| SC-2 shadow 입력 불변 | ✅ | 매수 jr2, 매도 `test_s1_shadow_input_equals_off_input`(두 포지션 모두 off 와 같음) — Act-1 |
| SC-3 on 블록 | ✅ | jr3(매수 위치), s1_on(매도 위치), R2 문구 |
| SC-4 로컬 재현 | ✅ | 강한 하락·다른 종목 → HC홈센타(같은 체제), 삼성전자 → [E2E] 삼성전자(같은 종목), 강세 → 없음 |
| SC-5 회귀·계약·지침 길이 | ✅ | 백엔드 1149·프론트 541 passed(Act-1 후 백엔드 재실행, 프론트 utils·과거 거래 457 passed), 매수 3024→3081·매도 1626→1683자 |
| SC-6 장중 shadow 실측 | ⏸ | 이월 |

## Match Rate (정적)

| Structural | Functional | Contract | Overall |
|:-:|:-:|:-:|:-:|
| 97% | 96% | 100% | **97.8%** (Check) |
| 100% | 100% | 100% | **100%** (Act-1) |

정합 확인: 매도 회차당 조회 1회, 보유 중 포지션 제외(`status=closed`), 진입 체제는 `buy_decision_id` 외부 조인, KST 날짜, 모드 값 `on` 일관(백엔드 Literal·검증·프론트), 조회 실패 경고 로그 + `{mode, error}`, 시세 없음 경로 기록.

## Gap List (Critical 0)

| # | 심각도 | 확신 | 위치 | 내용 | 수정안 |
|---|---|:-:|---|---|---|
| G-1 | Important | 80% | `test_journal_recall_sell.py` | 매도 shadow 가 off 와 LLM 입력이 같은지 비교하는 테스트 없음(SC-2 증거) | off·shadow 입력 비교 추가 |
| G-2 | Minor | 75% | `journal_repository._case` | `lessons or []` — 문자열이면 글자, dict 면 키로 나뉨 | list 일 때만 |
| G-3 | Minor | 95% | 프론트 `utils`·`types` | 새 함수·타입을 기존 fundamental-gate JSDoc 과 대상 사이에 넣어 주석이 밀림 | 주석 위치 복원 |
| G-4 | Minor | 70% | `journal_repository.py` | 클래스 안 빈 줄 2개·불필요 줄바꿈(ruff format 과 다름) | 정리 |
| G-5 | Minor | 70% | `judgement._recall` | 대상 체제가 없으면 neutral 로 바뀌어 neutral 저널과 매칭(매도는 None 이면 매칭 안 함) — 매수·매도 불일치 | 원래 체제 값(None 그대로) 사용 |
| G-6 | Minor(문서) | 90% | Design §3.5 | 도메인 상수 `REGIME_TEXT` 대신 응용 `REGIME_LABELS` 재사용 | Design 정정 |

참고: 매수 판단 실패(JUDGE_FAILED·PARSE_FAILED) 경로에는 기록이 남지 않음 — 재진입·재무 게이트와 같은 방식, SC-6 표본 해석 때 감안.

## Act-1 (2026-12-02)

| # | 처리 | 테스트 |
|---|---|---|
| G-1 | 매도 off·shadow 참고 자료 비교 테스트 추가(코드 변경 없음, 통과) | `test_s1_shadow_input_equals_off_input` |
| G-2 | `_lessons()` — 리스트일 때만 문자열 항목 | `test_recall_cases_keep_only_string_lessons` ×3 (Red 2 → Green) |
| G-3 | fundamental-gate JSDoc 을 원래 대상 위로 복원(utils·types) | eslint 0, 프론트 재실행 |
| G-4 | `recall_cases` 시그니처 한 줄·클래스 안 빈 줄 정리 | ruff format 통과 |
| G-5 | `_recall` 이 `target.regime or None` 사용, `regime` 인자 제거 | `test_jr7_missing_target_regime_does_not_match_by_regime` (Red → Green) |
| G-6 | Design v0.3 §3.5 정정 | — |

## Quality

- 커버리지: `journal_recall.py` 100%, `journal_recall_check.py` 100%.
- ruff·eslint 0(변경 파일), tsc 새 오류 없음. 기존 긴 함수 증가 1~3줄.
- 로컬 V113 적용(ma_setting.journal_recall_mode=shadow).

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-02 | 초안 — 정적 97.8%, Important 1·Minor 5 |
| 0.2 | 2026-12-02 | Act-1 — G-1~G-6 처리, 100% |
