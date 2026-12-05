# ma-extra-confirmation Completion Report

> **Summary**: 약한 체제(기본 약세·강한 약세)의 신규 매수에 '추가 확인 요소'를 코드로 요구한다. 요소는 외국인+기관 5일 누적 순매수 > 0 과 시장 브리프 강도 상위 업종 두 가지이며, 모르는 요소는 세지 않고 둘 다 모르면 판정하지 않는다. 기본 shadow(기록만), live 면 `EXTRA_CONFIRMATION` 사유로 진입을 막는다. prism 국면 매트릭스와의 마지막 차이를 메웠다.
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: Completed (미커밋 — PR 대기)
> **Plan / Design / Analysis**: [plan](../01-plan/features/ma-extra-confirmation.plan.md) · [design v0.2](../02-design/features/ma-extra-confirmation.design.md) · [analysis v0.2](../03-analysis/ma-extra-confirmation.analysis.md)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | ma-extra-confirmation (prism 비교 문서 §4.2 후보 B) |
| 출처 | prism 국면 매트릭스의 '추가 확인' 열 — 우리 쪽에만 없던 마지막 항목 |
| 기간 | 2026-12-05 |
| 변경 규모 | 신규 domain 1·application 1·V119·테스트 3, 수정 domain 3·application 1·infra 2·API 1·프론트 6·테스트 8 |

### 1.2 Results Summary

| 항목 | 결과 |
|------|------|
| Match Rate | 95.75% → 문서 동기화 → **96.5%** |
| Success Criteria | **5/7 충족** (SC-5 화면·SC-6 실회차 이월) |
| 반복 | Check 중 테스트 강화(G-1), 문서 동기화 |

### 1.3 Value Delivered

| Perspective | 결과 |
|-------------|------|
| **Problem** | 약세장에서도 점수·모멘텀만 맞으면 진입했다. prism 은 약세 두 단계에서 확인 요소 1개를 더 요구한다. |
| **Solution** | 체제별 필요 개수(기본 약세·강한 약세 1)와 코드로 세는 확인 요소 두 개. 주도 업종은 이미 계산된 브리프 보정 코드(`TOP_STRENGTH`)를 그대로 읽어 보정과 어긋나지 않는다. 분산일 게이트와 같은 모양(사유는 live 만, 기록은 필요 개수 > 0 인 체제만). 추가 MCP·LLM 호출 0, 지침 변경 없음. |
| **Function/UX Effect** | 로컬 강한 약세 45건 재판정: 통과 13 · 막힘 대상 5(판정 가능 18 중 28%) · 판정 안 함 27, 추가 차단 0. 설정 탭에서 모드·체제별 개수, 판단 근거 한 줄, 판단표 '약세 추가 확인' 행, 미진입 사유 '약세 추가 확인 부족'. |
| **Core Value** | 운영자가 판단표로 막힘 대상·추가 차단 수를 보고 live 를 켜면, 약세장 진입이 수급이나 업종 강도가 받쳐 주는 종목으로 좁혀진다. 같은 데이터면 같은 결과다. |

---

## 2. Key Decisions & Outcomes

| 단계 | 결정 | 따름 | 결과 |
|---|---|:-:|---|
| Plan | 확인 요소는 코드 2개만(수급·주도 업종) — 저평가·촉매(LLM) 제외 | ✅ | LLM 판정 흔들림이 게이트로 번지지 않음 |
| Plan | 체제별 개수, 기본 약세·강한 약세 1 | ✅ | prism 표와 같은 구조 |
| Plan | 모르는 요소는 빼고 둘 다 모르면 막지 않음 | ✅ | 브리프 이전 기록 27건은 '판정 안 함' |
| Plan | 전용 모드 shadow, V119, position-sizing 과 충돌 피함 | ✅ | position-sizing(#243, V118)이 먼저 머지 — 최신 master 로 rebase, 충돌 9파일(같은 자리 필드 추가) 해결, V118 → V119 순서 그대로 |
| Design | C안(새 domain + 체크 객체, `extra_reasons`) | ✅ | 기존 게이트 코드 무변경 |
| Design | 주도 업종은 `MacroAdjustment.codes` 재사용 | ✅ | 강도 계산 중복 없음 |

---

## 3. Success Criteria

| SC | 내용 | 상태 | 근거 |
|----|------|:----:|------|
| SC-1 | 판정 단위 테스트 | ✅ | domain 24건 |
| SC-2 | off·shadow 판단 불변 | ✅ | 판단 테스트 |
| SC-3 | live 차단·통과 | ✅ | 판단·체크 테스트, 가정 게이트 반영(G-1 로 강화) |
| SC-4 | 로컬 재판정 표 | ✅ | 코드 경로 재판정 = Design §1.1 |
| SC-5 | 판단표 화면 | ⚠️ | 테스트만 |
| SC-6 | 실회차 shadow 기록 | ❌ 이월 | 토요일 휴장(회차 659 HOLIDAY) |
| SC-7 | 회귀 없음 | ✅ | 백엔드 63=기준·신규 0, 프론트 10/5파일=기준 |

---

## 4. 배포·운영

- 순서: **V119 → 백엔드 → 프론트**. 지침·MCP 변경 없음.
- V118(ma-position-sizing, #243) 다음 V119 — 번호 공백 없음, `outOfOrder` 불필요.
- 로컬 DB 에 V119 적용됨(재적용 금지).
- 기본 shadow — 배포 직후 판단은 바뀌지 않는다.

## 5. 이월

| 항목 | 내용 |
|---|---|
| SC-6 | 평일 장중 회차 1회 — 약세 체제가 아니면 중립 필요 개수를 잠깐 1 로(scratchpad `xc/set_xc.py`) 돌린 뒤 0 으로 복구 |
| SC-5 | 판단표 '약세 추가 확인' 행 화면 확인 |
| live 결정 | 약세 체제 표본 20건 이상 — 막힘 대상·추가 차단 수, 주도 업종 '모름' 비율 |
| 기준 조정 | `> 0` 이 약세장에서 빡빡하면 금액 문턱을 `judgement_params` 로 |
| 설정 탭 테스트 | 설정 카드가 늘어(position-sizing·추가 확인) '저장' 테스트 3개(index·positionSizing·extraConfirmation)가 시장 분석 묶음 실행 때 5초 제한을 간헐적으로 넘김 — 단독 실행 통과. 카드 접기·탭 분리 또는 테스트 제한 상향 (ma-regime-price-limits 이월과 같은 문제) |

## 6. 학습 포인트

- 조건부 단언(`if … assert`)은 조건이 안 맞으면 아무것도 검사하지 않는다 — 대조 케이스(사유 없을 때 통과)와 함께 무조건 단언한다.
- 백엔드·프론트 전체 회귀를 동시에 돌리면 둘 다 느려지고 프론트 일부가 시간 초과로 실패한다 — 차례로 돌린다.
- uvicorn 부모를 꺼도 multiprocessing 자식이 8000 포트 소켓을 물려받아 옛 코드가 응답할 수 있다 — 응답에 새 필드가 없으면 `spawn_main` 자식부터 찾는다.

---

## Version History

| Version | Date | Changes | Author |
|---|---|---|---|
| 1.0 | 2026-12-05 | 완료 보고서 | 배상규 |
