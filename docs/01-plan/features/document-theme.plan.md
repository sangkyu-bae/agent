# document-theme 계획 문서

> **요약**: 관리자가 등록한 문서 테마(글꼴·색·용지·여백·머리글/바닥글·로고)를 문서생성기 산출물(PDF/Word)에 서버가 입힌다. LLM은 내용만 쓰고 모양은 테마가 정한다.
>
> **프로젝트**: sangplusbot (idt · idt_front · agent_mcp/mcp-doc-convert-server)
> **작성자**: 배상규
> **작성일**: 2026-11-27
> **상태**: Draft
> **작업 위치**: worktree `../wt/document-theme` (branch `feature/document-theme`), agent_mcp는 별도 worktree(Do 단계에서 생성)

---

## Executive Summary

| 관점 | 내용 |
|------|------|
| **문제** | 문서생성기가 만든 PDF/Word의 모양을 정할 방법이 없다. LLM 출력은 `style` 태그가 금지되어 있고(`GENERATE_GUIDELINES` 5번), Word는 빈 `Document()`에서 시작하므로 항상 python-docx 기본 모양으로 나온다. 스킬로 "이런 모양으로"라고 지시해도 반영되지 않는다. |
| **해결** | 공유 테마 라이브러리(`document_theme`)를 만들고 문서 유형이 `theme_id`로 참조한다. 변환 직전에 서버가 테마를 PDF용 CSS와 Word용 기준 docx로 만들어 입힌다. LLM 프롬프트는 바꾸지 않는다. |
| **기능/UX 효과** | 운영자가 화면에서 글꼴·색·여백·머리글/바닥글·로고를 정하고 견본 PDF로 미리 확인한 뒤, 여러 에이전트의 문서 유형에 같은 테마를 연결한다. 같은 문서 유형은 항상 같은 모양으로 나온다. |
| **핵심 가치** | 문서생성기 산출물을 회사 문서 모양 그대로 바로 쓸 수 있게 된다. 모양을 LLM이 아니라 저장된 값이 정하므로 결과를 예측할 수 있다. |

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 생성 문서가 항상 기본 모양으로 나와서 회사 문서로 바로 쓸 수 없다. 스킬·프롬프트로는 모양을 바꿀 수 없다(style 금지, Word는 CSS 미반영). |
| **WHO** | P2 KB 운영자/에이전트 소유자(테마 등록·연결), 문서생성기 결과물을 받는 최종 사용자 |
| **RISK** | Word 변환기(htmldocx)가 기준 docx 스타일을 기대만큼 따르지 않을 수 있다(특히 표 머리행 색). PDF 글꼴은 임베드 가능한 폰트 파일로 제한된다. |
| **SUCCESS** | 같은 테마를 연결한 문서의 PDF·Word 둘 다에서 글꼴·제목 색·여백·머리글/바닥글·로고가 테마 값과 일치하고, 테마 미지정 문서 유형은 기존 결과와 같다. |
| **SCOPE** | ① 도메인·DB·API ② 테마 렌더러(CSS/기준 docx) ③ 변환 MCP `base_docx` 옵션 ④ 생성기 배선 ⑤ 프론트 편집·미리보기·선택 |

---

## 1. 개요

### 1.1 목적

문서생성기(`document_generator`) 산출물의 **시각적 모양**을 관리자가 등록한 테마로 고정한다. 내용 작성(LLM)과 모양(테마)을 분리해서 결과를 예측할 수 있게 만든다.

### 1.2 배경

- doc-generator Plan §2.3(2026-08)에서 "예시 문서 업로드 기반 스타일 참고본"을 후속 후보로 미뤄 두었다.
- 스킬을 문서 스타일 수단으로 쓰는 방안을 검토했지만(2026-11-27 논의) 다음 이유로 맞지 않았다.
  - 스킬 지시는 워커에 `[에이전트 지침]`으로 전달되지만 2,000자에서 잘리고(`prompt_rendering.py:71`), 모양은 애초에 지시로 바꿀 수 없다.
  - 스킬 스크립트 + 파이썬 실행 도구는 지금 샌드박스(기본 모듈만 허용, `open` 금지, 5초)로 불가능하다. 확장하면 사용자 코드를 서버에서 실행하게 되어 보안·일관성 비용이 크다.
- 변환 경로 실측 결과:
  - PDF: `WeasyPrintConverter`(`agent_mcp/.../converters/html_pdf.py`). CSS가 거의 그대로 반영되며, `@page` 여백·머리글/바닥글·쪽 번호도 가능하다.
  - Word: `HtmlDocxConverter`(`html_docx.py`). `Document()` + `htmldocx`라서 CSS가 반영되지 않고 태그가 Word 기본 스타일(Heading 1, Normal, Table Grid)로 옮겨진다. 기준 docx에서 시작하면 그 문서의 스타일 정의를 따른다.
  - 한글 폰트: PDF에만 `HtmlFontEmbedder`가 Pretendard를 서브셋 임베드한다(`resources/fonts/`, OFL). Word에는 폰트를 싣지 않는다(`document_conversion_adapter.py:119`).

### 1.4 사전 확인(스파이크) 결과 — 2026-11-27

운영과 같은 변환 컨테이너(`agent_mcp-mcp-doc-convert-server-1`: WeasyPrint 69, htmldocx, python-docx 1.2, LibreOffice)에서 견본 HTML(h1~h3, p, strong/em, ul, 표 8행, 3쪽 분량)에 테마를 입혀 확인했다. Word는 LibreOffice로 PDF 렌더해 눈으로도 확인했다.

| 항목 | PDF (테마 CSS) | Word (기준 docx + htmldocx) | Word 처리 방법 |
|------|:--------------:|:---------------------------:|----------------|
| 용지·방향 | ✅ A4 210×297 | ✅ | 기준 docx 섹션 |
| 여백 | ✅ | ✅ 25/25/20/20mm | 기준 docx 섹션 |
| 본문 글꼴·크기·줄 간격 | ✅ Pretendard 임베드 | ✅ styles.xml에 반영 | `Normal` 스타일 (`w:eastAsia` 포함 4종 rFonts 지정 필수) |
| H1~H3 크기·색·굵기 | ✅ 20/14pt, #1F3864 | ✅ | htmldocx가 `Heading 1~3` 스타일을 그대로 씀, 직접 서식 0건 |
| 강조색(strong) | ✅ #C00000 | ❌ → ✅ | htmldocx는 `run.bold`만 지정. 변환 뒤 "굵은 run → 기준 docx의 `Strong` 스타일" 규칙으로 해결 |
| 표 머리행 배경·글자색 | ✅ | ❌ → ✅ | 기준 docx에 firstRow 조건부 서식을 가진 표 스타일(`ThemeTable`)을 넣고 `parser.table_style`로 지정. htmldocx 표는 `tblLook firstRow=1`이라 그대로 적용됨 |
| 머리글 문구·로고 | ✅ `@page` margin box, 로고 data URI | ✅ | 기준 docx 머리글. `Header` 스타일 기본 탭(가운데·오른쪽)을 지워야 오른쪽 정렬됨 |
| 바닥글·쪽 번호 | ✅ "1 / 3" | ✅ PAGE 필드 | 기준 docx 바닥글 |
| 페이로드 | 로고 1.3KB | 기준 docx 약 40KB | — |

결론:
- **PDF는 CSS만으로 모든 항목이 된다.**
- **Word도 모든 항목이 된다.** 변환 MCP는 테마 값을 몰라도 된다. MCP가 할 일은 일반 규칙 세 가지뿐이다: ① `base_docx`에서 시작 ② `table_style` 옵션(기준 docx에 있으면 사용, 없으면 `Table Grid`) ③ 굵은 run에 기준 docx의 `Strong` 스타일 적용. 양식 docx 업로드(B 방식)도 같은 규칙으로 동작한다.
- 남은 조정: `ThemeTable`에 단락 간격(`spacing after=0, line=240`)을 넣지 않으면 표 행이 본문 줄 간격(1.6)을 따라 높아진다.
- 렌더 확인용 컨테이너에는 맑은 고딕이 없어서 Word 렌더 이미지의 영문은 대체 글꼴로 보였다. styles.xml에는 지정 글꼴이 정상 기록되므로 Windows Word에서는 문제없다. 미리보기(FR-10)는 PDF로 하므로 영향이 없다.
- PDF 글꼴 선택지: idt가 임베드하는 Pretendard 외에, 변환 컨테이너에 `Noto Sans CJK KR`이 시스템 글꼴로 설치되어 있어 임베드 없이도 쓸 수 있다.
- idt에는 python-docx가 없다(`idt/pyproject.toml`). 기준 docx를 idt에서 만들려면 의존성을 추가해야 한다.

### 1.3 관련 문서

- doc-generator 아카이브: `idt/docs/archive/2026-08/doc-generator/`
- 한글 폰트 수정: `idt/docs/01-plan/features/fix-doc-generator-korean-font.plan.md`
- 스킬 저장 구조(공개 범위 차용 대상): `idt/db/migration/V033__create_skill_definition.sql`
- 위키: `docs/wiki/backend/db/erd-agent.md`, `docs/wiki/frontend/screens/agent-screens.md`

---

## 2. 범위

### 2.1 포함

- [ ] `document_theme` 공유 라이브러리: 소유자 + 공개 범위(private/department/public), 소프트 삭제
- [ ] `document_generation_type.theme_id` 참조(NULL = 테마 없음, 기존 동작)
- [ ] 테마 항목(구조화 값, 자유 CSS 아님)
  - 글꼴·글자 크기: 본문, H1~H3의 글꼴·크기·굵기, 줄 간격
  - 색: 제목 색, 강조색, 표 머리행 배경·글자색
  - 용지·여백: A4/Letter, 세로/가로, 상하좌우 여백(mm)
  - 머리글·바닥글·로고: 머리글/바닥글 문구, 쪽 번호 표시, 로고 이미지(PNG/JPEG)
- [ ] 테마 렌더러: 테마 → PDF용 CSS, 테마 → Word용 기준 docx
- [ ] 변환 MCP `html_to_docx`에 `base_docx` 옵션 추가(base64). 없으면 기존처럼 `Document()`
- [ ] 문서생성기 배선: sanitize 뒤 테마 적용 → 변환
- [ ] 테마 CRUD API + 견본 미리보기 API(PDF)
- [ ] 프론트: 테마 목록·편집 화면, 견본 PDF 미리보기, 빌더의 문서 유형 설정에 테마 선택

### 2.2 제외 (후속 후보)

- 회사 양식 docx 업로드로 테마 만들기(B 방식). `base_docx` 통로는 이번에 만들어 두므로 이후 연결만 하면 된다.
- 문서추출기(`document_extractor`)·발표자료생성기·`pdf_export` 적용
- 테마 복제(fork), 테마 버전 이력
- 스킬에서 테마 지정, 자유 CSS 입력
- Word 폰트 임베드(Word 형식 제약)

---

## 3. 요구사항

### 3.1 기능 요구사항

| ID | 요구사항 | 우선순위 | 상태 |
|----|----------|:--------:|:----:|
| FR-01 | 테마를 생성·조회·수정·소프트 삭제할 수 있다. 소유자만 수정·삭제할 수 있다. | High | Pending |
| FR-02 | 테마 공개 범위는 private/department/public이고, 열람 권한 규칙은 스킬(`SkillVisibilityPolicy`)과 같다. | High | Pending |
| FR-03 | 테마 항목 값은 정해진 범위로 검증한다(글꼴은 허용 목록, 색은 `#RRGGBB`, 크기·여백은 최소~최대, 머리글/바닥글 문구 길이 상한). | High | Pending |
| FR-04 | 로고는 PNG/JPEG만 받고 크기 상한(초안 200KB)을 둔다. 머리글 왼쪽 또는 오른쪽에 배치한다. | Medium | Pending |
| FR-05 | 문서 유형에 `theme_id`를 연결·해제할 수 있다. 사용자가 열람할 수 있는 테마만 연결할 수 있다. | High | Pending |
| FR-06 | PDF: 테마 CSS를 HTML `<head>`에 넣어 변환한다. 한글 폰트 임베드(`_embed_fonts`)와 함께 동작한다. | High | Pending |
| FR-07 | Word: 테마로 만든 기준 docx를 MCP `html_to_docx`의 `base_docx` 옵션으로 보내고, 변환기는 그 문서에서 시작한다. MCP는 테마 값 없이 일반 규칙만 적용한다(`table_style` 옵션, 굵은 run → `Strong` 스타일). (§1.4) | High | Pending |
| FR-08 | 테마가 없는(NULL) 문서 유형은 지금과 같은 결과를 낸다. | High | Pending |
| FR-09 | 연결된 테마가 삭제됐거나 열람 권한이 사라졌으면 테마 없이 생성하고 경고 로그를 남긴다(실패시키지 않음). | Medium | Pending |
| FR-10 | 견본 미리보기 API: 고정된 견본 HTML(제목·본문·표)에 테마를 입혀 PDF로 돌려준다. | Medium | Pending |
| FR-11 | 프론트: 테마 목록·편집 화면(항목 입력, 로고 업로드), 견본 PDF 미리보기, 문서 유형 설정 모달에 테마 선택 | High | Pending |
| FR-12 | LLM 출력의 스타일 금지 규칙은 유지한다. 테마 CSS는 sanitize 이후에 서버가 넣는다. | High | Pending |

### 3.2 비기능 요구사항

| 항목 | 기준 | 측정 방법 |
|------|------|-----------|
| 일관성 | 같은 테마·같은 HTML 입력이면 CSS와 기준 docx가 항상 같다(결정적 렌더). | 렌더러 단위 테스트(동일 입력 → 동일 바이트/문자열) |
| 성능 | 테마 적용으로 늘어나는 변환 페이로드 ≤ 로고 크기 + 50KB | 어댑터 테스트에서 페이로드 크기 측정 |
| 보안 | 테마 값은 CSS로 그대로 이어붙이지 않고 검증된 값만 템플릿에 넣는다(CSS 주입 방지). 로고는 MIME과 매직 바이트를 확인한다. | 정책 테스트(악성 값 거부) |
| 호환성 | 기존 문서생성기 테스트 무회귀, MCP 기존 html_to_docx 호출(옵션 없음) 무회귀 | pytest(idt, agent_mcp) |

---

## 4. 성공 기준

### 4.1 완료 정의

- [ ] SC-1: 테마를 연결한 문서 유형으로 PDF를 생성하면 본문 글꼴, 제목 색, 용지·여백, 머리글/바닥글 문구, 쪽 번호, 로고가 테마 값과 일치한다(PDF 텍스트·페이지 크기 추출로 확인).
- [ ] SC-2: 같은 조건으로 Word를 생성하면 `styles.xml`의 Normal/Heading 1~3 글꼴·크기·색, 섹션 여백·용지, 머리글/바닥글 문구·로고가 테마 값과 일치한다(python-docx로 확인).
- [ ] SC-3: 테마 미지정 문서 유형의 산출물이 변경 전과 같다(기존 테스트 통과 + HTML 입력 동일).
- [ ] SC-4: 다른 사용자의 private 테마는 조회·연결할 수 없다(403/404).
- [ ] SC-5: 화면에서 테마를 만들고, 견본 PDF로 확인하고, 문서 유형에 연결해 실제 에이전트 실행으로 테마가 입혀진 문서를 받는다(실브라우저 확인).

### 4.2 품질 기준

- [ ] 백엔드·MCP 신규 코드 TDD(Red → Green), 신규 모듈 커버리지 80% 이상
- [ ] 프론트 Vitest + MSW 테스트, 린트·타입 오류 0
- [ ] 기존 회귀는 master 상시 실패 목록 제외 기준으로 비교

---

## 5. 위험과 대응

| 위험 | 영향 | 가능성 | 대응 |
|------|:----:|:------:|------|
| ~~htmldocx가 기준 docx의 스타일을 일부만 따른다.~~ **해소(§1.4)** | — | — | 강조색·표 머리행은 `Strong` 스타일 규칙과 `ThemeTable` 표 스타일로 해결됨을 실측했다. htmldocx 버전이 바뀌면 같은 견본으로 회귀 테스트한다. |
| PDF 글꼴은 임베드 폰트 파일이나 변환 컨테이너의 시스템 글꼴이 있어야 한다. | Medium | High | 1차 허용 글꼴: PDF는 Pretendard(idt 임베드), Noto Sans CJK KR(컨테이너 설치). Word는 같은 이름에 대체 글꼴(맑은 고딕)을 함께 지정한다. 글꼴 추가는 폰트 파일 추가와 함께 한다. |
| Word는 받는 사람 PC에 글꼴이 없으면 다르게 보인다. | Medium | Medium | Word용 글꼴 이름에 대체 글꼴(맑은 고딕)을 함께 지정하고, 화면에 "Word는 받는 PC의 글꼴을 따릅니다"라고 안내한다. |
| 사용자 입력이 CSS로 들어가 주입 공격이 된다. | High | Low | 자유 CSS를 받지 않는다. 값 타입·범위 검증 후 서버 템플릿에만 넣는다. 머리글/바닥글 문구는 CSS 문자열 이스케이프를 거친다. |
| 로고가 커서 MCP 요청 크기·변환 시간이 늘어난다. | Medium | Medium | 업로드 상한(초안 200KB), 서버 측 다운스케일은 후속. 폰트 임베드 상한(`document_font_max_embed_kb`)과 합산 한도를 Design에서 정한다. |
| idt와 agent_mcp 배포 순서가 어긋난다. | Medium | Medium | MCP 옵션은 선택값이라 구버전 idt와 호환된다. idt는 MCP가 `base_docx`를 모르면(경고 반환) 테마 없이 생성된 것으로 기록한다. 배포 순서: MCP → idt. |
| 마이그레이션 번호 충돌(진행 중인 market-index-ytd-chart가 V102 사용) | Low | High | 이 기능은 V103부터 쓰고, 머지 직전에 master 기준으로 번호를 다시 확인한다. |

---

## 6. 영향 분석

### 6.1 변경 자원

| 자원 | 종류 | 변경 내용 |
|------|------|-----------|
| `document_theme` | DB 테이블 (신규) | 테마 본문(JSON), 로고, 소유자·공개 범위·부서, 상태 |
| `document_generation_type` | DB 테이블 | `theme_id` VARCHAR(36) NULL 추가(FK ON DELETE SET NULL 여부는 Design 결정, 소프트 삭제가 기본이므로 FK는 유지 가능) |
| `DocumentGenerationType` | 도메인 엔티티 | `theme_id: str \| None` 필드 추가 |
| `DocumentGenerator.generate` | 인프라 | sanitize 뒤 테마 적용 단계 추가, 어댑터에 옵션 전달 |
| `DocumentConversionAdapter.to_document` | 인프라 | 선택 인자 `options`(예: `base_docx`) 추가, PDF CSS 삽입·폰트 임베드 순서 조정 |
| `HtmlFontEmbedder` | 인프라 | 테마 글꼴을 고를 수 있게 확장(기본값은 지금과 같음) |
| `html_to_docx` / `HtmlDocxConverter` (agent_mcp) | MCP 도구 | `options.base_docx` 지원 |
| 문서 유형 API·스키마 | API | 요청·응답에 `theme_id` 추가 |
| 테마 API (신규) | API | CRUD + 견본 미리보기 |
| `DocumentGeneratorConfigModal/Panel` | 프론트 | 테마 선택 추가 |
| 테마 관리 화면 (신규) | 프론트 | 목록·편집·미리보기 |

### 6.2 현재 사용처

| 자원 | 동작 | 코드 경로 | 영향 |
|------|------|-----------|------|
| `document_generation_type` | CREATE/UPDATE | 문서 유형 저장 UseCase, `DocumentGeneratorConfigModal.tsx` | `theme_id` 선택값 추가. 미전송 시 NULL → 영향 없음 |
| `document_generation_type` | READ | `generation_type_repository.find_active_by_agent_worker` → 생성 노드 | 필드 추가만. 영향 없음 |
| `document_generation_type` | DELETE | `soft_delete_by_agent`(에이전트 삭제 시) | 영향 없음 |
| `DocumentConversionAdapter.to_document` | 호출 | 문서생성기, 문서추출기, `pdf_export` | 새 인자는 선택값(기본 None) → 추출기·pdf_export 영향 없음. 확인 필요 |
| `html_to_docx` MCP 도구 | 호출 | 문서생성기, 문서추출기 | 옵션 없으면 기존 동작 → 영향 없음 |
| `HtmlFontEmbedder.wrap` | 호출 | `to_document`(PDF만) | 기본 글꼴 유지 시 영향 없음. 확인 필요 |
| `agentDetailMapping.ts`, `types/documentGenerator.ts` | 프론트 매핑 | 빌더 편집 진입 시 문서 유형 복원 | `themeId` 매핑 추가 필요 |

### 6.3 확인 항목

- [ ] 문서추출기·`pdf_export`가 `to_document` 시그니처 변경 뒤에도 동일하게 동작
- [ ] 에이전트 삭제 시 문서 유형 소프트 삭제가 테마에 영향을 주지 않음
- [ ] 테마 소프트 삭제 시 참조 문서 유형은 생성 시점에 폴백(FR-09)

---

## 7. 아키텍처 고려사항

### 7.1 프로젝트 레벨

Enterprise(기존 idt 구조: domain / application / infrastructure / api, DI). 신규 모듈도 같은 레이어 구조를 따른다.

### 7.2 주요 결정

| 결정 | 선택지 | 선택 | 근거 |
|------|--------|------|------|
| D1 테마 저장 | 공유 라이브러리 / 문서 유형 내장 | **공유 라이브러리** (`document_theme`) | 회사 보고서 모양 하나를 여러 에이전트가 같이 쓴다. 공개 범위 구조는 스킬(V033)을 차용한다. (사용자 결정 2026-11-27) |
| D2 테마 정의 방식 | 항목 입력 / 양식 docx 업로드 / 자유 CSS | **항목 입력(구조화 JSON)** | 운영자가 CSS를 몰라도 되고, 값 검증과 결정적 렌더가 가능하다. docx 업로드는 후속. |
| D3 Word 적용 위치 | 변환 MCP 기준 docx / idt 변환 뒤 보정 | **변환 MCP `base_docx` 옵션** | 변환 책임을 한곳에 둔다. B 방식(양식 업로드)도 같은 통로를 쓴다. (사용자 결정) |
| D4 기준 docx 생성 위치 | idt에서 생성해 전달 / MCP가 테마 JSON을 받아 생성 | **idt 생성** (스파이크로 근거 확보, Design에서 최종 확정) | §1.4에서 MCP가 테마 값 없이 일반 규칙 세 가지만으로 모든 항목을 처리함을 확인했다. MCP를 테마와 무관하게 두면 B 방식(양식 docx 업로드)도 같은 통로를 쓴다. 대가: idt에 `python-docx` 의존 추가(순수 파이썬, lxml 기반). |
| D5 PDF 적용 | 테마 CSS를 `<head>`에 삽입 | **삽입** | WeasyPrint가 CSS를 반영한다. 머리글/바닥글·쪽 번호는 `@page` margin box로 만든다. |
| D6 LLM 프롬프트 | 유지 / 테마 정보 전달 | **유지** | 모양은 서버가 결정한다. LLM에 테마를 알리면 다시 스타일을 쓰려는 시도가 생긴다. |
| D7 테마 없음·삭제 | 실패 / 폴백 | **기본 모양으로 폴백 + 경고 로그** | 생성 자체를 막지 않는다(fail-open). 소유자가 화면에서 연결 상태를 확인할 수 있게 한다. |
| D8 로고 저장 | DB / 첨부 저장소 | Design에서 확정 (초안: **DB**, 200KB 상한) | 테마와 수명이 같고 크기가 작다. 첨부 저장소는 실행 산출물용이다. |
| D9 프론트 범위 | 편집+미리보기 / 편집만 / 백엔드만 | **편집+미리보기** | P2 운영자가 직접 쓰는 기능이라 화면이 있어야 완결된다. (사용자 결정) |

### 7.3 구성 개요

```
[관리자] 테마 편집 화면 ──▶ /api/v1/document-themes (CRUD, 미리보기)
                                   │
                         document_theme (JSON 값 + 로고)
                                   ▲ theme_id
                         document_generation_type
                                   │
[실행] 생성 노드 → LLM → HTML → HtmlSanitizePolicy.clean
                                   │
                         ThemeRenderer (순수: 테마 → CSS / 기준 docx)
                     ┌─────────────┴─────────────┐
                PDF: <head>에 CSS + 폰트 임베드   Word: options.base_docx
                     └─────────────┬─────────────┘
                     agent_mcp html_to_pdf / html_to_docx
```

---

## 8. 규칙 사전 확인

### 8.1 기존 규칙

- [x] `CLAUDE.md` 3종(루트·idt·idt_front) 코딩 규칙
- [x] `idt/docs/rules/` 세부 규칙
- [x] 프론트: 컴포넌트 파일에서 런타임 상수 export 금지, `as const`는 `src/types/*.ts` (메모리 규칙)
- [x] 프론트: `authApiClient` 오류는 `ApiError` (메모리 규칙)
- [x] 루트 4-1: 백엔드 스키마 변경 시 프론트 타입 동기화(`/api-contract-sync`)

### 8.2 이번에 정할 것

| 항목 | 현재 | 정할 내용 | 우선순위 |
|------|------|-----------|:--------:|
| 테마 JSON 스키마 버전 | 없음 | `schema_version` 필드로 이후 항목 추가에 대비 | High |
| 허용 글꼴 목록 위치 | 없음 | 도메인 정책 상수(PDF 폰트 파일·Word 이름 매핑) | High |
| MCP 옵션 이름 | `options` dict만 존재 | `base_docx`(base64) 이름 확정 | Medium |

### 8.3 환경 변수

| 변수 | 용도 | 범위 | 신규 |
|------|------|------|:----:|
| `DOCUMENT_THEME_LOGO_MAX_KB` | 로고 업로드 상한(기본 200) | 서버 | ☐ |
| `DOCUMENT_FONT_DIR` | 테마 글꼴 폰트 파일 위치(기존 값 재사용) | 서버 | 기존 |

---

## 9. 다음 단계

1. ~~Design 전 스파이크~~ 완료(§1.4)
2. `/pdca design document-theme`: 설계안 3가지 비교, D4·D8 확정, 모듈 분할(Session Guide)
3. Do 단계에서 agent_mcp worktree 생성

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-11-27 | 초안 (Checkpoint 질문 4건 반영: D1·D3·D9, 테마 항목 4종) | 배상규 |
| 0.2 | 2026-11-27 | 스파이크 결과 반영(§1.4): Word 전 항목 가능, MCP 일반 규칙 3개, D4 idt 생성, 위험 1번 해소, PDF 글꼴 선택지 | 배상규 |
