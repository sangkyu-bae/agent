# document-theme Gap 분석 (gap-detector)

> **요약**: Design v0.2 ↔ 구현(idt · idt_front · mcp-doc-convert-server) 정적 대조. Structural 97 · Functional 92 · Contract 97, 가중 Overall **89.5%** (정적 분석 공식, 런타임 미실행).
>
> **대상 문서**: `docs/01-plan/features/document-theme.plan.md`, `docs/02-design/features/document-theme.design.md`
> **구현 위치**: worktree `wt/document-theme`(idt, idt_front), `wt/mcp-doc-theme`(mcp-doc-convert-server)
> **분석일**: 2026-11-29
> **방법**: 코드·테스트 읽기만 함(실행 없음). Design §12.1에 기록된 변경은 gap에서 제외하고 §6에 따로 적음.

---

## 1. 점수

| 축 | 점수 | 근거 |
|----|:---:|------|
| Structural Match | **97** | §11.1 파일·§4.1 엔드포인트 6개·§5.3 컴포넌트 5개 모두 존재. `utils/agentDetailMapping.ts`는 직접 수정 없이 `utils/documentGenerator.ts`의 `draftFromGenerationTypeInfo`로 처리(기능 동일). `application/document_theme/viewer.py`는 설계에 없던 보조 파일(D18 반영). |
| Functional Depth | **92** | FR-01~FR-12 모두 실제 로직으로 구현, TODO·플레이스홀더 없음(라우터 `NotImplementedError`는 DI 플레이스홀더이며 main.py:7068-7073에서 전부 override). 감점: 모달 포커스 refetch 미구현(§5.2), 부서 FK SET NULL 시 로드 오류 가능성, E2E 실측 미실행. |
| API Contract | **97** | `theme_id`·`theme_name`·`theme_available`, `logo_data_url` 3상태, 목록 응답 `{themes,total,page,size}`, preview `application/pdf` 모두 Design ↔ 라우터/스키마 ↔ 프론트 types·service 일치. 감점: Pydantic `name max_length=200` vs 정책 100, 미리보기 blob 응답의 오류 detail 전달 확인 필요. |
| Intent Match | 80 | 코드상 SC-1~SC-5 모두 대응 구현 있음. SC-3·SC-4는 테스트로 확인, SC-1·SC-2는 단위 테스트(CSS·docx 구조)로만 확인, SC-5(실브라우저)는 module-6 미실행. |
| Behavioral Completeness | 88 | §6.1 오류 표 13행 중 12행 구현·테스트. 부서 삭제 후 로드 오류 경로 미처리. |
| UX Fidelity | 88 | §5.4 점검표 14항목 중 12항목 충족, 1항목 미구현(포커스 refetch는 §5.2), 1항목 확인 안 함. |
| **Overall (정적, v2.1.1)** | **89.5%** | 0.10×97 + 0.20×92 + 0.20×97 + 0.25×80 + 0.15×88 + 0.10×88 |

> Overall이 90%에 조금 못 미치는 주된 이유는 SC-1·2·5 실측(module-6)이 남아 있어서다. 코드 gap만 보면 Critical은 없다.

---

## 2. 구조 일치 (Structural)

### 2.1 Design §11.1 파일

| 파일 | 상태 |
|------|:---:|
| `idt/db/migration/V103__create_document_theme.sql`, `V104__add_theme_id_to_document_generation_type.sql` | ✅ (§3.3 DDL과 컬럼·인덱스·FK 일치) |
| `src/domain/document_theme/{__init__,schemas,policies,fonts,css_policy,preview_sample,interfaces,exceptions}.py` | ✅ |
| `src/domain/document_generator/schemas.py` theme_id | ✅ :35 |
| `src/application/document_theme/` create·update·delete·get·list·preview UseCase, `access_checker.py`, `schemas.py` | ✅ (+ `viewer.py`) |
| `src/application/agent_builder/schemas.py` Request/Info theme 필드 | ✅ :53-54, :254-258 |
| `document_generation_type_binding.py` | ✅ :39, :78, :82-105, :127 |
| `create/update/get_agent_use_case.py` | ✅ create :237-240, update :575-578, get :216-225 |
| `workflow_compiler.py` 노드 테마 조회 | ✅ :2301, :2315, :2342-2362 |
| `infrastructure/persistence/models/document_theme/models.py` | ✅ (departments FK는 DDL에만 — §12.1) |
| `infrastructure/document_generator/{models,generation_type_repository}.py` | ✅ models :44, repo :155, :179 |
| `infrastructure/document_theme/{document_theme_repository,docx_theme_builder,theme_applier}.py` | ✅ |
| `infrastructure/document_generator/generator.py` | ✅ :54-60, :76, :86-100 |
| `infrastructure/document_extractor/document_conversion_adapter.py` | ✅ :78-110, :129-141, :196-203 |
| `infrastructure/document_font/html_font_embedder.py` extra_text | ✅ :49-57, :96 |
| `api/routes/document_theme_router.py`, `api/main.py` DI·등록 | ✅ main.py :3281, :3287, :3389, :3459-3469, :6090-6197, :7067-7073, :7362 |
| `src/config.py` `document_theme_logo_max_kb` | ✅ :290 |
| `pyproject.toml` python-docx | ✅ :78 |
| MCP `converters/html_docx.py`, `config.py`, `server.py` docstring, `tests/converters/test_html_docx_theme.py` | ✅ config :24-25, server :117-120, converters/__init__ :16 |
| 프론트 `types/documentTheme.ts`, `types/documentGenerator.ts`, `constants/api.ts`, `services/documentThemeService.ts`, `hooks/useDocumentThemes.ts`, `pages/DocumentThemesPage/index.tsx`, `components/document-theme/*`, `DocumentGeneratorConfigModal.tsx`, `utils/documentGenerator.ts`, `App.tsx`, MSW 핸들러 | ✅ api.ts :274-276, App.tsx :30, :94, queryKeys :471-476, `__tests__/mocks/documentThemeMocks.ts` |
| `utils/agentDetailMapping.ts` (themeId) | ⚠️ 직접 수정 없음 — :82-83에서 `draftFromGenerationTypeInfo` 경유로 동일 효과 |

### 2.2 Design §4.1 엔드포인트

| 메서드 | 경로 | 라우터 | 프론트 |
|--------|------|:---:|:---:|
| POST | `/api/v1/document-themes` | ✅ :76 (201) | ✅ createTheme |
| GET | `/api/v1/document-themes?scope&search&page&size` | ✅ :116 | ✅ getThemes (기본 scope=mine, size=50) |
| GET | `/api/v1/document-themes/{id}` | ✅ :133 | ✅ getTheme |
| PUT | `/api/v1/document-themes/{id}` | ✅ :147 | ✅ updateTheme |
| DELETE | `/api/v1/document-themes/{id}` | ✅ :166 (204) | ✅ deleteTheme |
| POST | `/api/v1/document-themes/preview` | ✅ :89 (application/pdf, inline) | ✅ previewTheme (blob, 120s) |

### 2.3 Design §5.3 컴포넌트

`DocumentThemesPage`, `ThemeList`, `ThemeEditorForm`, `ThemePreviewPane` 모두 존재. 테마 선택은 §12.1대로 `DocumentThemeSelect`를 모달에 배치(DocumentGeneratorConfigModal.tsx:44-58).

---

## 3. 기능 깊이 (Functional)

### 3.1 FR 충족표

| FR | 내용 | 상태 | 근거 (파일:줄) |
|----|------|:---:|------|
| FR-01 | CRUD·소프트 삭제, 소유자만 수정 | ✅ | create_document_theme_use_case.py:37-70, update_…:53-61, delete_…:31-40, get_…:32-40, router :76-179, repository soft_delete :141-147 |
| FR-02 | 공개 범위·열람 규칙(스킬과 동일) | ✅ | policies.py:185-207, document_theme_repository.py:127-139, viewer.py:9-19 (D18 부서 저장소 조회) |
| FR-03 | 값 범위 검증 | ✅ | policies.py:37-111 (글꼴 허용 목록, `#RRGGBB`, 8~14/1.0~2.5/10~32/5~50, 60자, 제어 문자 거부, bool 엄격) |
| FR-04 | 로고 PNG/JPEG·200KB·좌/우 배치 | ✅ | policies.py:143-172 (MIME+매직 바이트), config.py:290, css_policy.py:103-110, docx_theme_builder.py:139-154, 프론트 utils/documentTheme.ts:59-77 |
| FR-05 | 문서 유형 theme_id 연결·해제, 열람 가능 테마만 | ✅ | binding.py:78, :82-105, :127, create_agent_use_case.py:237-240, update_agent_use_case.py:575-578, access_checker.py:36-49, V104 |
| FR-06 | PDF: `<head>`에 CSS + 폰트 임베드 공존 | ✅ | theme_applier.py:64-77, css_policy.py:52-83, adapter :78-110, :129-141, html_font_embedder.py:49-57, :96 |
| FR-07 | Word: base_docx, MCP 일반 규칙 | ✅ | theme_applier.py:79-89, docx_theme_builder.py:39-200, MCP html_docx.py:35-102 |
| FR-08 | 테마 없음 = 기존 결과 | ✅ | generator.py:97-100 (기존 호출 그대로), theme_applier.py:36-37, adapter 기본값 :85-87, MCP M1 |
| FR-09 | 삭제·권한 상실 시 폴백 + 경고 | ✅ | workflow_compiler.py:2342-2362, theme_applier.py:46-54 |
| FR-10 | 견본 미리보기 API | ✅ | preview_document_theme_use_case.py:40-72, preview_sample.py:17-27, router :89-113 |
| FR-11 | 프론트 목록·편집·로고·미리보기·모달 선택 | ✅ | DocumentThemesPage/index.tsx, ThemeEditorForm.tsx, ThemePreviewPane.tsx, DocumentThemeSelect.tsx |
| FR-12 | sanitize 이후에만 테마 CSS | ✅ | generator.py:83-90 |

플레이스홀더 탐지: TODO·`console.log`·고정 스켈레톤 없음. 라우터의 `raise NotImplementedError` 6개는 DI 플레이스홀더이고 main.py:7068-7073에서 모두 override됨(test_document_theme_di_wiring.py `test_placeholders_are_overridden_in_app`).

### 3.2 §5.4 화면 점검표

| 항목 | 상태 | 근거 |
|------|:---:|------|
| 범위 탭 내 테마/사용 가능 | ✅ | DocumentThemesPage/index.tsx:30-33, :138-145 |
| 목록: 이름·공개 범위 배지·사용 수 | ✅ | ThemeList.tsx:48-59 |
| 새 테마 = `ThemeSpec.default()` 초기값 | ✅ | types/documentTheme.ts:72-91 (백엔드 schemas.py:62-82와 값 동일) |
| 입력 전 항목(글꼴 2종, 크기, 줄 간격, 제목 1~3, 색 4개 색 선택+hex, 용지, 방향, 여백 4, 머리글, 로고·위치, 바닥글, 쪽 번호) | ✅ | ThemeEditorForm.tsx:220-401 |
| 범위 밖 값 → 저장 비활성 + 항목별 오류 | ✅ | ThemeEditorForm.tsx:115-118, :161; utils/documentTheme.ts:16-55 |
| 로고 200KB 초과·형식 오류 → 오류, 업로드 거부 | ✅ | ThemeEditorForm.tsx:141-153, :359 |
| 미리보기 → 로딩 → PDF, 실패 시 오류 | ✅ | ThemePreviewPane.tsx:12-34 |
| 비소유자 읽기 전용 + 저장·삭제 숨김 | ✅ | index.tsx:163-164, ThemeEditorForm.tsx:439-448 (admin은 정책상 삭제 가능) |
| 삭제 확인에 사용 수 | ✅ | ThemeEditorForm.tsx:410-426 (§12.1 alertdialog) |
| Word 글꼴 안내 | ✅ | ThemeEditorForm.tsx:272, DocumentThemeSelect.tsx:67-69 |
| 모달: "테마 없음" + 사용 가능 테마 | ✅ | DocumentThemeSelect.tsx:25, :52-55 |
| 모달: "테마 관리" 새 탭 링크 | ✅ | DocumentThemeSelect.tsx:36-44 |
| 모달: theme_available=false 경고 | ✅ | DocumentThemeSelect.tsx:62-66 |
| `PDF_KOREAN_FONT_WARNING` 유지 여부 | ➖ | 이번 분석에서 확인 안 함(설계상 별도 결정, 기본 유지) |
| (§5.2-3) 모달 복귀 시 포커스 refetch | ❌ | G-3 참고 |

### 3.3 §7 보안

| 항목 | 상태 | 근거 |
|------|:---:|------|
| CSS 주입 방지 (`\` `"` `<` `>` `'` 이스케이프, 제어 문자 제거) | ✅ | css_policy.py:18, :26-37; 정책 단계에서 제어 문자 자체를 거부(policies.py:110-111) |
| `</style>` 탈출 방지 테스트 | ✅ | test_css_policy.py:84-108 |
| 색 정규식·글꼴 레지스트리 키·숫자 범위 | ✅ | policies.py:26, :55-56, :72-76. 숫자 출력은 `:g`(css_policy.py:21-22)로 Design의 `.2f`와 다름 → G-7 |
| 로고 MIME + 매직 바이트 + 상한 | ✅ | policies.py:146-168. 로고는 항상 바이트에서 data URL을 다시 만들어 CSS `url()`에 넣음(theme_applier.py:66-70) — 원본 문자열 직접 삽입 없음 |
| 권한(열람/수정/삭제/연결) | ✅ | policies.py:185-207, update/delete 403·404 분리, access_checker.py |
| MCP base_docx zip 매직 + 2MB | ✅ | html_docx.py:63-78, config.py:25 |
| sanitize 이후 테마 CSS | ✅ | generator.py:83-90 |

---

## 4. API 계약 (3자 대조)

| 항목 | Design §4 | 백엔드 | 프론트 | 결과 |
|------|-----------|--------|--------|:---:|
| `DocumentGenerationTypeRequest.theme_id` | `str \| None = None` | agent_builder/schemas.py:53-54 | types/documentGenerator.ts:18, utils/documentGenerator.ts:27 (`themeId ?? null`) | PASS |
| `DocumentGenerationTypeInfo.theme_id/theme_name/theme_available` | 3필드 | schemas.py:256-258, get_agent_use_case.py:216-225 | types/documentGenerator.ts:23-26, utils/documentGenerator.ts:43-45 | PASS |
| 상세 응답 필드 | id…usage_count, created_at, updated_at | application/document_theme/schemas.py:41-54 | types/documentTheme.ts:116-130 | PASS |
| 목록 응답 | (형태 미명시) | schemas.py:57-75 `{themes,total,page,size}` | types/documentTheme.ts:132-151 | PASS |
| 생성 응답 | `{id,name,visibility,created_at}` | `DocumentThemeDetail` 전체 | DocumentThemeDetail | 기록된 변경(§12.1) |
| `logo_data_url` 3상태(PUT) | 키 없음 유지 / null 삭제 / 값 교체 | schemas.py:36-38, update_…:76-82 | index.tsx:105-109 (바꾼 경우만 키 포함), types :169-170 | PASS |
| preview 요청/응답 | `{spec, logo_data_url}` → application/pdf inline | router :61-63, :109-113 | service :56-62 (blob), types :182-185 | PASS |
| scope 쿼리 | mine \| accessible | router :118, list UC :35-36 | types :36, service 기본 mine | PASS |
| 오류 코드 | 422/404/403/503/502 | router :85-179 | ApiError 경유 | PASS (미리보기 blob 오류 문구는 G-9) |
| spec 키 | snake_case 동일 | ThemeSpec 필드 | ThemeSpec 인터페이스 :50-69 | PASS |

Contract Match Rate: 9/9 PASS (생성 응답은 기록된 변경).

---

## 5. Design §8 테스트 계획 대응

### 5.1 백엔드 #1~#23

| # | 대상 | 대응 테스트 | 상태 |
|---|------|------------|:---:|
| 1 | ThemeSpecPolicy | tests/domain/document_theme/test_policies.py `test_rejects_out_of_range`(23케이스), `test_boundaries_are_inclusive` | ✅ |
| 2 | from_dict | test_schemas.py `test_unknown_keys_are_ignored`, `test_missing_keys_fall_back_to_default`, `test_none_input_returns_default` | ✅ |
| 3 | CSS 결정적 | test_css_policy.py `test_deterministic` | ✅ |
| 4 | CSS 주입 | test_css_policy.py `TestEscape` | ✅ |
| 5 | inject 3분기 | test_css_policy.py `TestInject` 3건 | ✅ |
| 6 | margin box 생략 | `test_empty_texts_and_no_page_number_omit_boxes`, `test_no_logo_when_position_none_or_missing` | ✅ |
| 7 | DocxThemeBuilder 기본 spec | tests/infrastructure/document_theme/test_docx_theme_builder.py normal·headings·strong·theme_table·margins·header·footer | ✅ |
| 8 | docx 결정적 | `test_same_input_same_bytes` | ✅ |
| 9 | ThemeLogoPolicy | test_policies.py `TestThemeLogoPolicy` (GIF·MIME 위조·201KB) | ✅ |
| 10 | ThemeVisibilityPolicy | test_policies.py `TestThemeVisibilityPolicy` 5건 | ✅ |
| 11 | CRUD UseCase | tests/application/document_theme/test_document_theme_use_cases.py (로고 3상태·권한·소프트 삭제·usage) | ✅ |
| 12 | ThemeAccessChecker | test_access_checker.py `test_unusable` | ✅ |
| 13 | 에이전트 create/update | test_agent_document_theme_link.py TestCreate·TestUpdate | ✅ (라우터 레벨 400 응답은 기존 경로 의존, 별도 테스트 없음) |
| 14 | 에이전트 get 삭제 테마 | test_agent_document_theme_link.py `test_deleted_theme_marked_unavailable`, test_access_checker.py `test_deleted_keeps_name_unavailable` | ✅ |
| 15 | prepare theme None | test_theme_applier.py `test_no_theme_is_plain` | ✅ |
| 16 | prepare pdf+noto | `test_pdf_with_system_font_skips_embed` | ✅ |
| 17 | prepare docx | `test_docx_builds_base_and_options` | ✅ |
| 18 | generate theme 전달 | test_theme_conversion_args.py `test_theme_applied_via_applier`, `test_no_theme_keeps_legacy_call` | ✅ |
| 19 | to_document 인자 | `test_options_forwarded_to_mcp`, `test_embed_font_false_skips_embedder`, `test_extra_text_passed_to_embedder`, `test_defaults_unchanged` | ✅ |
| 20 | 임베더 extra_text | `test_extra_text_chars_are_subset` | ✅ |
| 21 | 생성 노드 삭제 테마 | test_workflow_compiler_docgen_theme.py `test_unavailable_theme_falls_back_with_warning`, `test_reader_error_falls_back` | ✅ |
| 22 | 미리보기 라우터 200/503/502 | test_document_theme_router.py `test_returns_pdf_inline`, `test_error_mapping` | ✅ |
| 23 | 회귀 | 정적 분석 범위 밖(실행 안 함) | ➖ |

추가로 있는 테스트: 저장소(test_document_theme_repository.py 12건), DI 배선(test_document_theme_di_wiring.py 8건), 미리보기 UseCase(test_preview_use_case.py 5건).

### 5.2 MCP M1~M8 (tests/converters/test_html_docx_theme.py)

| # | 테스트 | 상태 |
|---|--------|:---:|
| M1 | `test_without_options_behaves_as_before` | ✅ |
| M2 | `test_base_docx_is_the_starting_document` | ✅ |
| M3 | `test_table_style_from_base_docx` | ✅ |
| M4 | `test_missing_table_style_falls_back_with_warning` | ✅ |
| M5 | `test_bold_runs_take_strong_style_with_base_docx`, `test_table_header_bold_is_left_to_table_style` | ✅ |
| M6 | M1에서 함께 확인(별도 테스트 없음) | ⚠️ 부분 |
| M7 | `test_invalid_base_docx_raises`(3케이스), `test_oversized_base_docx_raises` | ✅ |
| M8 | `test_pandoc_ignores_base_docx_with_warning` | ⚠️ pypandoc 미설치 환경은 skip |

### 5.3 프론트 F1~F10

| # | 테스트 | 상태 |
|---|--------|:---:|
| F1~F7 | pages/DocumentThemesPage/index.test.tsx F1~F7 | ✅ |
| F8 | DocumentThemeSelect.test.tsx `사용 가능한 테마를 고르면 id를 알린다` + utils/documentGenerator.test.ts `선택한 테마 id를 요청에 싣는다` | ⚠️ 부분 (모달→에이전트 payload 통합 테스트는 없음) |
| F9 | DocumentThemeSelect.test.tsx `사용할 수 없는 연결 테마는 경고하고 선택지에 남긴다` | ✅ (편집 진입 경로가 아닌 컴포넌트 단위) |
| F10 | utils/documentGenerator.test.ts `detail의 테마 정보를 드래프트로 옮긴다` | ⚠️ 부분 (agentDetailMapping.test.ts에는 theme 케이스 없음) |

---

## 6. Gap 목록

### Critical
없음.

### Important

| ID | 내용 | 근거 | 권장 |
|----|------|------|------|
| G-1 | SC-1·SC-2·SC-5 실측(E2E, module-6) 미실행. PDF 글꼴·색·쪽 크기, Word styles.xml, 실브라우저 흐름은 단위 테스트로만 확인됨. | Design §8.5, §11.3 module-6 | module-6 진행 후 재분석 |
| G-2 | 부서 삭제 시 `ON DELETE SET NULL`로 `visibility=department, department_id=NULL` 행이 생기고, 조회 시 `DocumentTheme.__post_init__`이 ValueError → 소유자의 목록·상세가 500. 실행 경로는 workflow_compiler가 예외를 잡아 폴백. skill·agent 엔티티도 같은 구조(상속된 패턴). | V103__create_document_theme.sql:21-22, domain/document_theme/schemas.py:129-131, document_theme_repository.py:46-60 | 저장소 `_to_entity`에서 NULL 부서면 private로 보정하거나 FK 정책 재검토. 기존 skill/agent와 함께 결정 |
| G-3 | 빌더 모달 테마 드롭다운이 포커스 시 다시 불러오지 않음(Design §5.2-3). 전역 `refetchOnWindowFocus: false`, `staleTime` 60초이고 선택기에 override 없음 → 새 탭에서 만든 테마가 최대 1분 또는 모달 재진입 전까지 안 보임. | lib/queryClient.ts:6-9, DocumentThemeSelect.tsx:25 | 선택기 쿼리에 `refetchOnWindowFocus: true` 또는 `staleTime: 0` |

### Minor

| ID | 내용 | 근거 |
|----|------|------|
| G-4 | 생성·수정 시 `department_id`가 소유자 소속 부서인지 서버에서 확인하지 않음. 다른 부서로 공개 가능. | create_document_theme_use_case.py:41-43, update_document_theme_use_case.py:67-70 |
| G-5 | PUT에서 spec 일부만 보내면 빠진 키가 현재 값이 아니라 기본값으로 채워짐. 화면은 항상 전체 spec을 보내 실영향 없음(docstring에 기록). | update_document_theme_use_case.py:5, :71-75 |
| G-6 | 공개 범위를 department → private/public으로 바꿔도 `department_id`가 남음. 권한 판정에는 영향 없음. | domain/document_theme/schemas.py:159-160 |
| G-7 | CSS 숫자 출력이 `:g`로 Design §7의 `.2f`와 다름. 검증된 숫자만 들어가고 결정적이라 보안 영향 없음 → 문서 갱신 권장. | css_policy.py:21-22 |
| G-8 | 미리보기에서 applier 예외 시 테마 없는 견본 PDF를 조용히 돌려줌(fail-open). 사용자는 테마가 빠진 견본을 정상으로 볼 수 있음. | theme_applier.py:46-54, preview_document_theme_use_case.py:62 |
| G-9 | 미리보기 요청이 `responseType: 'blob'`이라 422/503/502의 `detail`이 ApiError 메시지로 풀리지 않을 수 있음(확인 필요). | documentThemeService.ts:56-62 |
| G-10 | Pydantic `name max_length=200`과 정책 100이 다름. 둘 다 422라 영향 미미. | application/document_theme/schemas.py:20, :29, policies.py:117 |
| G-11 | 목록 검색 LIKE에서 `%`·`_` 이스케이프 없음. 열람 범위 안이라 영향 미미. | document_theme_repository.py:107-113 |
| G-12 | 읽기 전용으로 남의 부서 공개 테마를 볼 때 부서 select가 열람자 부서 목록으로 채워져 실제 부서 이름이 안 보일 수 있음. | ThemeEditorForm.tsx:202-211 |
| G-13 | 테스트 공백: M6 단독 테스트 없음, M8은 pypandoc 미설치 시 skip, F8·F10은 단위 수준만. | §5.2·§5.3 표 |

---

## 7. 기록된 변경 (Design §12.1 — gap 아님, 코드 반영 확인)

| 항목 | 코드 확인 |
|------|----------|
| 생성 응답 = `DocumentThemeDetail` 전체 | router :76, create UC :70 |
| 로고 Pillow 크기 검사 제거 (MIME·매직·200KB만) | policies.py:143-168 |
| ORM에 departments FK 없음(DDL만) | models.py:3-4, :44-46 |
| Word 글꼴 `Malgun Gothic` | fonts.py:26, :33 |
| 열람 불가 테마 수정·삭제 404, 열람 가능 비소유자 403 | update UC :58-61, delete UC :36-39 |
| (module-3) Strong 규칙은 본문 단락만 | html_docx.py:92-102 |
| (module-3) table_style 단독 사용 허용 | html_docx.py:80-90, 테스트 `test_table_style_without_base_docx_uses_default_template_lookup` |
| (module-3) ThemeTable 단락 간격 after=0 line=240 | docx_theme_builder.py:120 |
| (module-4) 실행 조회 포트 `DocumentThemeReaderInterface` + `SessionScopedDocumentThemeReader` | interfaces.py:50-53, repository :169-188, main.py :3287 |
| (module-4) 테마 있을 때만 새 인자로 어댑터 호출 | generator.py:86-100 |
| (module-4) 쪽 번호 켜면 `0123456789/` 서브셋 추가 | css_policy.py:17, :40-49 |
| (module-4) PDF 띄어쓰기 검은 네모 기존 결함 | 테마와 무관한 기존 결함, **처리 방침 사용자 결정 대기** |
| (module-5) `DocumentThemeSelect`를 모달에 배치 | DocumentGeneratorConfigModal.tsx:44-58 |
| (module-5) `<input type="color">` + hex | ThemeEditorForm.tsx:279-295 |
| (module-5) 부서 공개 기본 부서 = `/me` 주 부서 | ThemeEditorForm.tsx:132-139, index.tsx:58 |
| (module-5) 삭제 확인 `role=alertdialog` | ThemeEditorForm.tsx:410-426 |
| (module-6) 이름 오류는 건드린 뒤에만 | ThemeEditorForm.tsx:112-113, :178 |
| (module-6) 미리보기는 spec 오류일 때만 비활성 | ThemeEditorForm.tsx:119-120, :434 |
| (module-6) 사용 0 삭제 문구 | ThemeEditorForm.tsx:413-415 |
| D17 연결된 테마 재저장은 권한 재검사 생략 | binding.py:99 |
| D19 변경 API `scope="function"` 세션 | main.py:6131-6164 |

---

## 8. Plan 성공 기준

| SC | 상태 | 근거 |
|----|:---:|------|
| SC-1 PDF 테마 값 일치 | ⚠️ 부분 | CSS 단위 테스트(test_css_policy.py, test_theme_applier.py), 실측 미실행 |
| SC-2 Word styles.xml·섹션·머리글 일치 | ⚠️ 부분 | test_docx_theme_builder.py, MCP M2~M5, 실측 미실행 |
| SC-3 테마 미지정 결과 불변 | ✅ | `test_no_theme_keeps_legacy_call`, `test_defaults_unchanged`, MCP M1 (전체 회귀는 실행 안 함) |
| SC-4 남의 private 조회·연결 불가 | ✅ | test_document_theme_use_cases.py `test_private_of_other_is_not_found`, test_access_checker.py `test_unusable` |
| SC-5 화면→실행 실브라우저 | ❌ 미실행 | module-6 대상 |

---

## 9. Runtime Verification Plan

### L1 API (curl, 로그인 토큰 필요)

| # | 테스트 | 기대 |
|---|--------|------|
| 1 | `GET /api/v1/document-themes?scope=mine` | 200, `.themes` 배열, `.total` |
| 2 | `POST /api/v1/document-themes` 기본 spec | 201, `.spec.schema_version=1`, `.can_edit=true` |
| 3 | `POST` spec `margin_mm.top=60` | 422, detail `margin_mm: …` |
| 4 | `POST` `logo_data_url` PNG 라벨 + JPEG 바이트 | 422 |
| 5 | 다른 사용자로 남의 private `GET /{id}` | 404 |
| 6 | 다른 사용자로 남의 public `PUT /{id}` | 403 |
| 7 | `POST /preview` 기본 spec | 200, `application/pdf` |
| 8 | 변환 도구 미설정 상태 `POST /preview` | 503 |
| 9 | 에이전트 저장 시 남의 private `theme_id` | 400 |
| 10 | 테마 삭제 후 에이전트 상세 | `document_generation_type.theme_available=false` |

### L2 UI (Playwright)

| # | 화면 | 동작 | 기대 |
|---|------|------|------|
| 1 | /document-themes | 새 테마 → 저장 | 목록에 추가, 선택됨 |
| 2 | /document-themes | 미리보기 | 견본 PDF 표시 |
| 3 | 빌더 모달 | 새 탭에서 테마 생성 후 복귀 | 드롭다운에 새 테마(G-3 확인) |
| 4 | 빌더 모달 | 테마 선택 → 에이전트 저장 | payload `document_generation_type.theme_id` |

### L3 E2E

| # | 시나리오 | 성공 기준 |
|---|----------|----------|
| 1 | 로고 포함 테마 생성 → PDF 유형 에이전트 연결·실행 | PDF 쪽 크기·여백·머리글/바닥글·쪽 번호·색 일치(SC-1) |
| 2 | 같은 에이전트 docx로 실행 | styles.xml Normal/Heading 1~3, 섹션, 머리글 로고(SC-2) |
| 3 | 테마 삭제 → 재실행 | 기본 모양 + `document theme unavailable` 경고 로그, 모달 경고(FR-09·F9) |

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 1.0 | 2026-11-29 | 최초 gap 분석 (정적) | gap-detector |
