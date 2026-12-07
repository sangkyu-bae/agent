# extractor-tokenize-style-skip Completion Report

> **Feature**: 문서추출기 양식 토큰화에서 서식 영역(style·script·noscript·template) 제외
> **Date**: 2026-12-06 · **Author**: 배상규 · **Status**: Completed (Match Rate 97.0%)

---

## Executive Summary

### 1.1 Project Overview

| 항목 | 내용 |
|---|---|
| 기간 | 2026-12-06 (하루, Plan → Design → Do 2회 → Check → Act-1) |
| 범위 | 프론트 `documentTemplate.ts` / 백엔드 도메인 정책·채움·점검 스크립트 |
| 설계안 | Option C — 도메인 `HiddenBlockPolicy` 하나를 저장 검증·채움·점검이 공유 |

### 1.2 Results Summary

| 지표 | 값 |
|---|---|
| Match Rate | 93.5% → 97.0% (Act-1) |
| Success Criteria | 7 / 7 |
| 변경 | 수정 8파일 · 신규 3파일(스크립트·테스트) · 마이그레이션 0 · API 변경 0 |
| 회귀 | 프론트 762 passed / 백엔드 2972 passed · 9 failed(master 상시 stream 실패) |

### 1.3 Value Delivered

| 관점 | 결과 |
|---|---|
| **Problem** | 확정 토큰화가 body 안 `<style>` 텍스트를 예시값으로 매칭했다. 로컬 저장 양식 3건 모두 `{{deliberation_date_month}}`가 `@page { size: 8.5in 11in }` 안에 들어가, 채우면 `8.5in 99in` 또는 CSS 안 `<mark>[미기재]`가 되어 페이지 크기가 깨지고 본문 월은 채워지지 않았다. |
| **Solution** | 프론트 텍스트 인덱스에서 4종 요소를 제외하고, 조각 HTML 의 style 소실을 고쳤다. 백엔드는 저장 시 서식 영역 토큰을 422로 거부하고, 채움 시 예시값으로 되돌린다. 영향 양식은 읽기 전용 스크립트로 찾는다. |
| **Function/UX Effect** | 로컬 3건 채움 재현에서 `@page` 가 `8.5in 11in` 으로 유지되고 CSS 안 `<mark>` 가 0건이 됐다. 미리보기 하이라이트와 수동 칸 추가도 본문 글자에만 반응한다. |
| **Core Value** | 사용자가 확정한 위치와 실제로 채워지는 위치가 같아졌다. 추가로 발견한 정규식 이중 시간 결함(140KB 입력 79초)을 없애 저장·채움 경로가 입력 크기에 선형으로 끝난다(5MB 0.65초). |

## 1.4 Success Criteria Final Status

| SC | 상태 | 근거 |
|---|:-:|---|
| SC-1 body 안 style 이 있어도 토큰은 본문에만 | ✅ | `documentTemplate.ts` SKIP_TEXT_PARENTS, F-1 |
| SC-2 조각 입력 style 보존 | ✅ | `serializeDoc`, F-4 |
| SC-3 서식 영역 토큰 저장 422 | ✅ | TemplateTokenPolicy(누락 검사보다 먼저), B-5·6·10, 기존 라우터 422 매핑 테스트 |
| SC-4 로컬 3건 채움 CSS 무손상 | ✅ | 재현: 수정 전 `8.5in 99in`/`<mark` → 수정 후 `8.5in 11in` |
| SC-5 점검 스크립트 3건 검출, DB 변경 0 | ✅ | `python -m scripts.scan_hidden_template_tokens` → 3건(active 1·deleted 2) |
| SC-6 정상 양식 결과 동일 | ✅ | B-8 |
| SC-7 신규 회귀 0 | ✅ | 위 1.2 |

**Success Rate: 7/7**

## 1.5 Decision Record Summary

| 단계 | 결정 | 준수 | 결과 |
|---|---|:-:|---|
| Plan | 제외 요소 style·script·noscript·template | ✅ | template 은 DOM 상 원래 제외였지만 명시해 양쪽 규칙을 맞춤 |
| Plan | DB 자동 보정 대신 점검 스크립트 + 채움 방어 | ✅ | 서식 손상은 막았으나 영향 양식의 본문 칸은 재확정 전까지 비어 있음(4.1) |
| Plan | 저장 422 | ✅ | 원인 메시지 "서식(style/script) 영역에 슬롯 토큰…" |
| Plan | 조각 style 보존 포함 | ✅ | head 로 옮겨진 style·link 를 앞에 붙임 |
| Design | Option C 정책 공유 | ✅ | 검증·채움·스크립트 3곳이 같은 규칙 |
| Design | 숨은 토큰 검사를 누락 검사보다 먼저 | ✅ | 로컬 3건이 "누락"이 아닌 원인 메시지를 받음 |
| Check | G-1 만 수정 | ✅ | 수정 중 이중 시간 결함 추가 발견·해결 |

## 2. Related Documents

- Plan: `docs/01-plan/features/extractor-tokenize-style-skip.plan.md`
- Design (v0.2): `docs/02-design/features/extractor-tokenize-style-skip.design.md`
- Analysis (v0.2): `docs/03-analysis/extractor-tokenize-style-skip.analysis.md`
- 선행: `docs/archive/2026-11/extractor-template-preview/` (후속 1순위로 남긴 결함)

## 3. Completed Items

### 3.1 Functional Requirements

| ID | 내용 | 상태 |
|---|---|:-:|
| FR-01 | 텍스트 인덱스가 4종 요소 하위 텍스트 제외 | ✅ |
| FR-02 | body 안 style 이 있어도 본문 첫 출현 토큰화 | ✅ |
| FR-03 | style 에만 있는 예시값은 missingSlots·수동 추가 거부 | ✅ |
| FR-04 | 미리보기 mark 를 style 안에 만들지 않음 | ✅ |
| FR-05 | 조각 입력 style 보존 | ✅ |
| FR-06 | 저장 시 서식 영역 토큰 422 | ✅ |
| FR-07 | 채움 시 서식 영역 토큰을 예시값으로 복원 | ✅ |
| FR-08 | 점검 스크립트, DB 변경 없음 | ✅ |

### 3.2 Non-Functional Requirements

| 항목 | 결과 |
|---|---|
| 호환성 | 정상 양식 채움 결과 문자열 동일(B-8) |
| 성능 | 최대 skeleton 5MB 0.65초, 병적 입력 10종 ≤ 0.25초 (수정 전 31초·79초+) |
| 일관성 | 프론트 DOM 판정과 백엔드 판정을 주석·속성값까지 맞춤(G-1) |

### 3.3 Deliverables

| 구분 | 파일 |
|---|---|
| 프론트 | `idt_front/src/utils/documentTemplate.ts` (+ `.test.ts`, `wizardTemplate.test.ts`) |
| 도메인 | `idt/src/domain/document_extractor/policies.py` — `HIDDEN_TEXT_TAGS`, `HiddenBlockPolicy`, `TemplateTokenPolicy` 검사 추가 |
| 인프라 | `idt/src/infrastructure/document_extractor/composer.py` — 복원 + `document_template.hidden_token_restored` 경고 |
| 스크립트 | `idt/scripts/scan_hidden_template_tokens.py` (+ `tests/scripts/`) |
| 테스트 | F-1~F-8, B-1~B-10, G-1 재현·오프셋·병적 입력 |

## 4. Incomplete Items

### 4.1 Carried Over to Next Cycle

| ID | 내용 | 우선순위 |
|---|---|---|
| 운영 | 배포 후 운영 DB 에서 점검 스크립트 실행 → 영향 양식 소유자에게 재확정 안내 (로컬은 `4663aeda` active 1건) | High |
| G-2 | 이미 잘못 저장된 양식을 미리보기로 열면 본문 예시값을 칸으로 칠해 정상처럼 보임 | Medium |
| G-3 | 서식 영역에만 토큰이 있던 칸이 `filled_slots` 에 채워진 것으로 집계 | Low |
| G-5 | docx 직접 채움 성공 시에도 복원 경고 로그가 남음 | Low |
| G-6 | 점검 스크립트 DB 실패 시 한 줄 메시지 처리 | Low |
| G-7 | 조각 직렬화 `link[rel~="stylesheet"]` | Low |
| G-8 | 프론트·백 제외 4종 일치를 테스트로 고정 | Low |
| 화면 | 빌더에서 422 메시지 표시·저장 양식 보기 화면 확인 | Low |

### 4.2 Cancelled/On Hold Items

- 기존 저장 양식 DB 자동 보정 — 위치 오판 시 양식을 더 망가뜨릴 수 있어 하지 않기로 결정(Plan).

## 5. Quality Metrics

### 5.1 Final Analysis Results

| 축 | Check | Act-1 |
|---|:-:|:-:|
| Structural | 95 | 95 |
| Functional | 92 | 98 |
| Contract | 98 | 98 |
| Intent | 95 | 95 |
| Behavioral | 88 | 95 |
| UX | 90 | 90 |
| **종합** | **93.5** | **97.0** |

### 5.2 Resolved Issues

| 이슈 | 해결 |
|---|---|
| 토큰이 body 안 style 텍스트에 걸림 | 텍스트 인덱스 부모 상향 검사 |
| 조각 입력 style 통째 소실 | head 의 style·link 를 결과 앞에 보존 |
| 채움 시 CSS 에 값·공란 표시 주입 | 서식 영역 토큰을 예시값으로 복원 |
| G-1 주석·속성값 안 `<style` 오탐 | 주석·따옴표 속성값 가림 사본, 자기닫힘 제외 |
| 정규식 이중 시간(140KB 79초, 160KB 31초) | 선형 스캐너 + `[^<>]` 여는 태그 + 태그별 닫는 태그 검색 |

## 6. Lessons Learned & Retrospective

### 6.1 What Went Well (Keep)

- Plan 전에 로컬 DB 를 읽어 실제 오염 3건과 재현 조건(head 는 안전, body 는 결함)을 먼저 확정했다. 조각 style 소실이라는 두 번째 결함도 이 단계에서 나왔다.
- 실측 스크립트로 수정 전·후 값을 나란히 찍어 SC-4 를 숫자로 확인했다.

### 6.2 What Needs Improvement (Problem)

- module-2 정규식을 만들 때 성능 경계를 시험하지 않았다. 리뷰 지적(G-1)을 고치다 우연히 이중 시간을 발견했다.
- 저장본 3건이 어떤 경로로 만들어졌는지는 끝내 확정하지 못했다(저장본은 style 이 head).

### 6.3 What to Try Next (Try)

- 사용자 입력 HTML 에 정규식을 쓰는 정책은 병적 입력(닫는 태그 없음, `>` 없음, 닫히지 않은 따옴표) 시간 테스트를 기본으로 넣는다.
- Windows 에서 긴 parametrize 값은 `PYTEST_CURRENT_TEST` 32767자 제한에 걸리므로 `ids=` 를 준다.

## 7. Process Improvement Suggestions

### 7.1 PDCA Process

- gap-detector 는 Write 권한이 없어 결과 파일을 만들지 못한다. 결과는 최종 메시지 본문으로 받도록 처음부터 지시한다.

### 7.2 Tools/Environment

- worktree 에서 `uv run` 은 새 `.venv` 를 만들고 pytest 가 없다. 메인 `.venv` python + `PYTHONPATH=.` 로 실행한다.

## 8. Next Steps

### 8.1 Immediate

- [ ] 커밋·PR (worktree `wt/extractor-tokenize-style-skip`, 브랜치 `fix/extractor-tokenize-style-skip`)
- [ ] 머지 후 `/pdca archive`
- [ ] 배포 후 운영 점검 스크립트 실행·소유자 안내

### 8.2 Next PDCA Cycle

- G-2(잘못 저장된 양식 미리보기 신호) + 반복 예시값 원문 잔존(첫 출현만 토큰화, extractor-template-preview 이월)

## 9. Changelog

### v1.0.0 (2026-12-06)

- fix(front): 양식 토큰화·미리보기·수동 칸 검사가 style·script·noscript·template 텍스트를 건너뜀
- fix(front): `<html>` 없는 조각 HTML 토큰화 시 style 보존
- fix(back): 서식 영역 슬롯 토큰 저장 거부(422), 채움 시 예시값 복원
- perf(back): 서식 영역 탐지를 입력 길이에 선형으로
- chore(back): 영향 양식 점검 스크립트 `scripts/scan_hidden_template_tokens.py`

## Version History

| Version | Date | Changes |
|---|---|---|
| 1.0 | 2026-12-06 | 완료 보고 |
