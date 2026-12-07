# extractor-tokenize-style-skip Planning Document

> **Summary**: 문서추출기 양식 확정 토큰화가 `<style>`·`<script>` 안의 텍스트까지 예시값으로 매칭해 `{{key}}`를 CSS에 넣는 결함을 고친다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-06
> **Status**: Draft

---

## Executive Summary

| Perspective | Content |
|-------------|---------|
| **Problem** | 확정 토큰화가 body 안의 `<style>` 텍스트도 매칭한다. 로컬 저장 양식 3건 모두 `{{deliberation_date_month}}`가 `@page { size: 8.5in 11in }`의 `11` 자리에 들어가 있고, 본문 "11월"은 원문으로 남았다. 채움 시 본문 월은 바뀌지 않고 CSS에 값이나 `<mark>[미기재]</mark>`가 들어가 페이지 크기가 깨진다. |
| **Solution** | 프론트 공통 텍스트 인덱스에서 style·script·noscript·template 텍스트를 제외한다. 백엔드는 저장 시 이 요소 안의 토큰을 422로 거부하고, 채움 시에는 이 요소 안의 토큰을 예시값으로 되돌린다. 기존 저장 양식은 점검 스크립트로 목록만 뽑는다. |
| **Function/UX Effect** | 확정한 양식의 칸이 항상 본문 글자에 걸리고, 채운 문서의 페이지 크기·서식이 원본과 같게 유지된다. 미리보기 하이라이트도 본문에만 표시된다. |
| **Core Value** | 사용자가 확인한 위치와 실제로 채워지는 위치가 일치해야 양식 자동화를 믿고 쓸 수 있다. |

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 숨은 텍스트(CSS)에 칸이 걸려 본문 값이 채워지지 않고 문서 서식이 손상된다 |
| **WHO** | P2 에이전트 소유자(양식 등록·확정), 그 에이전트로 문서를 만드는 사용자 |
| **RISK** | 매칭 범위가 바뀌면 기존에 찾던 칸이 "못 찾음"으로 바뀔 수 있음 / 채움 방어가 정상 토큰을 건드림 |
| **SUCCESS** | body 안 style이 있어도 토큰은 본문에만 생김, 저장 검증 422, 채움 결과 CSS 무손상, 점검 스크립트가 로컬 3건을 잡아냄 |
| **SCOPE** | 프론트 documentTemplate.ts(인덱스·조각 style 보존) → 백엔드 TemplateTokenPolicy·composer → 점검 스크립트 |

---

## 1. Overview

### 1.1 Purpose

양식 확정(토큰화), 미리보기 하이라이트, 수동 칸 추가 검사가 화면에 보이는 본문 텍스트만 대상으로 하도록 고친다. 이미 잘못 저장된 양식이 채움 단계에서 문서를 망가뜨리지 않게 막는다.

### 1.2 Background

- extractor-template-preview 사이클(2026-11-09) 종료 시 후속 1순위로 남긴 기존 결함이다.
- 로컬 DB `document_template` 3건(여신심의서, docx, 2026-11-06 생성) 모두 `{{deliberation_date_month}}`가 `<style>`의 `@page` 규칙 안에 있다.
- 재현(2026-12-06, vitest):
  - body 안 `<style>` → `tokenizeHtml` 결과 `size: 8.5in {{m}}in`, 본문 `11월`은 그대로.
  - head 안 `<style>` → 정상(TreeWalker 루트가 `doc.body`).
  - `<html>` 없는 조각 입력 → 앞쪽 `<style>`이 파서에 의해 head로 옮겨지고 `body.innerHTML`만 직렬화돼 **스타일이 통째로 사라짐**(추가 결함).
- 저장본에서는 style이 head에 있어 3건이 어떤 경로로 만들어졌는지는 확정하지 못했다. 이번 수정은 재현된 경로(body 안 style·script)와 저장·채움 단계의 방어로 경로와 무관하게 막는다.
- 채움(`composer._replace_tokens`)은 `html.replace(anchor, ...)`로 모든 출현을 바꾼다. docx는 원본 직접 채움이 성공하면 영향이 없고, HTML 폴백 때 영향을 받는다.

### 1.3 Related Documents

- `docs/archive/2026-11/extractor-template-preview/`
- `idt/docs/archive/2026-11/docx-format-preserving-fill/` (SampleSpanPolicy가 프론트 토큰화와 같은 의미를 따름)

---

## 2. Scope

### 2.1 In Scope

- [ ] 프론트 `buildTextIndex`: style·script·noscript·template 하위 텍스트 노드 제외 (`tokenizeHtml`·`buildPreviewHtml`·`htmlContainsText` 공통)
- [ ] 프론트 조각 입력 직렬화: head로 옮겨진 `<style>`(및 link 등 head 요소)을 결과에 보존
- [ ] 백엔드 `TemplateTokenPolicy.validate`: style·script·noscript·template 안의 `{{key}}`가 있으면 `TemplateTokenMismatchError`(422)
- [ ] 백엔드 채움 `_replace_tokens`: 위 요소 안의 토큰은 값 대신 해당 슬롯 sample_value로 되돌리고, 본문 토큰만 값으로 채움. 되돌림 발생 시 warning 로그
- [ ] 점검 스크립트: 저장 양식 중 위 요소 안에 토큰이 있는 양식 id·이름·슬롯 key 목록 출력 (읽기 전용, DB 수정 없음)
- [ ] 위저드 경로(`wizardTemplate.ts`)는 `tokenizeHtml` 재사용이므로 회귀 테스트만 추가

### 2.2 Out of Scope

- 기존 저장 양식 DB 자동 보정 (사용자가 다시 확정)
- 반복 예시값 원문 잔존(첫 출현만 토큰화) — 별도 후보
- docx 원본 직접 채움 경로(`SampleSpanPolicy`·`DocxFiller`) — document.xml 본문만 다루므로 해당 없음
- 저장 양식 재확정 안내 UI

---

## 3. Requirements

### 3.1 Functional Requirements

| ID | Requirement | Priority | Status |
|----|-------------|----------|--------|
| FR-01 | 텍스트 인덱스가 style·script·noscript·template 하위 텍스트를 건너뛴다 | High | Pending |
| FR-02 | body 안에 style이 있어도 `tokenizeHtml`이 본문 첫 출현을 토큰화하고 style 텍스트는 바이트 그대로 둔다 | High | Pending |
| FR-03 | 예시값이 style에만 있고 본문에 없으면 missingSlots로 분류한다(수동 칸 추가도 거부) | High | Pending |
| FR-04 | `buildPreviewHtml`이 style 안에 mark를 만들지 않는다 | Medium | Pending |
| FR-05 | 조각 입력에서 head로 옮겨진 style이 토큰화 결과에 남는다 | Medium | Pending |
| FR-06 | 저장 시 style·script·noscript·template 안에 토큰이 있으면 422와 원인 메시지 | High | Pending |
| FR-07 | 채움 시 위 요소 안 토큰은 sample_value로 복원, 본문 토큰만 값·공란 표시로 치환 | High | Pending |
| FR-08 | 점검 스크립트가 영향 양식 목록을 출력하고 DB를 바꾸지 않는다 | Medium | Pending |

### 3.2 Non-Functional Requirements

| Category | Criteria | Measurement Method |
|----------|----------|-------------------|
| 호환성 | 정상 양식(토큰이 본문에만 있음)의 채움 결과 바이트 동일 | 기존 composer 테스트 + 신규 동일성 테스트 |
| 성능 | 슬롯 30개·9KB 양식 토큰화 시간 변화 무시 가능 | 기존 테스트 실행 시간 비교 |
| 일관성 | 프론트·백엔드가 같은 제외 요소 목록 사용 | 양쪽 상수 대조 테스트(문서화) |

---

## 4. Success Criteria

### 4.1 Definition of Done

- [ ] SC-1: body 안 `<style>@page{size:8.5in 11in}</style>` + 본문 `11월` 입력에서 토큰이 본문에만 생기고 style 텍스트가 원문과 같다 (vitest)
- [ ] SC-2: 조각 입력의 `<style>`이 토큰화 결과에 남는다 (vitest)
- [ ] SC-3: style 안에 토큰이 있는 skeleton 저장 요청이 422 (pytest, API)
- [ ] SC-4: 로컬 저장 양식 3건을 채움 경로에 넣으면 `@page` 규칙이 `8.5in 11in`으로 유지되고 `<mark>`가 CSS에 들어가지 않는다 (pytest, 실데이터 사본)
- [ ] SC-5: 점검 스크립트가 로컬 3건을 정확히 보고하고 DB 변경 0
- [ ] SC-6: 정상 양식 채움 결과가 수정 전과 동일 (회귀)
- [ ] SC-7: 프론트·백엔드 추출기 관련 회귀 신규 실패 0 (master 상시 실패 제외)

### 4.2 Quality Criteria

- [ ] TDD(Red → Green) 순서
- [ ] 프론트 lint·tsc 통과(변경 파일), prettier 일괄 적용 금지
- [ ] 백엔드 `uv run python -m pytest` 추출기 묶음 통과

---

## 5. Risks and Mitigation

| Risk | Impact | Likelihood | Mitigation |
|------|--------|------------|------------|
| 기존에 style 안에서만 찾던 칸이 "못 찾음"으로 바뀜 | Medium | Low | 원래 잘못된 매칭이므로 의도된 변화. missingSlots 안내가 이미 있음 |
| 채움 복원이 정상 본문 토큰을 건드림 | High | Low | 요소 구간을 정규식으로 잘라 그 구간 안 토큰만 처리, 정상 양식 바이트 동일 테스트 |
| 저장 422가 기존 양식 수정(재저장)을 막음 | Medium | Medium | 메시지에 "양식을 다시 확정하세요" 안내. 점검 스크립트로 대상 미리 파악 |
| 정규식 기반 요소 탐지가 주석·속성 안 `<style` 문자열에 오탐 | Low | Low | 대소문자·속성 허용 패턴, 닫는 태그까지 비탐욕 매칭, 테스트로 고정 |
| 운영 DB에도 같은 양식 존재 | Medium | Medium | 배포 후 점검 스크립트 실행, 목록을 소유자에게 전달 |

---

## 6. Impact Analysis

### 6.1 Changed Resources

| Resource | Type | Change Description |
|----------|------|--------------------|
| `idt_front/src/utils/documentTemplate.ts` | Util | buildTextIndex 제외 요소, 조각 직렬화 style 보존 |
| `idt/src/domain/document_extractor/policies.py` | Domain Policy | TemplateTokenPolicy 숨은 요소 토큰 거부 |
| `idt/src/infrastructure/document_extractor/composer.py` | Infra | `_replace_tokens` 숨은 요소 토큰 복원 |
| 점검 스크립트(위치는 Design에서 결정) | Script | 신규, 읽기 전용 |

### 6.2 Current Consumers

| Resource | Operation | Code Path | Impact |
|----------|-----------|-----------|--------|
| tokenizeHtml | 확정 | `DocumentExtractorConfigPanel.tsx:245` | 의도된 변화 |
| tokenizeHtml | 위저드 변환 | `utils/wizardTemplate.ts:55` | 회귀 확인 |
| htmlContainsText | 수동 칸 추가 | `DocumentExtractorConfigPanel.tsx:210` 부근 | 의도된 변화 |
| buildPreviewHtml | 미리보기·저장 양식 보기 | ConfigPanel·저장 양식 모달 | 하이라이트 위치만 변화 |
| TemplateTokenPolicy.validate | 저장 | 문서 템플릿 생성·수정 use case, 위저드 템플릿 요청 | 숨은 요소 토큰 시 422 |
| composer._replace_tokens | 채움 | 추출기 워커 compose(HTML 경로·docx 폴백) | 정상 양식 무변화 |
| SampleSpanPolicy | docx 채움 | `DocxFiller` | 변경 없음 |

### 6.3 Verification

- [ ] 위 소비자 경로 테스트 통과
- [ ] 권한 변경 없음
- [ ] 스키마·마이그레이션 변경 없음(API 계약 동일, 422 사유만 추가)

---

## 7. Architecture Considerations

### 7.1 Project Level

Enterprise(기존 구조 유지): 백엔드 domain/infrastructure 분리, 프론트 utils 순수 함수.

### 7.2 Key Architectural Decisions

| Decision | Options | Selected | Rationale |
|----------|---------|----------|-----------|
| 프론트 제외 지점 | 각 함수별 / 공통 인덱스 | 공통 `buildTextIndex` | 세 함수가 같은 매칭 경로를 써야 "추가 통과 = 확정 가능"이 유지됨 |
| 백엔드 요소 탐지 | HTML 파서 / 정규식 | Design에서 결정(정규식 후보) | 새 의존성 0, 기존 HtmlSanitizePolicy도 정규식 |
| 기존 데이터 | 자동 보정 / 점검만 | 점검 + 채움 방어 | 자동 보정은 위치 오판 시 양식을 더 망가뜨림 |
| 제외 요소 목록 | style·script / +noscript·template | style·script·noscript·template | 본문으로 보이지 않는 텍스트 전부 |

---

## 8. Convention Prerequisites

- `idt/CLAUDE.md`, `idt_front/CLAUDE.md` 규칙 준수, TDD 필수
- 프론트 컴포넌트 파일 런타임 상수 export 금지 → 제외 요소 상수는 utils 내부 또는 `src/types/`
- 작업은 worktree(`wt/extractor-tokenize-style-skip`)에서, 프론트 node_modules는 junction
- 환경 변수 추가 없음, 마이그레이션 없음

---

## 9. Next Steps

1. [ ] `/pdca design extractor-tokenize-style-skip`
2. [ ] Do (프론트 → 백엔드 → 점검 스크립트)
3. [ ] Check, 로컬 3건 실측

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-06 | 초안: 재현 결과·사용자 결정(제외 4요소, 점검+채움 방어, 저장 422, 조각 style 보존 포함) | 배상규 |
