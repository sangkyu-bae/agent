# extractor-tokenize-style-skip Gap Analysis

> **Date**: 2026-12-06 · **Phase**: Check · **Design**: [design](../02-design/features/extractor-tokenize-style-skip.design.md)
> **Match Rate**: 93.5% → Act-1 후 97.0% (정적 공식 — 서버 L1~L3 미실행, 단위·통합 테스트와 로컬 DB 실측으로 대체)

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 숨은 텍스트(CSS)에 칸이 걸려 본문 값이 채워지지 않고 문서 서식이 손상된다 |
| **WHO** | P2 에이전트 소유자(양식 등록·확정), 그 에이전트로 문서를 만드는 사용자 |
| **RISK** | 매칭 범위가 바뀌면 기존에 찾던 칸이 "못 찾음"으로 바뀔 수 있음 / 채움 방어가 정상 토큰을 건드림 |
| **SUCCESS** | body 안 style이 있어도 토큰은 본문에만 생김, 저장 검증 422, 채움 결과 CSS 무손상, 점검 스크립트가 로컬 3건을 잡아냄 |
| **SCOPE** | 프론트 documentTemplate.ts(인덱스·조각 style 보존) → 백엔드 TemplateTokenPolicy·composer → 점검 스크립트 |

## 1. 점수

| 축 | 점수 | 메모 |
|---|:-:|---|
| Structural | 95 | 설계 §11.1 파일·테스트 F-1~8·B-1~10 모두 존재. 복원 위치만 설계와 다름(G-4) |
| Functional | 92 | FR-01~08 구현. 정규식 주석·속성 오탐 미처리(G-1) |
| Contract | 98 | API 무변경, 생성·수정 경로 모두 기존 422 매핑 |
| Intent | 95 | SC 7/7 |
| Behavioral | 88 | Plan §5 Risk 가 약속한 오탐 테스트 부재 |
| UX | 90 | 422 화면 표시는 미확인 |
| **종합** | **93.5%** | |

## 2. Success Criteria

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 body 안 style 이 있어도 토큰은 본문에만 | ✅ | `documentTemplate.ts` SKIP_TEXT_PARENTS·isHiddenText, F-1 |
| SC-2 조각 style 보존 | ✅ | `serializeDoc`, F-4 |
| SC-3 숨은 토큰 저장 422 | ✅ | `policies.py` TemplateTokenPolicy(누락 검사보다 먼저), B-5·6·10, 기존 라우터 422 테스트 |
| SC-4 채움 결과 CSS 무손상 | ✅ | composer 복원, B-7·9, 로컬 3건 재현 `8.5in 99in`/`<mark` → `8.5in 11in` |
| SC-5 점검 스크립트 3건 검출, DB 변경 0 | ✅ | `scripts/scan_hidden_template_tokens.py`(SELECT 만), 실측 3건(active 1·deleted 2) |
| SC-6 정상 양식 결과 동일 | ✅ | B-8 |
| SC-7 신규 회귀 0 | ✅ | 프론트 762 passed·eslint·tsc 변경 파일 오류 0, 백엔드 2964 passed·9 failed(master 상시 stream) |

## 3. Gap 목록

| ID | 심각도 | 내용 | 조치 |
|---|---|---|---|
| G-1 | Important | `HiddenBlockPolicy._BLOCK_RE` 가 주석(`<!-- <style> -->`)·속성값(`title="<style>"`) 안 `<style` 을 여는 태그로 오인 → 가짜 태그~진짜 `</style>` 사이 본문 토큰을 숨은 토큰으로 판정. 정상 양식 저장 422, 저장본은 본문 칸에 예시값. 프론트(DOM)와 판정이 어긋남. **재현 확인됨**(2026-12-06) | ✅ Act-1 해결 |
| G-2 | Minor | 이미 잘못 저장된 양식을 미리보기로 열면 본문 예시값을 칸으로 칠해 정상처럼 보임 | 이월(점검 스크립트로 갈음) |
| G-3 | Minor | 숨은 구간에만 토큰이 있던 칸이 `filled_slots` 에 채워진 것으로 집계 | 이월 |
| G-4 | Minor | 복원 위치: 설계는 `_replace_tokens` 앞단, 구현은 `compose()` 에서 복원 후 skeleton 인자 전달 (동작 동일) | ✅ 설계 v0.2 반영 |
| G-5 | Minor | docx 직접 채움 성공 시에도 복원 경고가 남음 | 이월 |
| G-6 | Minor | 스크립트 DB 실패 처리 암묵적, 설계 §8.5 실행 명령 표기 차이(`python -m scripts.…`) | ✅ 설계 v0.2 반영(실행 명령), 예외 처리는 이월 |
| G-7 | Minor | 조각 직렬화 `link[rel="stylesheet"]` 완전일치 → `rel~=` 가 더 정확 | 이월 |
| G-8 | Minor | 프론트·백 제외 4종 일치가 주석으로만 보장 | 이월 |

조건부 주석(`<!--[if mso]><style>…</style><![endif]-->`)은 백엔드가 숨은 구간으로 본다. 프론트는 주석으로 보아 그 안을 토큰화하지 않으므로 실제 충돌은 없다.

## 3.1 Act-1 (2026-12-06)

- `HiddenBlockPolicy._mask`: 주석과 태그 안 따옴표 속성값을 같은 길이 공백으로 가린 사본에서 구간을 찾는다(오프셋 유지). 한 번 훑는 스캐너.
- 여는 태그 `<(tag)[^<>]*(?<!/)>` — 자기닫힘 제외, 다음 `<` 에서 멈춤.
- 닫는 태그 검색은 태그별 정규식, 닫는 태그가 없는 이름은 이후 건너뜀.
- **추가 발견**: module-2 정규식(`<(style…)[^>]*>(.*?)</>`)은 닫는 태그 없는 `<style>` 반복 140KB 에 79초, `>` 없는 `<style a` 반복 160KB 에 31초(이중 시간). 저장 검증·채움 경로가 멈출 수 있었다. Act-1 구현은 5MB 최대 skeleton 0.65초, 병적 입력 10종 모두 0.25초 이하.
- 테스트: G-1 재현 3종, 주석 뒤 진짜 블록, 주석 가림 후 오프셋, 병적 입력 3종(< 2초). 도메인 61 passed, 묶음 2972 passed·9 failed(stream 상시). 로컬 3건 점검·채움 재현 결과 동일.
- 점수: Functional 92→98, Behavioral 88→95 → 종합 97.0%.

## 4. 결정 이력 검증

| 결정 | 준수 |
|---|---|
| [Plan] 제외 4요소 | ✅ |
| [Plan] DB 자동 보정 안 함, 점검+채움 방어 | ✅ |
| [Plan] 저장 422 | ✅ |
| [Design] C안 HiddenBlockPolicy 공유 | ✅ (검증·채움·스크립트 3곳) |
| [Design] 숨은 토큰 검사를 누락 검사보다 먼저 | ✅ |

## Version History

| Version | Date | Changes |
|---|---|---|
| 0.1 | 2026-12-06 | 최초 분석 93.5% |
| 0.2 | 2026-12-06 | Act-1: G-1 해결 + 이중 시간 정규식 교체, 97.0% |
