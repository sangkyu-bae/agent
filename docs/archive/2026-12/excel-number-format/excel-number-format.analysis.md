# excel-number-format Analysis Report

> **Summary**: Match Rate 98.8%. 설계 §3·§4·§8.1 전부 구현. Critical 0, Important 1(G-1 큰 수 서식 예외), Minor 9. SC 6/6 충족(화면 재시연 포함).
>
> **Project**: sangplusbot (idt 백엔드)
> **Date**: 2026-12-02
> **PR**: #194 (머지 `3b5836b`, 커밋 `4fa2dc6`)
> **Planning Doc**: [excel-number-format.plan.md](../01-plan/features/excel-number-format.plan.md)
> **Design Doc**: [excel-number-format.design.md](../02-design/features/excel-number-format.design.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 요청한 소수 자리가 반영되지 않고, 미리보기 숫자가 서식 없이 보여 보고서를 읽기 어렵다 |
| **WHO** | 엑셀 보고서를 받는 에이전트 사용자, 보고 에이전트를 만드는 P2 소유자 |
| **RISK** | ① `number:1` 같은 새 표기가 기존 타입 판정(합계 대상·값 변환)을 깨뜨림 ② 미리보기 문자열이 바뀌어 숫자를 다시 읽는 소비자(E2E 스크립트 등)가 깨짐 ③ 해석 못 하는 서식에서 잘못된 표시 |
| **SUCCESS** | 시연 재실행에서 달성률 셀 서식 `#,##0.0`·미리보기 `107.7`, 금액 미리보기 `14,440`. 기존 `number`·`percent` 표기 결과 무변화 |
| **SCOPE** | idt 백엔드만. 엑셀 생성기 의미 타입(검증·서식·합계·값 변환·계획 프롬프트) + 미리보기 리더 표시 문자열 |

---

## Strategic Alignment Check

### Success Criteria Status

| SC | 기준 | 상태 | 근거 |
|----|------|:--:|------|
| SC-1 | `number:1`·`percent:2`·`currency:0` 통과, 잘못된 표기 오류 | ✅ | `test_column_type_decimals.py` T-1~T-3 |
| SC-2 | `number:1` 서식 `#,##0.0`, 값 원값, 합계 대상 | ✅ | T-5, T-6 (`test_styled_excel_exporter.py` TestDecimalColumnTypes) |
| SC-3 | 미리보기 표시(천 단위·소수·%·날짜·General·모르는 서식) | ✅ | T-8, T-9 |
| SC-4 | 수식 셀 미리보기에도 서식 | ✅ | T-10 (`=SUM` → `16,440`) |
| SC-5 | 화면 재시연: 달성률 `#,##0.0`·미리보기 `107.7`·`14,440`, 불일치 0 | ✅ | 2026-12-01 12:10 UTC, 위키 시연 에이전트 재실행, verify.py 불일치 0 |
| SC-6 | idt 전체 회귀 신규 실패 0 | ✅ | master 기존 실패 + 환경 의존(ES 자격증명·부하 시간 초과) + 묶음 실행 DB 통합 오류(단독 통과)만 |

### Decision Record Verification

| 결정 | 출처 | 구현 |
|------|------|------|
| 표기 `타입:자릿수`(number·currency·percent, 0~6) | Plan 사용자 결정 | `spec_policies.py:34-35, 306-318` |
| 서식만, 값 반올림 없음 | Plan 사용자 결정 | T-6 원값 유지 확인 |
| 미리보기는 모든 xlsx | Plan 사용자 결정 | 단일 `ExcelPreviewReader` 경로 |
| C안: 해석 domain 한 곳 + domain 표시 규칙 | Design | F-1 5곳 모두 새 함수 경유(누락 없음) |

---

## 2. Gap Analysis

### 2.1 대조 결과

설계 §3.1(표기·서식 표), §3.2(표시 규칙 표), §4.1~4.4(변경 명세), §6 E-1·E-3·E-4, §8.1 T-1~T-11 모두 코드와 테스트에 있다. 레이어 방향(domain은 표준 라이브러리만)과 함수 40줄·중첩 2단계 규칙도 지켰다. 기존 표기의 `NUMBER_FORMATS`는 master와 동일(T-4·T-7 리터럴로 고정).

### 2.8 Match Rate

| 축 | 점수 |
|---|:-:|
| Structural | 100% |
| Functional | 95% (G-1 −4, G-2 −1) |
| Contract | 100% |
| Runtime | 100% |
| **Overall** | **98.8%** |

### 2.9 Gap List

| # | 심각도 | 내용 |
|---|:--:|------|
| G-1 | Important | `format_for_display`의 `Decimal.quantize`가 28자리 정밀도를 넘는 큰 수(예: 1e26 이상 + `#,##0.00`)에서 `InvalidOperation`을 내고, 아무도 잡지 않아 시트 미리보기 전체가 실패한다. 설계 §6 E-2(예외 → 원값) 위반. 사용자 첨부 파일에서만 생길 드문 경우 |
| G-2 | Minor | `parse_column_type`의 `isdigit()`가 위첨자 `²`를 통과시켜 `int()`에서 ValueError → 검증 재시도 경로를 못 탐. `isascii() and isdecimal()`로 |
| G-3 | Minor | T-8 "64자 초과" 케이스가 정규식 불일치로 None이 돼 길이 분기를 실제로 검증하지 않음 |
| G-4 | Minor | 첫 구역 `[Red]#,##0` → None 테스트 없음(동작은 맞음) |
| G-5 | Minor | `#,##0%`(천 단위+%)도 허용 — 엑셀과 같은 결과, 설계 표에 미기재 |
| G-6 | Minor | 서식 저장이 설계 의사코드(리스트)와 달리 General 제외 dict — 결과 동일, 의도적 |
| G-7 | Minor | 숫자 헤더 셀 서식 테스트 없음 |
| G-8 | Minor | `test_plain_types_unchanged_from_table`은 자기 자신 비교(실효 보장은 T-4·T-7) |
| G-9 | Minor | 주석 형식 `# Design Ref:` 대신 짧은 형식, 설계 Status Draft |
| G-10 | 참고 | 미리보기 소비자는 E2E 스크립트 하나(쉼표 제거·오차 0.5)로 호환 — Plan RISK ② 해소 |

### 2.10 Act-1 (사용자 선택: G-1·2 + 테스트 보강 + 문서 정리)

| # | 조치 |
|---|------|
| G-1 | `_format_number`가 `decimal.InvalidOperation`을 잡아 None → 원값 직렬화. 정책·리더 테스트(1e30 + `#,##0.00`, 10**40 + `0.0%`) |
| G-2 | `parse_column_type` 자릿수는 `isascii() and isdecimal()`만 — `number:²`·`percent:٣` → None, 검증 오류 문구로 재시도 |
| G-3 | 정규식에는 맞고 길이만 넘는 서식(`"0." + "0"*70`) 테스트 |
| G-4 | 첫 구역 `[Red]#,##0` → None 테스트 |
| G-7 | 숫자 헤더 셀(`2026` + `#,##0`) → `2,026` 테스트 |
| G-5·G-6·G-9 | 설계 v0.2: 천 단위+% 허용, 서식 저장 dict, Status·체크리스트 |

이월: G-8(자기 비교 테스트 — 실효 보장은 T-4·T-7). 재계산: Functional 95 → 100 → **Overall 100%**.

## 3. 발견한 범위 밖 결함 (별도 사이클 후보)

같은 대화에서 후속 요청 시 supervisor가 "이전 턴에 위키 표가 있다"고 보고 바로 엑셀 생성 → 원천 표가 턴 간 전달되지 않아 "데이터 없음" 실패 → 위키 재열람 후 성공. 입력 토큰 85.3k(첫 턴 34.6k).

## Version History

| Version | Date | Changes |
|---------|------|---------|
| 0.1 | 2026-12-02 | 첫 분석 — 98.8%, Important 1·Minor 9 |
