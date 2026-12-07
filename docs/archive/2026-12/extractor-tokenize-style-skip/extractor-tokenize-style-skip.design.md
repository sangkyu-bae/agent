# extractor-tokenize-style-skip Design Document

> **Summary**: 숨은 텍스트 요소(style·script·noscript·template)를 토큰화·미리보기에서 빼고, 저장 검증·채움·점검이 같은 도메인 정책을 쓰게 한다.
>
> **Project**: sangplusbot (Agent Builder)
> **Author**: 배상규
> **Date**: 2026-12-06
> **Status**: Draft
> **Planning Doc**: [extractor-tokenize-style-skip.plan.md](../../01-plan/features/extractor-tokenize-style-skip.plan.md)
> **Architecture**: Option C (도메인 정책 1개 공유) — 사용자 선택 2026-12-06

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

### 1.1 Design Goals

- 프론트 세 함수(`tokenizeHtml`·`buildPreviewHtml`·`htmlContainsText`)가 같은 규칙으로 숨은 요소를 건너뛴다.
- 백엔드에서 "숨은 요소 구간" 규칙은 한 곳(`HiddenBlockPolicy`)에만 둔다. 저장 검증·채움·점검 스크립트가 모두 이 정책을 호출한다.
- 정상 양식(토큰이 본문에만 있음)의 채움 결과는 바이트 단위로 변하지 않는다.

### 1.2 Design Principles

- 도메인 정책은 정규식·문자열만 쓴다(기존 `policies.py` 규칙, 새 의존성 0).
- 기존 데이터는 자동으로 고치지 않는다. 채움 시점에만 안전하게 되돌리고, 목록은 사람이 본다.
- 프론트 제외 요소와 백엔드 제외 요소는 같은 4종이다. 양쪽 주석에 서로를 가리키는 참조를 둔다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| Criteria | Option A: 지점별 인라인 | Option B: 정책 + 점검 use case | Option C: 도메인 정책 공유 |
|----------|:-:|:-:|:-:|
| **Approach** | 검증·채움·스크립트에 정규식 각각 | C + application use case·repository 조회·관리자 API | domain `HiddenBlockPolicy` 하나를 세 곳이 호출 |
| **New Files** | 1 | 4+ | 1 (스크립트) |
| **Modified Files** | 4 | 6+ | 4 |
| **Complexity** | Low | High | Medium |
| **Maintainability** | Low (규칙 3벌) | High | High |
| **Effort** | Low | High | Medium |
| **Risk** | 규칙 어긋남 | 범위 초과 | Low |

**Selected**: Option C — 규칙을 한 곳에 두면서, 이번 요구(읽기 전용 점검)를 넘는 API는 만들지 않는다.

### 2.1 Component Diagram

```
[프론트] utils/documentTemplate.ts
   buildTextIndex ── SKIP_TEXT_PARENTS(style,script,noscript,template) 건너뜀
   ├─ tokenizeHtml ── serializeDoc(조각이면 head 의 style·link 를 앞에 보존)
   ├─ buildPreviewHtml
   └─ htmlContainsText
           │ POST/PUT (html_skeleton, slots)
           ▼
[백엔드] application/agent_builder/document_template_binding.py
   TemplateTokenPolicy.validate ──► HiddenBlockPolicy.hidden_tokens → 있으면 TemplateTokenMismatchError(422)
[백엔드] infrastructure/document_extractor/composer._replace_tokens
   HiddenBlockPolicy.restore_samples(html, slots) → 이후 기존 치환
[스크립트] idt/scripts/scan_hidden_template_tokens.py
   document_template 전체 SELECT → HiddenBlockPolicy.hidden_tokens → 목록 출력 (쓰기 없음)
```

### 2.2 Data Flow

```
확정: 원본 HTML → DOMParser → 본문 텍스트 인덱스(숨은 요소 제외) → 첫 출현 {{key}} → skeleton
저장: skeleton → TemplateTokenPolicy(기존 정합 + 숨은 요소 토큰 없음) → DB
채움: skeleton → restore_samples(숨은 요소 안 {{key}} → sample_value) → 본문 {{key}} 치환 → HTML
```

### 2.3 Dependencies

| Component | Depends On | Purpose |
|-----------|-----------|---------|
| TemplateTokenPolicy | HiddenBlockPolicy | 저장 거부 |
| DocumentComposer | HiddenBlockPolicy | 채움 방어 |
| scan 스크립트 | HiddenBlockPolicy, SQLAlchemy async(기존) | 점검 |

---

## 3. Data Model

변경 없음. `document_template.html_skeleton`·`slots` 그대로. 마이그레이션 없음.

### 3.1 도메인 정책 정의

```python
# idt/src/domain/document_extractor/policies.py
HIDDEN_TEXT_TAGS = ("style", "script", "noscript", "template")

class HiddenBlockPolicy:
    """본문으로 보이지 않는 요소의 내용 구간 (프론트 SKIP_TEXT_PARENTS 와 같은 4종).

    Design Ref: extractor-tokenize-style-skip §3.1
    """
    _BLOCK_RE = re.compile(
        r"<(style|script|noscript|template)\b[^>]*>(.*?)</\1\s*>",
        re.IGNORECASE | re.DOTALL,
    )

    @classmethod
    def spans(cls, html: str) -> list[tuple[int, int]]:
        """내용 구간(여는 태그 뒤 ~ 닫는 태그 앞) 목록. 겹치지 않음."""

    @classmethod
    def hidden_tokens(cls, html: str) -> list[str]:
        """숨은 구간 안의 {{key}} key 목록(출현 순, 중복 제거)."""

    @classmethod
    def restore_samples(cls, html: str, slots: list[TemplateSlot]) -> tuple[str, list[str]]:
        """숨은 구간 안의 {{key}} 를 슬롯 sample_value 로 되돌린 html 과 되돌린 key 목록.

        슬롯에 없는 key 는 그대로 둔다. 구간 밖은 바이트 그대로.
        """
```

- (v0.2) 구간은 주석·따옴표 속성값을 같은 길이 공백으로 가린 사본에서 찾는다. 여는 태그는 `<(tag)\b[^<>]*(?<!/)>`(자기닫힘 제외), 닫는 태그는 태그별로 검색하고, 닫는 태그가 없는 이름은 이후 건너뛴다. 입력 길이에 선형이다(v0.1 정규식은 병적 입력에서 이중 시간).
- 같은 이름 닫는 태그만 맞춘다. `template` 안에 `style`이 중첩돼도 바깥 `template`이 먼저 매칭되어 내부 전체가 숨은 구간이다.
- 닫는 태그가 없는 경우는 매칭하지 않는다(보수적: 숨은 구간 아님 → 기존 동작 유지).
- 복원 값은 `sample_value`를 그대로 넣는다(CSS 원문 `11`이 예시값이므로 원본 복원과 같다). escape 하지 않는다 — 원래 그 자리에 있던 원문이기 때문이다.

---

## 4. API Specification

엔드포인트·요청·응답 스키마 변경 없음. 기존 422 매핑(`agent_builder_router.py:206` `DocumentExtractorError` → 422)을 그대로 탄다.

| 상황 | Status | detail |
|------|--------|--------|
| 숨은 요소 안에 토큰 | 422 | `서식(style/script) 영역에 슬롯 토큰이 있습니다: ['deliberation_date_month'] — 양식을 다시 확정하세요.` |

검사 순서: 비었음 → 크기 → **숨은 요소 토큰** → 누락 → 미정의. 숨은 요소 검사를 누락 검사보다 앞에 둔다. 로컬 3건처럼 토큰이 숨은 구간에만 있으면 "누락"이 아닌 원인 메시지가 나와야 하기 때문이다.

---

## 5. UI/UX Design

화면 구성 변경 없음. 동작 변화:

- 예시값이 숨은 요소에만 있으면 확정 시 기존 "못 찾은 칸" 안내(missingSlots)에 나온다.
- 수동 칸 추가에서 숨은 요소에만 있는 텍스트는 기존 "본문에 없음" 거부를 받는다.
- 미리보기 하이라이트가 style 안에 생기지 않는다.

### 5.4 Page UI Checklist

#### 문서추출기 설정 패널 (빌더)
- [ ] 확정 후 저장 양식 보기에서 칸이 본문 글자에만 표시됨
- [ ] 저장 422 시 기존 에러 표시 경로로 메시지 노출

---

## 6. Error Handling

| 상황 | 처리 |
|------|------|
| 저장 시 숨은 토큰 | `TemplateTokenMismatchError` → 422 |
| 채움 시 숨은 토큰(기존 저장 양식) | (v0.2) `compose()` 에서 복원 후 `_replace_tokens(template, values, skeleton)` 로 전달. 예시값 복원 후 계속, `logger.warning("document_template.hidden_token_restored", template_id, keys)` |
| 복원 후 본문에 그 key 토큰이 없음 | 기존 동작과 같음(그 칸은 문서에 반영 안 됨). filled/unfilled 집계는 기존 로직 유지 |
| 스크립트 DB 접속 실패 | 예외 출력 후 종료 코드 1 |

---

## 7. Security Considerations

- [ ] 복원 값(sample_value)은 소유자가 저장한 원문이며 숨은 구간 안에만 들어간다. 값(LLM 생성)이 CSS·스크립트에 들어가는 경로가 사라져 주입 면이 줄어든다.
- [ ] 스크립트는 SELECT만 수행. 출력에 sample_value 원문은 넣지 않고 key·양식 id·이름만 출력.

---

## 8. Test Plan

### 8.1 Test Scope

| Type | Target | Tool |
|------|--------|------|
| 단위(프론트) | documentTemplate.ts | Vitest |
| 단위(백엔드) | HiddenBlockPolicy, TemplateTokenPolicy | pytest |
| 통합(백엔드) | composer._replace_tokens, 저장 binding | pytest |
| 실데이터 | 로컬 3건 | 점검 스크립트 + 채움 재현 스크립트 |

### 8.2 테스트 케이스

프론트 (`idt_front/src/utils/documentTemplate.test.ts`)

| ID | 케이스 | 기대 |
|----|--------|------|
| F-1 | body 안 `<style>@page{size:8.5in 11in}</style><p>2026년 11월</p>`, slot m=11 | `{{m}}월`, style 원문 그대로 (SC-1) |
| F-2 | 예시값이 style에만 있음 | missingSlots 포함, html 원본 반환 |
| F-3 | script·noscript·template 각각 | 매칭 안 됨 |
| F-4 | 조각 `<style>…</style><p>11월</p>` | 결과에 `<style>` 포함, `{{m}}월` (SC-2) |
| F-5 | htmlContainsText: style에만 있는 텍스트 | false |
| F-6 | buildPreviewHtml: body 안 style | style 안에 `<mark` 없음 |
| F-7 | head style(기존 정상) | 기존 결과와 동일 |
| F-8 | wizardTemplate 변환 경로에 body style | F-1과 같은 결과 |

백엔드

| ID | 파일 | 케이스 | 기대 |
|----|------|--------|------|
| B-1 | test_policies.py | spans: style·script·대소문자·속성·여러 블록 | 정확한 구간 |
| B-2 | test_policies.py | 닫는 태그 없음 | 구간 없음 |
| B-3 | test_policies.py | hidden_tokens: style 안 `{{m}}` | `['m']` |
| B-4 | test_policies.py | restore_samples: style 안만 복원, 본문 `{{m}}` 유지 | 구간 밖 바이트 동일 |
| B-5 | test_policies.py | TemplateTokenPolicy: 숨은 토큰만 있음 | 숨은 토큰 메시지 422 원인 |
| B-6 | test_policies.py | TemplateTokenPolicy: 숨은 + 본문 둘 다 | 거부 |
| B-7 | test_composer.py | 숨은 토큰 양식 채움 | `8.5in 11in` 유지, CSS에 `<mark` 없음 (SC-4) |
| B-8 | test_composer.py | 정상 양식 채움 | 수정 전과 동일 문자열 (SC-6) |
| B-9 | test_composer.py | 공란 값 + 숨은 토큰 | CSS 안 `[미기재]` 없음 |
| B-10 | 라우터/바인딩 테스트 | 숨은 토큰 skeleton 저장 | 422 (SC-3) |

### 8.5 실데이터 확인

- `python -m scripts.scan_hidden_template_tokens [--json]` (idt/ 에서) → 로컬 3건 id·이름·`deliberation_date_month` 출력, 쓰기 0 (SC-5)
- 로컬 3건 skeleton을 `_replace_tokens`에 넣는 scratchpad 재현 → `@page { size: 8.5in 11in` 확인 (SC-4)

---

## 9. Clean Architecture

### 9.4 This Feature's Layer Assignment

| Component | Layer | Location |
|-----------|-------|----------|
| HiddenBlockPolicy, HIDDEN_TEXT_TAGS | Domain | `idt/src/domain/document_extractor/policies.py` |
| TemplateTokenPolicy (수정) | Domain | 같은 파일 |
| DocumentComposer._replace_tokens (수정) | Infrastructure | `idt/src/infrastructure/document_extractor/composer.py` |
| 점검 스크립트 | 스크립트(운영 도구) | `idt/scripts/scan_hidden_template_tokens.py` |
| SKIP_TEXT_PARENTS, buildTextIndex, serializeDoc | 프론트 utils | `idt_front/src/utils/documentTemplate.ts` (모듈 내부 상수, export 안 함) |

---

## 10. Coding Convention Reference

### 10.4 This Feature's Conventions

| Item | Convention Applied |
|------|-------------------|
| 프론트 상수 | 컴포넌트 파일 아님, utils 내부 비공개 상수 |
| 로깅 | 기존 composer logger, 구조화 키 `document_template.hidden_token_restored` |
| 테스트 실행 | 백엔드 `uv run python -m pytest`, 프론트 `npx vitest run <파일>` |
| 포맷 | prettier 일괄 적용 금지(변경 줄만) |

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/src/domain/document_extractor/policies.py          (수정: HiddenBlockPolicy, TemplateTokenPolicy)
idt/src/infrastructure/document_extractor/composer.py  (수정: _replace_tokens)
idt/scripts/scan_hidden_template_tokens.py             (신규)
idt/tests/domain/document_extractor/test_policies.py   (테스트 추가)
idt/tests/infrastructure/document_extractor/test_composer.py (테스트 추가)
idt_front/src/utils/documentTemplate.ts                (수정)
idt_front/src/utils/documentTemplate.test.ts           (테스트 추가)
```

### 11.2 Implementation Order

1. [ ] 프론트: F-1~F-8 Red → `buildTextIndex` 부모 체인 검사(`closest`가 아닌 상향 순회, Text 노드라서) → 조각 직렬화 보존 → Green
2. [ ] 백엔드 도메인: B-1~B-6 Red → HiddenBlockPolicy → TemplateTokenPolicy 검사 추가 → Green
3. [ ] 백엔드 채움: B-7~B-9 Red → `_replace_tokens` 앞단 복원 + warning 로그 → Green, B-10
4. [ ] 점검 스크립트 + 로컬 3건 실측(SC-4·5)
5. [ ] 회귀: 추출기 묶음(백엔드), documentTemplate·wizardTemplate·ConfigPanel(프론트)

구현 메모

- 프론트 제외 판정: TreeWalker `acceptNode`에서 `node.parentElement`부터 `doc.body`까지 올라가며 tagName이 4종이면 `FILTER_REJECT`. `<template>` 내용은 DOM상 `content` DocumentFragment라 원래 TreeWalker에 안 잡히지만 명시적으로 포함한다.
- 조각 직렬화: `fullDoc=false`일 때 `doc.head`의 `style`·`link[rel=stylesheet]` outerHTML을 `body.innerHTML` 앞에 붙인다. 원래 head에 없던 것만 옮겨지므로(조각에는 head가 없음) 중복 위험이 없다. `<meta>`·`<title>`은 기존처럼 버린다.

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated Turns |
|--------|-----------|-------------|:---------------:|
| 프론트 인덱스·직렬화 | `module-1` | documentTemplate.ts + 테스트 F-1~8 | 10-15 |
| 도메인 정책·저장 검증 | `module-2` | HiddenBlockPolicy, TemplateTokenPolicy, B-1~6 | 10-15 |
| 채움 방어 | `module-3` | composer, B-7~10 | 8-12 |
| 점검 스크립트·실측 | `module-4` | 스크립트, SC-4·5 | 6-10 |

#### Recommended Session Plan

| Session | Phase | Scope | Turns |
|---------|-------|-------|:-----:|
| Session 1 | Do | `--scope module-1,module-2` | 25 |
| Session 2 | Do | `--scope module-3,module-4` + 회귀 | 20 |
| Session 3 | Check + Report | 전체 | 20 |

작업은 worktree `wt/extractor-tokenize-style-skip`(브랜치 `fix/extractor-tokenize-style-skip`), 프론트 node_modules junction.

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-06 | 초안: Option C, HiddenBlockPolicy 공유, 검사 순서(숨은 토큰 우선), 조각 style 보존 방식 | 배상규 |
| 0.2 | 2026-12-06 | Check 반영: 주석·속성값 가림·선형 탐색(G-1), 복원 위치(G-4), 스크립트 실행 명령(G-6) | 배상규 |
