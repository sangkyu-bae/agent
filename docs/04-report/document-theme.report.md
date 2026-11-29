# document-theme 완료 보고서

> **기능**: 문서생성기 산출물(PDF/Word)에 관리자가 등록한 테마를 입히는 공유 테마 라이브러리
> **기간**: 2026-11-27 ~ 2026-11-29
> **작성자**: 배상규
> **최종 일치율**: 96.8% (Act-1 반영)
> **저장소**: idt·idt_front(worktree `../wt/document-theme`, branch `feature/document-theme`), agent_mcp(worktree `../wt/mcp-doc-theme`, branch `feat/doc-convert-base-docx`)

---

## Executive Summary

### 1.1 개요

| 항목 | 내용 |
|------|------|
| 출발점 | "스킬로 문서 스타일을 지정할 수 있나"라는 질문. 스킬 지시는 워커에 2,000자로 잘려 전달되고, LLM 출력의 `style` 금지·Word 변환기의 CSS 무시 때문에 모양은 바꿀 수 없었다 |
| 선택한 해법 | 모양을 LLM이 아니라 저장된 테마 값이 정한다. PDF는 CSS, Word는 기준 docx로 서버가 입힌다 |
| 설계안 | C(실용 균형) — CRUD는 스킬 구조 차용, CSS는 도메인 순수 정책, 기준 docx는 infrastructure, 생성기는 `ThemeApplier` 하나만 의존 |

### 1.2 결과 요약

| 항목 | 결과 |
|------|------|
| 성공 기준 | 5/5 충족 (실에이전트 실행·실브라우저 확인) |
| 일치율 | 96.8% (Structural 97 · Functional 92 · Contract 97 · Runtime 100) |
| 회귀 | 백엔드·프론트 모두 master 상시 실패 목록과 동일(신규 실패 0), agent_mcp 131 passed |
| 발견해 고친 기존 결함 | PDF 띄어쓰기 검은 네모(모든 PDF), 테마 API 커밋-응답 경합 |

### 1.3 전달한 가치

| 관점 | 내용 |
|------|------|
| **문제** | 생성 문서가 항상 기본 모양이라 회사 문서로 바로 쓸 수 없었다. 스킬·프롬프트로는 모양을 정할 수 없었다 |
| **해법** | 공유 테마 라이브러리(`document_theme`)를 문서 유형이 `theme_id`로 참조하고, 변환 직전 서버가 PDF용 CSS·Word용 기준 docx를 만들어 입힌다. 변환 MCP는 테마를 모르는 일반 규칙 3개만 갖는다 |
| **기능/UX 효과** | 운영자가 `/document-themes`에서 글꼴·색·용지·여백·머리글·바닥글·로고를 정하고 견본 PDF로 확인한 뒤, 빌더에서 문서 유형에 연결한다. 실행 결과 PDF·Word 모두 테마대로 나온다(실측). 테마가 삭제되면 기본 모양으로 생성되고 빌더에 경고가 뜬다 |
| **핵심 가치** | 모양이 저장된 값으로 고정돼 같은 문서 유형은 늘 같은 모양으로 나온다. 함께 고친 띄어쓰기 결함으로 PDF 산출물이 실제로 쓸 수 있는 상태가 됐다 |

## 1.4 성공 기준 최종 상태

| SC | 상태 | 근거 |
|----|:----:|------|
| SC-1 PDF 테마 반영 | ✅ | 실행 PDF: A4·Pretendard·머리글/바닥글·"1 / 2"·제목 #1F3864·로고 (`spikes/document-theme/e2e/check.json`) |
| SC-2 Word 테마 반영 | ✅ | 실행 DOCX: 여백·머리글 로고·PAGE·Heading 1 20pt #1F3864·`ThemeTable`·Strong 6곳 |
| SC-3 테마 미지정 불변 | ✅ | 테마 없는 경로는 어댑터 호출 형태 그대로, 전체 회귀 신규 실패 0 |
| SC-4 남의 private 차단 | ✅ | 조회 404·연결 거부 테스트 |
| SC-5 화면 흐름 | ✅ | 실브라우저: 생성 → 미리보기 → 빌더 연결 → 재진입 유지 → 삭제 확인 → 사용 불가 경고 |

**5/5**

## 1.5 주요 결정과 결과

| 결정 | 따랐나 | 결과 |
|------|:------:|------|
| D1 공유 라이브러리(스킬 공개 범위 차용) | ✅ | 여러 에이전트가 테마 하나를 공유, 사용 수 표시 |
| D2 구조화 항목 입력(자유 CSS 금지) | ✅ | 값 검증 + 결정적 렌더, CSS 주입 테스트 통과 |
| D3·D4 Word는 MCP `base_docx`, 기준 docx는 idt 생성 | ✅ | MCP는 테마 무관 규칙 3개. 양식 docx 업로드(B 방식)도 같은 통로 사용 가능 |
| D6 LLM 프롬프트 불변 | ✅ | sanitize 뒤에만 테마 CSS |
| D7 테마 사용 불가 시 폴백 | ✅ | 실측: 삭제 후 기본 모양 생성 |
| D12 권한은 연결 시만 검사 | ✅ | 실행 노드에 소유자 정보 불필요 |
| D14 임베드 대상 아닌 글꼴은 임베드 생략 + 머리글 문자 서브셋 포함 | ✅ | 실렌더에서 쪽 번호 `/` 누락 발견 → 숫자·`/` 추가 |
| D17 같은 테마 재저장은 검사 생략 | ✅ | 실측: 삭제된 테마로 에이전트 재저장 200 |
| D19 테마 변경 API는 응답 전 커밋 | ✅ | 경합 4/10 → 0/20 |

---

## 2. 관련 문서

- Plan: `docs/01-plan/features/document-theme.plan.md` (v0.2)
- Design: `docs/02-design/features/document-theme.design.md` (v0.2, §12.1 달라진 점)
- Analysis: `docs/03-analysis/document-theme.analysis.md`, 정적 대조 원본 `document-theme.gap-detector.md`
- 스파이크·실측 증거: `docs/02-design/spikes/document-theme/` (`e2e/` 포함)

## 3. 완료 항목

### 3.1 기능 요구사항

| FR | 내용 | 상태 |
|----|------|:----:|
| FR-01·02 | 테마 CRUD, 공개 범위·권한 | ✅ |
| FR-03 | 값 범위·형식 검증 | ✅ |
| FR-04 | 로고 PNG/JPEG·200KB·매직 바이트 | ✅ (크기(px) 검사는 제외 — §12.1) |
| FR-05 | 문서 유형 테마 연결(열람 가능한 것만) | ✅ |
| FR-06 | PDF CSS + 폰트 임베드 공존 | ✅ |
| FR-07 | Word 기준 docx(MCP 일반 규칙) | ✅ |
| FR-08 | 테마 없으면 기존 결과 | ✅ |
| FR-09 | 삭제·권한 상실 시 폴백 + 경고 로그 | ✅ |
| FR-10 | 견본 미리보기 API | ✅ |
| FR-11 | 프론트 편집·미리보기·선택 | ✅ |
| FR-12 | LLM 스타일 금지 유지 | ✅ |

### 3.2 산출물

| 범위 | 주요 산출물 |
|------|------------|
| DB | V103 `document_theme`, V104 `document_generation_type.theme_id` |
| idt 도메인 | `domain/document_theme/` (schemas·policies·fonts·css_policy·preview_sample·interfaces·exceptions) |
| idt 응용·API | 테마 UseCase 6종 + `ThemeAccessChecker`, `document_theme_router.py`(CRUD + `/preview`), 에이전트 생성·수정·조회 연결 |
| idt 인프라 | 저장소 + `SessionScopedDocumentThemeReader`, `DocxThemeBuilder`, `ThemeApplier`, 어댑터·임베더·생성기·노드 확장 |
| agent_mcp | `HtmlDocxConverter`의 `base_docx`·`table_style`·Strong 규칙 |
| idt_front | `/document-themes` 화면, `DocumentThemeSelect`, 타입·서비스·훅·MSW, 공통 인터셉터 blob 오류 해석 |

## 4. 미완료 항목

### 4.1 다음으로 넘긴 것

| 항목 | 내용 |
|------|------|
| Minor G-5·G-6·G-8·G-11·G-12 | 부분 spec 복원, 부서 ID 잔존, 미리보기 fail-open, LIKE 이스케이프, 읽기 전용 부서명 표시 |
| G-7 | Design §7 숫자 포맷 문구(`.2f` → `:g`) 갱신 |
| 양식 docx 업로드(B 방식) | `base_docx` 통로는 준비됨 |
| 문서추출기·발표자료생성기 적용 | `ThemeApplier` 재사용 가능 |
| Word 글꼴 확대 | 지금은 맑은 고딕 고정(D15) |

### 4.2 범위 밖 기존 결함 (보고, 결정 필요)

| 결함 | 영향 |
|------|------|
| 앱 전체 `get_session`이 응답 후 커밋 | 만들기 직후 목록 누락, 커밋 실패가 성공 응답으로 가려짐. 테마 API만 `scope="function"`으로 수정 |
| `final_answer`가 문서 다운로드 링크를 버림 | 사용자가 생성 파일 링크를 못 받음(트레이스에는 있음) |
| 스킬 상세 조회가 존재하지 않는 `User.department_ids`를 읽음 | 부서 공개 스킬 403 가능 |

## 5. 품질 지표

### 5.1 최종 분석

| 축 | 점수 |
|----|:----:|
| Structural | 97 |
| Functional | 92 |
| Contract | 97 |
| Runtime | 100 |
| **Overall** | **96.8%** |

### 5.2 해결한 문제

| 문제 | 발견 시점 | 조치 |
|------|----------|------|
| Word가 강조색·표 머리행을 못 따름 | 스파이크 | `Strong` 스타일 규칙 + `ThemeTable` 조건부 서식 |
| 표 행 높이가 본문 줄 간격을 따라 커짐 | module-3 렌더 | 표 스타일에 단락 간격 |
| 쪽 번호 `/` 대체 글꼴 | module-4 실렌더 | 서브셋 추가 문자 |
| PDF 띄어쓰기 검은 네모(기존, master 재현) | module-4 실렌더 | 서브셋에 U+0020·U+00A0 상시 포함 |
| 저장 직후 목록 누락(커밋-응답 경합) | 화면 확인 | 테마 변경 API `scope="function"` |
| 새 폼 즉시 이름 오류·미리보기 비활성·사용 0 문구 | 화면 확인 | 폼 수정 |
| 부서 삭제 후 테마 조회 500 (G-2) | Check | 고아 부서 공개 → private으로 읽기 |
| 빌더 모달에 새 테마 늦게 보임 (G-3) | Check | 선택기만 포커스 시 재조회 |
| 다른 부서로 공개 가능 (G-4) | Check | 소속 부서 검증 |
| 미리보기 오류 메시지 소실 (G-9) | Check | 공통 인터셉터 blob 오류 해석 |
| 맞지 않는 PDF 한글 경고 문구 | Check | 제거 |

## 6. 회고

### 6.1 잘된 점

- **설계 전 스파이크**로 Word 반영 범위를 실측해 가장 큰 위험(htmldocx)을 Design 전에 없앴다. MCP를 테마와 무관하게 둘 수 있다는 결론(D4)도 여기서 나왔다.
- **실제 렌더를 눈으로 확인**해 단위 테스트로는 안 보이는 결함 3건(쪽 번호 글꼴, 띄어쓰기, 표 행 높이)을 잡았다.
- **화면 확인 중 의심을 재현으로 가렸다**: 목록 누락을 페이지 재마운트·서버 경합·캐시 순으로 좁혀, 연결 분리 재현(4/10)으로 원인을 확정한 뒤 고쳤다.

### 6.2 아쉬운 점

- 처음 경합 재현을 같은 keep-alive 연결로 해서 "경합 없음"으로 잘못 볼 뻔했다.
- gap-detector가 실측 완료를 모른 채 정적 점수(89.5%)를 냈다. 에이전트에 실측 상태를 함께 넘겨야 한다.
- 테스트용 QueryClient 기본값(포커스 리패치 켜짐)이 앱 설정과 달라, 처음 쓴 G-3 테스트가 고치기 전부터 통과했다.

### 6.3 다음에 시도할 것

- 화면 기능은 실브라우저 확인을 module 단위로 일찍 넣는다(이번엔 module-6에 몰렸다).
- 앱 설정에 의존하는 프론트 테스트는 전용 QueryClient를 쓴다.

## 7. 프로세스 제안

| 항목 | 제안 |
|------|------|
| gap-detector 호출 | 실측 결과 경로를 프롬프트에 넣어 Runtime 축을 반영하게 한다 |
| 공통 결함 | `get_session` 커밋 시점은 별도 사이클로 앱 전체 결정 |

## 8. 다음 단계

### 8.1 바로 할 일

1. agent_mcp PR(`feat/doc-convert-base-docx`) → 머지 → 운영 변환 서버 배포
2. idt·idt_front PR(`feature/document-theme`) → 머지 → 배포(V103·V104 Flyway, `python-docx` 의존성, `DOCUMENT_GENERATOR_HTML_TO_DOC_TOOL_ID` 설정 확인)
3. 로컬 정리: 8003 컨테이너는 머지 후 main으로 재빌드(원본 이미지 `:pre-theme` 보관 중), worktree 삭제 전 `idt_front/node_modules` junction 제거
4. `/pdca archive document-theme`

### 8.2 다음 사이클 후보

- 앱 전체 `get_session` 커밋 시점(`scope="function"`)
- `final_answer` 다운로드 링크 보존
- 양식 docx 업로드로 테마 만들기(B 방식)

## 9. 변경 이력

### v1.0.0 (2026-11-29)

- 추가: 문서 테마 라이브러리(API·화면), 문서생성기 PDF/Word 테마 적용, 변환 MCP `base_docx`
- 수정: PDF 폰트 서브셋 띄어쓰기 글리프 누락, blob 요청 오류 메시지, 문서생성기 PDF 경고 문구 제거

## 버전 이력

| 버전 | 날짜 | 변경 |
|------|------|------|
| 1.0 | 2026-11-29 | 최초 작성 |
