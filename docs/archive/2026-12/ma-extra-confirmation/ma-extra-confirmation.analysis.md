# ma-extra-confirmation Analysis Report

> **Analysis Type**: Gap Analysis (Design ↔ 구현) + Plan Success Criteria + 재판정
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규
> **Date**: 2026-12-05
> **Design Doc**: [ma-extra-confirmation.design.md](../02-design/features/ma-extra-confirmation.design.md) (v0.1)
> **대상 코드**: worktree `wt/ma-extra-confirmation` (base `cae77cc`, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 약세장에서 점수·모멘텀만으로 진입한다 — prism 국면 매트릭스의 '추가 확인'만 아직 없다 |
| **WHO** | 시장 분석 운영자(P2) — shadow 기록·판단표를 보고 live 전환을 결정하는 사람 |
| **RISK** | ① 브리프가 꺼져 있거나 업종을 모르면 한 요소만 남아 판정이 수급 하나에 좌우 ② 5일 누적 순매수 > 0 이 너무 느슨하거나 빡빡함 ③ 같은 진입부를 고치는 ma-position-sizing(V118)과 충돌 |
| **SUCCESS** | 판정 단위 테스트(요소별·체제별·재료 없음), off·shadow 판단 불변, live 차단, 로컬 표본 재판정으로 막힘 대상 비율 제시, 실회차 shadow 기록 |
| **SCOPE** | 도메인 판정 → 매수 판단 기록·live 사유 → 설정·V119·API·프론트 → 판단표 장치 행 → 재판정·실측 |

---

## 1. 결과 요약

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 100% | 설계 §9 의 파일·층 배치 그대로 (domain 1·application 1 신규, V119, judgement·설정·판단표·저장·API·프론트) |
| Functional | 97% | 규칙·모드·기록·사유·가정 게이트 반영이 설계대로. 설계 문서와 어긋난 표기 2건(G-2·G-3) |
| Contract | 100% | 설정 API 두 필드 ↔ 프론트 타입·저장 본문, 기록 `gate.extra_confirmation` ↔ `ExtraConfirmationRecord` |
| Runtime | 90% | 신규 테스트 백엔드 41·프론트 5, 재판정 설계 수치 일치, 전체 회귀 신규 실패 0. 실회차(SC-6)는 휴장으로 미확인, 판단표 화면(SC-5) 미확인 |
| **Overall** | **95.75%** | 15 + 24.25 + 25 + 31.5 |

---

## 2. Plan Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 단위 테스트 | ✅ | `test_extra_confirmation.py` 24건 — 요소별·모름·둘 다 모름·필요 0/1/2·`smart_net_5d = 0` 경계 |
| SC-2 | off·shadow 판단 불변, shadow 기록 100% | ✅ | `test_xc_off_records_nothing`, `test_xc_shadow_records_without_changing_the_gate`(결정·통과·사유 동일). 실회차 기록 100% 는 SC-6 과 함께 이월 |
| SC-3 | live 차단·충족 시 통과 | ✅ | `test_xc_live_blocks_with_the_reason`, `test_xc_live_flow_met_adds_no_reason`, 둘 다 모름 = 막지 않음(체크 테스트) |
| SC-4 | 로컬 재판정 표 | ✅ | §2.1 |
| SC-5 | 판단표 행 표시 | ⚠️ | 도메인 GATE 규칙 테스트·프론트 T1 통과, 실제 화면 미확인 |
| SC-6 | 실회차 shadow 기록 | ❌ (이월) | 회차 659(worktree 코드, 중립 필요 1 로 임시 설정)가 **토요일 휴장(HOLIDAY)**으로 skipped — 매수 판단 0건. 평일 장중 재시도 |
| SC-7 | 회귀 없음 | ✅ | 백엔드 15,785 통과 / 63 실패 = 기준 목록과 동일(신규 0). 프론트 단독 실행 2,488 통과 / 10 실패 = 기준 10건·5파일 |

### 2.1 코드 경로 재판정 (scratchpad `xc/xc_repro.py`, 실제 `check_extra_confirmation`)

| 체제 | 통과 | 막힘 대상 | 판정 안 함 | 기록 없음 |
|---|:-:|:-:|:-:|:-:|
| 강한 약세 (45) | 13 | 5 | 27 | — |
| 중립 (38) | — | — | — | 38 (필요 0) |

추가 차단(실제 게이트 통과 ∧ 막힘 대상) 0. Design §1.1 과 같다. 강한 약세 45건은 모두 브리프 이전이라 주도 업종은 전부 '모름'.

---

## 3. 설계 대조

| 설계 | 구현 | 일치 |
|---|---|:-:|
| §3.1 `confirm`·`flow_status`·`leader_status`·`required_for`·사유 | `src/domain/market_analysis/extra_confirmation.py` | ✅ |
| §3.1 둘 다 모름 = 판정 안 함, 필요 2 + 하나만 앎 = 막힘 대상 | `Confirmation.determined`·`would_block` | ✅ |
| §1.2 주도 업종은 `MacroAdjustment.codes` 재사용 | `judgement._extra_confirmation` 이 `macro.codes` 전달, `NO_BRIEF`·`SECTOR_UNKNOWN`·`SECTOR_NOT_RANKED` = 모름 | ✅ |
| §2.1 `extra_reasons` → 실제·가정 게이트 | `*xc.reasons` 추가, 가정 게이트 반영 테스트(G-1 로 강화) | ✅ |
| §3.4 기록, 정상 기록엔 `error` 키 없음 | `extra_confirmation_check._record`, 예외는 `failed_check` | ✅ |
| §3.2 설정·검증 | 모드 3값, 체제 키 ⊆ Regime, 0~2 | ✅ (기본값 표기 G-2) |
| §3.3 V119 | 2개 ALTER, COMMENT, 모델 일치 테스트 | ✅ |
| §4 API | `SettingsBody`·`_settings_out` | ✅ |
| §5 UI | 카드·근거 줄·판단표 라벨·사유 라벨 | ✅ (줄 형식 G-3) |
| §10 함수 40줄 | 신규 함수 모두 ≤ 19줄 | ✅ |

---

## 4. Gap 목록

| ID | 심각도 | 내용 | 처리 |
|----|:-:|------|------|
| G-1 | Important | FR-08 테스트가 `if` 조건부 단언이라 조건이 안 맞으면 검사 없이 통과할 수 있었다 | **Check 중 수정** — 무조건 단언 + 수급 충족이면 `would_pass` True 인지 대조(사유 때문에 막힌 것 확인) |
| G-2 | Minor | Design §3.2 기본값은 `{bear:1, strong_bear:1}` 인데 구현은 체제 5개를 모두 가진 dict(나머지 0) — 화면 입력칸을 위해 | Design 동기화 |
| G-3 | Minor | Design §5 근거 줄 예시와 구현 형식이 다름(구현은 `충족 없음 · 미충족 수급 · 모름 주도 업종`) | Design 동기화 |
| G-4 | Minor | 비교 문서 §4.2 갱신(A 완료·B 진행)을 Plan §9 에서 이 PR 에 넣기로 했는데 아직 안 함 | PR 전에 반영 |
| G-5 | Minor | 프론트 module-4 는 테스트를 먼저 썼지만 실패 확인 없이 구현까지 한 번에 돌림(TDD 순서) | 기록만 |

Critical 없음.

---

## 5. 범위 밖 관찰

- **8000 포트 유령 리스너**: 어제 서버의 multiprocessing 자식이 소켓 핸들을 물려받아 부모 종료 후에도 LISTEN — 새 서버가 bind 실패한 채 옛 코드가 응답했다. 이 때문에 회차 658 이 master 코드로 시작됐다(휴장 skipped, 비용 0). 레시피를 메모리에 기록.
- **V118**: PR 직전 ma-position-sizing(#243, V118)이 먼저 머지 → rebase 로 충돌 9파일 해결(양쪽 필드 모두 유지), 번호 순서 정상. 합친 뒤 시장 분석 백엔드 1,388·프론트 578 통과(설정 탭 저장 테스트 3개는 묶음 실행 때 5초 간헐 초과, 단독 통과).
- 강한 약세 표본이 전부 브리프 이전이라 주도 업종 요소의 실제 분포는 아직 모른다 — 약세 회차가 쌓인 뒤 판단표로 확인.

---

## 6. 처리 (2026-12-05)

- G-1: Check 중 테스트 강화(코드 변경 없음).
- G-2·G-3: Design v0.2 동기화.
- G-4: 비교 문서 §1 매수 게이트 행·§4.2 A·B 완료 표시·갱신 줄 추가.
- G-5: 기록만.

Functional 97 → 100%. **Overall 96.5%** (15 + 25 + 25 + 31.5).

## 7. 결론

96.5%. 남은 것은 SC-5 화면·SC-6 실회차(평일 장중, 약세 체제가 아니면 중립 필요 개수를 잠깐 1 로) 이월.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 0.1 | 2026-12-05 | 초안 — 재판정·전체 회귀(백엔드 단독·프론트 단독)·실회차 휴장 | 배상규 |
| 0.2 | 2026-12-05 | G-2·G-3·G-4 문서 반영, 96.5% | 배상규 |
