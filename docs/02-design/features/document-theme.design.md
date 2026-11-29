# document-theme 설계 문서

> **요약**: 공유 테마 라이브러리(`document_theme`)를 만들고, 문서생성기 산출물(PDF/Word)에 서버가 테마를 입힌다. 설계안 C(실용 균형).
>
> **프로젝트**: sangplusbot (idt · idt_front · agent_mcp/mcp-doc-convert-server)
> **작성자**: 배상규
> **작성일**: 2026-11-27
> **상태**: Draft
> **Plan**: `docs/01-plan/features/document-theme.plan.md` (v0.2)
> **스파이크**: `docs/02-design/spikes/document-theme/` (spike.py, spike2.py, 결과 화면)

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 생성 문서가 항상 기본 모양으로 나와서 회사 문서로 바로 쓸 수 없다. 스킬·프롬프트로는 모양을 바꿀 수 없다(style 금지, Word는 CSS 미반영). |
| **WHO** | P2 KB 운영자/에이전트 소유자(테마 등록·연결), 문서생성기 결과물을 받는 최종 사용자 |
| **RISK** | Word 변환기(htmldocx)가 기준 docx 스타일을 기대만큼 따르지 않을 수 있다 → 스파이크로 해소. 남은 위험은 PDF 글꼴 제약, 폰트 임베더와 테마 CSS 충돌, idt·MCP 배포 순서. |
| **SUCCESS** | 같은 테마를 연결한 문서의 PDF·Word 둘 다에서 글꼴·제목 색·여백·머리글/바닥글·로고가 테마 값과 일치하고, 테마 미지정 문서 유형은 기존 결과와 같다. |
| **SCOPE** | ① 도메인·DB·저장소 ② CRUD·API·빌더 연결 ③ 변환 MCP `base_docx` ④ 렌더·실행 배선·미리보기 ⑤ 프론트 ⑥ E2E |

---

## 1. 개요

### 1.1 설계 목표

1. 모양은 저장된 테마 값이 정한다. LLM 프롬프트와 출력 규칙(`GENERATE_GUIDELINES`)은 바꾸지 않는다.
2. 같은 테마 + 같은 HTML이면 CSS와 기준 docx가 항상 같다(결정적 렌더).
3. 테마가 없는 문서 유형과 문서추출기·`pdf_export` 경로는 변경 전과 같은 결과를 낸다.
4. 변환 MCP는 테마를 모른다. "기준 docx에서 시작"하는 일반 규칙만 갖는다.

### 1.2 설계 원칙

- **스킬 라이브러리 구조를 따른다.** 소유자·공개 범위·소프트 삭제·권한 규칙(`SkillVisibilityPolicy`)이 이미 검증되어 있다. 도메인 격리 원칙에 따라 정책은 복사해서 `document_theme` 도메인에 둔다(skill_builder를 import하지 않음).
- **권한은 연결할 때 검사하고, 실행할 때는 `active` 여부만 본다.** 스킬 부착(`list_attached_skills`)과 같은 규칙이다. 실행 노드에 에이전트 소유자 정보가 없어도 된다.
- **사용자 입력은 CSS로 이어붙이지 않는다.** 구조화 값만 받고, 검증한 값을 서버 템플릿에 넣는다.
- **fail-open.** 테마를 불러오거나 적용하지 못하면 테마 없이 생성하고 경고 로그를 남긴다. 문서 생성 자체는 막지 않는다.

---

## 2. 아키텍처

### 2.0 설계안 비교 (Checkpoint 3: **C 선택**, 2026-11-27)

| | A. 최소 변경 | B. 클린 아키텍처 | **C. 실용 균형 (선택)** |
|---|---|---|---|
| 테마 CRUD | 라우터 + 저장소, 권한은 라우터 안 | 전 레이어 | 전 레이어 (스킬 패턴) |
| CSS 렌더 | 생성기 내부 | 렌더러 포트 | 도메인 순수 정책 `ThemeCssPolicy` |
| 기준 docx | 생성기 내부 | 렌더러 포트 | infrastructure `DocxThemeBuilder` |
| 생성기 연결 | 생성기가 저장소 직접 조회 | `ResolveThemeUseCase` + 범용 스타일 포트 | 노드가 조회 → `generate(theme=)`, 생성기는 `ThemeApplier`만 의존 |
| 판단 | 생성기 비대, 테스트 어려움 | 1차에 안 쓰는 추상화 | 필요한 만큼만 분리. 추출기에 적용할 때 `ThemeApplier`를 그대로 재사용 가능 |

### 2.1 구성도

```
idt_front
  /document-themes (DocumentThemesPage) ── useDocumentThemes ── documentThemeService
  DocumentGeneratorConfigModal ── 테마 선택(useDocumentThemes) + "테마 관리" 링크
          │ HTTP
idt (FastAPI)
  api/routes/document_theme_router.py ─────────────┐
  application/document_theme/*UseCase              │
    ├ domain/document_theme (entity, ThemeSpec,    │
    │   ThemeSpecPolicy, ThemeVisibilityPolicy,    │
    │   ThemeFontRegistry, ThemeCssPolicy)         │
    └ infrastructure/document_theme                │
        ├ document_theme_repository.py             │
        ├ docx_theme_builder.py (python-docx)      │
        └ theme_applier.py ◀───────────────────────┤ (미리보기)
  application/agent_builder                        │
    ├ document_generation_type_binding (theme_id)  │
    ├ create/update use case → ThemeAccessChecker  │
    └ workflow_compiler 생성 노드 → theme 조회     │
  infrastructure/document_generator/generator ─────┘ ThemeApplier.prepare()
  infrastructure/document_extractor/document_conversion_adapter (options·embed 인자)
          │ MCP
agent_mcp/mcp-doc-convert-server
  html_to_pdf  (변경 없음)
  html_to_docx → HtmlDocxConverter: options.base_docx / table_style / bold→Strong
```

### 2.2 데이터 흐름 (실행 시)

```
생성 노드
  gen_type = type_repo.find_by_id(type_id)
  theme = theme_repo.find_by_id(gen_type.theme_id) if gen_type.theme_id   # active 아니면 None + 경고
  generator.generate(..., theme=theme)
      draft = LLM → HTML
      html = HtmlSanitizePolicy.clean(draft.html)
      prepared = theme_applier.prepare(html, output_format, theme)        # theme None이면 원본 그대로
        ├ pdf : html = ThemeCssPolicy.inject(html, spec, logo_data_url)
        │       embed_font = registry[spec.font].embed
        │       font_extra_text = header.text + footer.text
        └ docx: options = {"base_docx": b64(DocxThemeBuilder.build(spec, logo)),
                           "table_style": "ThemeTable"}
      bytes = adapter.to_document(prepared.html, fmt, tool, req,
                                  options=prepared.options,
                                  embed_font=prepared.embed_font,
                                  font_extra_text=prepared.font_extra_text)
```

### 2.3 의존성

| 구성 | 의존 | 비고 |
|------|------|------|
| `python-docx>=1.1` | idt (신규) | `DocxThemeBuilder`. 순수 파이썬, lxml 기반. `uv add python-docx` |
| `htmldocx`, `python-docx` | agent_mcp (기존) | 변경 없음 |
| WeasyPrint 69 | agent_mcp (기존) | `@page` margin box, `counter(pages)` 사용 |
| `PdfPreviewView` | idt_front (기존) | 미리보기 재사용 (`components/chat/PdfPreviewView.tsx`) |

---

## 3. 데이터 모델

### 3.1 엔티티

```python
# domain/document_theme/schemas.py
class ThemeVisibility(str, Enum): PRIVATE="private"; DEPARTMENT="department"; PUBLIC="public"

@dataclass(frozen=True)
class HeadingSpec:  size_pt: float; bold: bool

@dataclass(frozen=True)
class ThemeSpec:                       # spec JSON (schema_version=1)
    schema_version: int                # 1
    font: str                          # ThemeFontRegistry 키: "pretendard" | "noto_sans_kr"
    body_size_pt: float                # 8 ~ 14
    line_height: float                 # 1.0 ~ 2.5
    h1: HeadingSpec; h2: HeadingSpec; h3: HeadingSpec   # size 10 ~ 32
    color_heading: str                 # "#RRGGBB"
    color_accent: str
    table_header_bg: str
    table_header_fg: str
    page_size: str                     # "A4" | "LETTER"
    orientation: str                   # "portrait" | "landscape"
    margin_mm: MarginSpec              # top/bottom/left/right 5 ~ 50
    header_text: str                   # ≤ 60자, 빈 값 허용
    logo_position: str                 # "left" | "right" | "none"
    footer_text: str                   # ≤ 60자
    page_number: bool

    @classmethod
    def default(cls) -> "ThemeSpec": ...   # 화면 초기값 겸 테스트 기준

@dataclass
class DocumentTheme:
    id: str; user_id: str; name: str; description: str
    spec: ThemeSpec
    logo: bytes | None; logo_mime: str | None      # image/png | image/jpeg
    visibility: ThemeVisibility; department_id: str | None
    status: str                                    # active | deleted
    created_at: datetime; updated_at: datetime
    # __post_init__: department 공개면 department_id 필수 (SkillDefinition 동형)
    # apply_update(...), soft_delete()
```

`ThemeSpec`은 저장 시 `asdict` → JSON, 조회 시 `ThemeSpec.from_dict()`로 복원한다. 복원 시 알 수 없는 키는 무시하고, 없는 키는 `default()` 값으로 채운다(이후 항목 추가 대비).

### 3.2 관계

```
document_theme (1) ──< (N) document_generation_type.theme_id   (소프트 참조, FK 없음)
departments (1) ──< (N) document_theme.department_id            (FK, ON DELETE SET NULL)
```

`theme_id`에 FK를 두지 않는 이유: 테마는 소프트 삭제가 기본이고, 실행 시점에 `status`로 판정한다(D7). 위키 `erd-agent.md`의 "user_id 문자열 소프트 참조" 관례와도 맞는다.

### 3.3 DB 스키마

`V103__create_document_theme.sql`

```sql
-- document-theme Design §3.3: 문서 테마 공유 라이브러리.
-- 소유/visibility 구조는 skill_definition(V033) 차용. 로고는 200KB 상한(애플리케이션 검증).
-- ⚠️ FK 콜레이션(errno 3780): departments는 create_all 생성 → 테이블 레벨 COLLATE 미지정으로 상속.
CREATE TABLE document_theme (
    id            VARCHAR(36)  PRIMARY KEY,
    user_id       VARCHAR(100) NOT NULL,
    name          VARCHAR(100) NOT NULL,
    description   VARCHAR(500) NOT NULL DEFAULT '',
    spec          JSON         NOT NULL COMMENT 'ThemeSpec (schema_version 포함)',
    logo          MEDIUMBLOB   NULL     COMMENT '로고 원본 (PNG/JPEG)',
    logo_mime     VARCHAR(20)  NULL,
    visibility    ENUM('private','department','public') NOT NULL DEFAULT 'private',
    department_id VARCHAR(36)  NULL,
    status        VARCHAR(20)  NOT NULL DEFAULT 'active' COMMENT 'active|deleted',
    created_at    DATETIME     NOT NULL,
    updated_at    DATETIME     NOT NULL,
    CONSTRAINT fk_document_theme_dept FOREIGN KEY (department_id)
        REFERENCES departments(id) ON DELETE SET NULL,
    INDEX ix_document_theme_user (user_id),
    INDEX ix_document_theme_vis (visibility),
    INDEX ix_document_theme_dept_vis (department_id, visibility),
    INDEX ix_document_theme_status (status)
) ENGINE=InnoDB;
```

`V104__add_theme_id_to_document_generation_type.sql`

```sql
-- document-theme Design §3.3: 문서 유형 → 테마 소프트 참조 (NULL = 테마 없음, 기존 동작).
ALTER TABLE document_generation_type
    ADD COLUMN theme_id VARCHAR(36) NULL COMMENT 'document_theme.id (소프트 참조)' AFTER output_format,
    ADD INDEX ix_document_generation_type_theme (theme_id);
```

> 마이그레이션 번호: master 최신 V101, 진행 중인 `market-index-ytd-chart`가 V102. 머지 직전에 master 기준으로 다시 확인한다. 로컬 DB 적용 후에는 메모리에 "재적용 금지"를 기록한다.

### 3.4 글꼴 레지스트리

```python
# domain/document_theme/fonts.py
@dataclass(frozen=True)
class ThemeFont:
    key: str; label: str
    pdf_family: str      # CSS font-family
    embed: bool          # True면 idt HtmlFontEmbedder가 서브셋 임베드
    docx_family: str     # Word styles.xml rFonts (4종 동일 지정)

THEME_FONTS = {
  "pretendard":   ThemeFont("pretendard", "Pretendard", "Pretendard", True, "맑은 고딕"),
  "noto_sans_kr": ThemeFont("noto_sans_kr", "Noto Sans KR", "Noto Sans CJK KR", False, "맑은 고딕"),
}
```

- PDF: Pretendard는 idt가 임베드(`resources/fonts`, OFL), Noto Sans CJK KR은 변환 컨테이너 시스템 글꼴(스파이크 §1.4 확인).
- Word: 받는 PC에 있어야 하므로 1차는 두 글꼴 모두 `맑은 고딕`으로 매핑한다. 화면에 "Word는 맑은 고딕으로 저장됩니다"라고 안내한다.
- 글꼴 추가는 이 레지스트리 + 폰트 파일 추가로 한다.

---

## 4. API 명세

### 4.1 엔드포인트

| 메서드 | 경로 | 설명 | 인증 |
|--------|------|------|------|
| POST | `/api/v1/document-themes` | 생성 | 로그인 |
| GET | `/api/v1/document-themes?scope=mine\|accessible&search=&page=1&size=50` | 목록 (로고 제외) | 로그인 |
| GET | `/api/v1/document-themes/{id}` | 상세 (로고 data URL, 사용 수, 권한 플래그) | 로그인 + 열람 권한 |
| PUT | `/api/v1/document-themes/{id}` | 수정 (부분 수정) | 소유자 |
| DELETE | `/api/v1/document-themes/{id}` | 소프트 삭제 | 소유자 또는 admin |
| POST | `/api/v1/document-themes/preview` | 저장 전 값으로 견본 PDF 생성 → `application/pdf` | 로그인 |

목록은 GET + 쿼리로 한다. 위키 `router-map.md`에 "skills/list=POST 함정"이 기록되어 있어 같은 혼동을 만들지 않는다.

에이전트 API 변경(기존 엔드포인트):
- `DocumentGenerationTypeRequest`에 `theme_id: str | None = None` 추가
- `DocumentGenerationTypeInfo`에 `theme_id: str | None`, `theme_name: str | None`, `theme_available: bool` 추가. 연결된 테마가 삭제됐거나 열람 권한이 없으면 `theme_available=false`로 화면에 경고를 띄운다.

### 4.2 상세

#### `POST /api/v1/document-themes`

```json
{
  "name": "여신 보고서 기본",
  "description": "여신심사부 보고서 공통 모양",
  "spec": { "schema_version": 1, "font": "pretendard", "body_size_pt": 10.5, "line_height": 1.6,
            "h1": {"size_pt": 20, "bold": true}, "h2": {"size_pt": 14, "bold": true}, "h3": {"size_pt": 12, "bold": true},
            "color_heading": "#1F3864", "color_accent": "#C00000",
            "table_header_bg": "#D9E2F3", "table_header_fg": "#1F3864",
            "page_size": "A4", "orientation": "portrait",
            "margin_mm": {"top": 25, "bottom": 25, "left": 20, "right": 20},
            "header_text": "대외비", "logo_position": "left",
            "footer_text": "상상인플러스저축은행", "page_number": true },
  "logo_data_url": "data:image/png;base64,....",   // 선택. null이면 로고 없음
  "visibility": "department",
  "department_id": "dept-uuid"
}
```

응답 201: `{ "id", "name", "visibility", "created_at" }`

- 로고는 JSON 안의 data URL로 받는다(multipart를 쓰지 않음 — 프론트 MSW `formData()` 함정 회피, 200KB라 크기 부담 작음).
- 검증 실패 → 422 (`detail`에 항목명과 사유).

#### `GET /api/v1/document-themes/{id}`

```json
{ "id": "...", "name": "...", "description": "...", "spec": { ... },
  "logo_data_url": "data:image/png;base64,..." | null,
  "visibility": "department", "department_id": "...",
  "owner_user_id": "12", "can_edit": true, "can_delete": true,
  "usage_count": 3,                       // 이 테마를 참조하는 active 문서 유형 수
  "created_at": "...", "updated_at": "..." }
```

#### `PUT /api/v1/document-themes/{id}`

생성과 같은 필드, 전부 선택. 로고는 `logo_data_url` 키가 **없으면 유지**, `null`이면 삭제, 값이면 교체한다(세 상태를 구분하기 위해 Pydantic `model_fields_set` 사용).

#### `DELETE /api/v1/document-themes/{id}` → 204

소프트 삭제. 참조 중인 문서 유형은 그대로 두고 실행 시 테마 없이 생성한다(D7). 화면은 삭제 전에 `usage_count`로 확인 문구를 띄운다.

#### `POST /api/v1/document-themes/preview`

요청: `{ "spec": {...}, "logo_data_url": "..." | null }` → 응답: `application/pdf` (Content-Disposition inline).
고정 견본 HTML(`ThemePreviewSample.HTML`: 제목, 섹션 3개, 강조, 목록, 표 6행, 2쪽 분량)에 `ThemeApplier`를 적용해 변환한다. 변환 도구는 `settings.document_generator_html_to_doc_tool_id` 폴백 체인을 그대로 쓴다. 미구성 시 503.

---

## 5. UI/UX

### 5.1 화면 배치 — `/document-themes`

```
┌──────────────────────────────────────────────────────────────────────┐
│ 문서 테마                                   [내 테마 | 사용 가능] [+ 새 테마] │
├──────────────────┬───────────────────────────────────────────────────┤
│ 테마 목록         │ 이름 [            ]  공개 범위 [비공개 ▾]            │
│ ▸ 여신 보고서 기본 │ ── 글꼴 ──  글꼴[Pretendard ▾] 본문 [10.5]pt 줄간격[1.6] │
│   (부서·사용 3)   │            제목1 [20] 제목2 [14] 제목3 [12]          │
│ ▸ 대외 공문       │ ── 색 ──   제목 ■#1F3864  강조 ■#C00000              │
│                  │            표 머리 배경 ■  표 머리 글자 ■            │
│                  │ ── 용지 ── [A4 ▾] [세로 ▾] 여백 상25 하25 좌20 우20    │
│                  │ ── 머리글·바닥글 ── 머리글 [대외비] 로고[파일][왼쪽▾]  │
│                  │                    바닥글 [....] ☑ 쪽 번호            │
│                  │ ⓘ Word 파일은 맑은 고딕으로 저장됩니다.               │
│                  │ [미리보기]                      [삭제]   [저장]        │
│                  ├───────────────────────────────────────────────────┤
│                  │ PdfPreviewView (견본 PDF)                           │
└──────────────────┴───────────────────────────────────────────────────┘
```

모바일 폭에서는 목록 → 편집 → 미리보기를 세로로 쌓는다.

### 5.2 사용자 흐름

1. 빌더 → 문서생성기 설정 모달 → "테마 관리" 링크(새 탭) → `/document-themes`
2. 새 테마 → 값 입력 → 미리보기(견본 PDF) → 저장
3. 빌더 모달로 돌아와 테마 드롭다운 새로고침(포커스 시 refetch) → 선택 → 에이전트 저장
4. 에이전트 실행 → 테마가 입혀진 PDF/Word 수신

### 5.3 컴포넌트

| 컴포넌트 | 위치 | 역할 |
|----------|------|------|
| `DocumentThemesPage` | `pages/DocumentThemesPage/index.tsx` | 목록·편집·미리보기 배치, 범위 탭 |
| `ThemeList` | `components/document-theme/ThemeList.tsx` | 목록, 선택, 사용 수·공개 범위 배지 |
| `ThemeEditorForm` | `components/document-theme/ThemeEditorForm.tsx` | 항목 입력, 클라이언트 검증(범위·색 형식), 로고 업로드(200KB·PNG/JPEG) |
| `ThemePreviewPane` | `components/document-theme/ThemePreviewPane.tsx` | 미리보기 mutation → `PdfPreviewView` |
| `DocumentGeneratorConfigModal` (수정) | `components/agent-builder/` | 테마 선택 드롭다운 + "테마 관리" 링크 + 사용 불가 경고 |

### 5.4 화면 점검표

#### DocumentThemesPage
- [ ] 범위 탭: 내 테마 / 사용 가능
- [ ] 목록 항목: 이름, 공개 범위 배지, 사용 수
- [ ] 새 테마 버튼 → `ThemeSpec.default()`와 같은 초기값
- [ ] 입력: 글꼴(2종), 본문 크기, 줄 간격, 제목 1~3 크기, 색 4개(색 선택 + hex 입력), 용지, 방향, 여백 4개, 머리글 문구, 로고 파일·위치, 바닥글 문구, 쪽 번호
- [ ] 범위 밖 값 → 저장 버튼 비활성 + 항목별 오류 문구
- [ ] 로고 200KB 초과·형식 오류 → 오류 문구, 업로드 거부
- [ ] 미리보기 버튼 → 로딩 표시 → 견본 PDF 표시, 실패 시 오류 문구
- [ ] 소유자가 아니면 입력 비활성(읽기 전용) + 저장·삭제 숨김
- [ ] 삭제 → 확인 문구에 사용 수 표시
- [ ] Word 글꼴 안내 문구

#### DocumentGeneratorConfigModal
- [ ] 테마 드롭다운: "테마 없음" + 사용 가능 테마
- [ ] "테마 관리" 링크(새 탭)
- [ ] 연결된 테마가 `theme_available=false`면 경고 문구("테마를 사용할 수 없어 기본 모양으로 생성됩니다")
- [ ] 기존 PDF 한글 경고(`PDF_KOREAN_FONT_WARNING`)는 폰트 임베드로 이미 해결됨 → 이번에 문구 제거 여부 확인(별도 결정, 기본은 유지)

---

## 6. 오류 처리

### 6.1 오류 정의

| 상황 | 계층 | 처리 |
|------|------|------|
| spec 값 범위·형식 위반 | `ThemeSpecPolicy` → `InvalidThemeSpecError(ValueError)` | 422, `detail: "<항목>: <사유>"` |
| 로고 형식·크기 위반 | `ThemeLogoPolicy` → `InvalidThemeLogoError(ValueError)` | 422 |
| 테마 없음/삭제됨 (API) | UseCase | 404 |
| 열람 권한 없음 | UseCase | 404 (존재 여부 비노출, 스킬과 동일) |
| 수정·삭제 권한 없음 | UseCase | 403 |
| 연결 시 테마 사용 불가 | `ThemeAccessChecker` → `ThemeNotUsableError(ValueError)` | 에이전트 저장 400 (기존 문서 유형 검증 오류와 같은 경로) |
| 미리보기 변환 도구 미구성 | `McpToolNotConfiguredError` | 503 |
| 미리보기 변환 실패 | `McpConversionError` | 502 |
| 실행 시 테마 없음·삭제됨 | 생성 노드 | 테마 없이 생성 + `logger.warning("document theme unavailable, fallback")` |
| 실행 시 테마 적용 예외 | `ThemeApplier` | 원본 HTML·옵션 없이 생성 + `logger.warning(exception=e)` |
| MCP: `base_docx` 디코딩·열기 실패 | `HtmlDocxConverter` | `ConversionError` (명시 옵션이 깨진 것은 호출 측 버그 → 실패) |
| MCP: `table_style`이 기준 docx에 없음 | `HtmlDocxConverter` | `Table Grid` 사용 + warning 반환 |

### 6.2 오류 응답 형식

기존 FastAPI 관례 `{"detail": "..."}`를 그대로 쓴다. 프론트는 `ApiError(message, status, code)`로 받는다(메모리 규칙).

---

## 7. 보안

- [ ] **CSS 주입 방지**: 사용자 문자열(`header_text`, `footer_text`)만 CSS `content:` 문자열로 들어간다. `ThemeCssPolicy.escape_css_string()`으로 `\`, `"`, 개행, `<`, `>`를 CSS 이스케이프(`\5C ` 등)하고, 제어문자는 제거한다. 색은 `^#[0-9A-Fa-f]{6}$`, 글꼴은 레지스트리 키만, 숫자는 범위 검증 후 `format(..., ".2f")`로 넣는다.
- [ ] **`</style>` 탈출 방지**: 이스케이프로 `<`가 남지 않음을 테스트한다.
- [ ] **로고 검증**: data URL MIME이 `image/png|image/jpeg`이고 매직 바이트(`\x89PNG`, `\xFF\xD8\xFF`)가 일치해야 한다. Pillow로 열어 크기(최대 2000×2000)만 확인한다. 크기 상한 `DOCUMENT_THEME_LOGO_MAX_KB`(기본 200).
- [ ] **권한**: 열람은 소유자·public·같은 부서, 수정은 소유자, 삭제는 소유자·admin. 연결은 열람 가능한 테마만.
- [ ] **MCP 입력**: `base_docx`는 zip 매직 확인 + 크기 상한(2MB). 기존 `doc_max_input_mb` 검사와 별개.
- [ ] LLM 출력의 `style` 제거(`HtmlSanitizePolicy`)는 그대로 유지. 테마 CSS는 sanitize 이후에만 들어간다(FR-12).

---

## 8. 테스트 계획

### 8.1 범위

| 종류 | 대상 | 도구 |
|------|------|------|
| L0 단위 | 도메인 정책, 렌더러, 유스케이스, 변환기 | pytest (idt, agent_mcp), Vitest |
| L1 API | 테마 라우터, 에이전트 저장·조회의 `theme_id` | pytest TestClient |
| L2 UI | 테마 화면, 빌더 모달 | Vitest + RTL + MSW |
| L3 E2E | SC-1·2·5 실측 | 로컬 서버 + 실브라우저 + 변환 컨테이너 |

### 8.2 L0·L1 백엔드 시나리오 (idt)

| # | 대상 | 시나리오 | 기대 |
|---|------|----------|------|
| 1 | `ThemeSpecPolicy` | 범위 밖 크기·여백·줄 간격, 잘못된 hex, 미등록 글꼴, 60자 초과 문구 | 각각 `InvalidThemeSpecError` |
| 2 | `ThemeSpec.from_dict` | 알 수 없는 키, 누락 키 | 무시 / 기본값 채움 |
| 3 | `ThemeCssPolicy` | 같은 입력 2회 | 같은 문자열 |
| 4 | `ThemeCssPolicy` | `header_text='"; } body{display:none} /*'`, `'</style><script>'` | 이스케이프되어 규칙·태그 탈출 없음 |
| 5 | `ThemeCssPolicy.inject` | `<head>` 있음 / `<html>`만 / 조각 | `HtmlFontEmbedder._inject`와 같은 3분기 |
| 6 | `ThemeCssPolicy` | `logo_position=none`, `page_number=false`, 빈 문구 | 해당 margin box 규칙 없음 |
| 7 | `DocxThemeBuilder` | 기본 spec | styles.xml Normal·Heading1~3 rFonts 4종·크기·색, 섹션 용지·여백, Header/Footer 스타일 탭 제거, `ThemeTable` firstRow shd·색·굵게 + 단락 간격(after=0, line=240), `Strong` 색, 머리글 로고 1개, 바닥글 PAGE 필드 |
| 8 | `DocxThemeBuilder` | 같은 입력 2회 | `word/styles.xml`·`document.xml` 바이트 동일(zip 메타 시간 고정) |
| 9 | `ThemeLogoPolicy` | GIF, MIME 위조(PNG라 했지만 JPEG 바이트), 201KB | 거부 |
| 10 | `ThemeVisibilityPolicy` | 소유자/public/같은 부서/다른 부서/private | 스킬과 같은 표 |
| 11 | Create/Update/Delete/Get/List UseCase | 권한·소프트 삭제·로고 3상태(없음/null/값)·usage_count | 표대로 |
| 12 | `ThemeAccessChecker` | 남의 private, 삭제됨, 없음 | `ThemeNotUsableError` |
| 13 | 에이전트 create/update | `theme_id` 정상 → 저장, 사용 불가 → 400 + 롤백 | |
| 14 | 에이전트 get | 연결 테마 삭제 후 조회 | `theme_available=false`, `theme_name` 유지 |
| 15 | `ThemeApplier.prepare` | theme None | html 원본, options None, embed True, extra "" |
| 16 | `ThemeApplier.prepare` | pdf + noto | CSS 주입, `embed_font=False` |
| 17 | `ThemeApplier.prepare` | docx | `options.base_docx`(zip 매직), `table_style="ThemeTable"`, html 원본 |
| 18 | `DocumentGenerator.generate` | theme 전달 | 어댑터가 prepare 결과로 호출됨(목) |
| 19 | `DocumentConversionAdapter.to_document` | `options`, `embed_font=False`, `font_extra_text` | 페이로드에 options, 임베드 생략, extra 글자 서브셋 포함 |
| 20 | `HtmlFontEmbedder.wrap` | `extra_text="대외비"` | 서브셋 문자 집합에 포함 |
| 21 | 생성 노드 | 테마 삭제됨 | 테마 없이 생성 + warning 로그 |
| 22 | 미리보기 라우터 | 정상 / 도구 미구성 / 변환 실패 | 200 pdf / 503 / 502 |
| 23 | 회귀 | 기존 문서생성기·추출기·pdf_export 테스트 | 전부 통과 (master 상시 실패 목록 제외) |

### 8.3 agent_mcp 시나리오

| # | 시나리오 | 기대 |
|---|----------|------|
| M1 | options 없음 | 기존과 같은 결과 (기존 테스트 유지) |
| M2 | `base_docx` + 견본 HTML | 결과 섹션 여백·Header 텍스트가 기준 docx와 같음, 단락 스타일 Heading 1~3 사용 |
| M3 | `table_style="ThemeTable"`(기준에 있음) | 표 스타일 `ThemeTable` |
| M4 | `table_style`이 기준에 없음 | `Table Grid` + warning 1건 |
| M5 | `base_docx` + `<strong>` | 해당 run 스타일 `Strong`, 직접 bold 제거 |
| M6 | `base_docx` 없음 + `<strong>` | 기존처럼 run.bold (규칙 미적용) |
| M7 | 깨진 base64 / zip 아님 / 2MB 초과 | `ConversionError` |
| M8 | pandoc 엔진 + `base_docx` | 무시 + warning (1차 미지원) |

### 8.4 L2 프론트 시나리오

| # | 화면 | 동작 | 기대 |
|---|------|------|------|
| F1 | 테마 화면 | 진입 | 내 테마 목록 표시, 첫 항목 선택 |
| F2 | 테마 화면 | 새 테마 → 저장 | POST 본문이 기본 spec, 목록 갱신 |
| F3 | 테마 화면 | 여백 60 입력 | 오류 문구 + 저장 비활성 |
| F4 | 테마 화면 | 로고 250KB | 오류 문구, 요청 없음 |
| F5 | 테마 화면 | 미리보기 | POST /preview → PdfPreviewView 표시 |
| F6 | 테마 화면 | 남의 public 테마 | 입력 비활성, 저장·삭제 없음 |
| F7 | 테마 화면 | 삭제 | 확인 문구에 사용 수, DELETE 후 목록 제거 |
| F8 | 빌더 모달 | 테마 선택 후 저장 | 에이전트 payload `document_generation_type.theme_id` |
| F9 | 빌더 모달 | 편집 진입(theme_available=false) | 경고 문구 |
| F10 | 매핑 | `agentDetailMapping` | `themeId` 왕복 보존 |

### 8.5 L3 E2E

1. 테마 화면에서 테마 생성(로고 포함) → 미리보기 확인 → 저장
2. 문서생성기 에이전트에 테마 연결 → PDF 유형 실행 → PDF 텍스트·쪽 크기·글꼴·색 추출로 SC-1 확인
3. 같은 에이전트를 docx로 바꿔 실행 → python-docx로 styles.xml·섹션·머리글 확인(SC-2), LibreOffice 렌더 이미지 확인
4. 테마 삭제 → 다시 실행 → 기본 모양 + 경고 로그(FR-09), 빌더 모달 경고(F9)

### 8.6 시드 데이터

- 로컬 DB: V103·V104 적용, 테스트 사용자 2명(같은 부서/다른 부서), 문서생성기 에이전트 1개
- 로고 PNG 1개(스파이크 `logo.png` 재사용 가능)

---

## 9. 레이어 구조

### 9.1 이 기능의 레이어 배치

| 구성 | 레이어 | 위치 |
|------|--------|------|
| `DocumentTheme`, `ThemeSpec`, `ThemeVisibility` | Domain | `idt/src/domain/document_theme/schemas.py` |
| `ThemeSpecPolicy`, `ThemeLogoPolicy`, `ThemeVisibilityPolicy` | Domain | `.../domain/document_theme/policies.py` |
| `THEME_FONTS` | Domain | `.../domain/document_theme/fonts.py` |
| `ThemeCssPolicy`, `ThemePreviewSample` | Domain (순수 문자열) | `.../domain/document_theme/css_policy.py`, `preview_sample.py` |
| `DocumentThemeRepositoryInterface`, `ThemeApplierInterface` | Domain | `.../domain/document_theme/interfaces.py` |
| 예외 | Domain | `.../domain/document_theme/exceptions.py` |
| CRUD·Preview UseCase, `ThemeAccessChecker` | Application | `idt/src/application/document_theme/` |
| 요청·응답 스키마 | Application | `.../application/document_theme/schemas.py` |
| ORM 모델 | Infrastructure | `idt/src/infrastructure/persistence/models/document_theme/models.py` |
| 저장소 | Infrastructure | `.../infrastructure/document_theme/document_theme_repository.py` |
| `DocxThemeBuilder`, `ThemeApplier` | Infrastructure | `.../infrastructure/document_theme/docx_theme_builder.py`, `theme_applier.py` |
| 라우터 | API | `idt/src/api/routes/document_theme_router.py` |

### 9.2 의존 규칙

- domain/document_theme는 skill_builder·document_generator를 import하지 않는다.
- `DocumentGenerator`(infrastructure)는 `ThemeApplierInterface`(domain)에만 의존한다. 기본값 `None`이면 지금과 같은 동작.
- `workflow_compiler`는 `DocumentThemeRepositoryInterface`를 선택 주입받는다(`None`이면 테마 조회 생략).
- `DocumentConversionAdapter`는 테마를 모른다. 새 인자(`options`, `embed_font`, `font_extra_text`)는 모두 선택값.

---

## 10. 코딩 규칙

### 10.1 이 기능의 규칙

| 항목 | 규칙 |
|------|------|
| 테마 값 단위 | 크기 pt, 여백 mm, 색 대문자 `#RRGGBB`로 정규화 저장 |
| spec 키 | snake_case, 백엔드·프론트 동일(프론트 타입은 API 원형 그대로, 드래프트만 camelCase 변환 없이 사용) |
| 프론트 상수 | `THEME_FONT_OPTIONS`, `DEFAULT_THEME_SPEC`, 범위 상수는 `src/types/documentTheme.ts`의 `as const` (컴포넌트 파일 export 금지 규칙) |
| 설계 참조 주석 | `# Design Ref: document-theme §x.y — 이유` |
| 로깅 | 테마 폴백은 `warning`, 적용 성공은 `info`에 `theme_id`·`output_format` |

### 10.2 환경 변수

| 변수 | 기본 | 위치 |
|------|------|------|
| `DOCUMENT_THEME_LOGO_MAX_KB` | 200 | idt `config.py` |
| `DOCUMENT_THEME_BASE_DOCX_MAX_MB` | 2 | agent_mcp `config.py` (`doc_theme_base_docx_max_mb`) |

---

## 11. 구현 가이드

### 11.1 파일 구조

```
idt/
  db/migration/V103__create_document_theme.sql                       (신규)
  db/migration/V104__add_theme_id_to_document_generation_type.sql    (신규)
  src/domain/document_theme/{__init__,schemas,policies,fonts,css_policy,preview_sample,interfaces,exceptions}.py (신규)
  src/domain/document_generator/schemas.py                           (theme_id 필드)
  src/application/document_theme/{__init__,schemas,create,update,delete,get,list,preview}_*.py, access_checker.py (신규)
  src/application/agent_builder/schemas.py                           (Request/Info theme 필드)
  src/application/agent_builder/document_generation_type_binding.py  (plan·persist에 theme_id)
  src/application/agent_builder/{create,update,get}_agent_use_case.py (접근 검사·Info 채움)
  src/application/agent_builder/workflow_compiler.py                 (노드에서 테마 조회 → generate)
  src/infrastructure/persistence/models/document_theme/models.py     (신규)
  src/infrastructure/document_generator/{models,generation_type_repository}.py (theme_id 매핑)
  src/infrastructure/document_theme/{document_theme_repository,docx_theme_builder,theme_applier}.py (신규)
  src/infrastructure/document_generator/generator.py                 (theme 인자, applier)
  src/infrastructure/document_extractor/document_conversion_adapter.py (options/embed_font/font_extra_text)
  src/infrastructure/document_font/html_font_embedder.py             (extra_text)
  src/api/routes/document_theme_router.py                            (신규)
  src/api/main.py                                                    (DI·라우터 등록)
  src/config.py                                                      (DOCUMENT_THEME_LOGO_MAX_KB)
  pyproject.toml                                                     (python-docx)
agent_mcp/mcp-doc-convert-server/
  src/mcp_doc_convert_server/converters/html_docx.py                 (base_docx·table_style·Strong)
  src/mcp_doc_convert_server/config.py                               (base_docx 상한)
  src/mcp_doc_convert_server/server.py                               (docstring 옵션 문서화)
  tests/converters/test_html_docx_theme.py                           (신규)
idt_front/src/
  types/documentTheme.ts                                             (신규)
  types/documentGenerator.ts                                         (themeId, Info 필드)
  constants/api.ts                                                   (DOCUMENT_THEMES*)
  services/documentThemeService.ts                                   (신규)
  hooks/useDocumentThemes.ts                                         (신규)
  pages/DocumentThemesPage/index.tsx                                 (신규)
  components/document-theme/{ThemeList,ThemeEditorForm,ThemePreviewPane}.tsx (신규)
  components/agent-builder/DocumentGeneratorConfigModal.tsx          (테마 선택)
  utils/agentDetailMapping.ts, utils/documentGenerator.ts            (themeId 변환)
  App.tsx                                                            (/document-themes 경로)
  __tests__/mocks (MSW 핸들러)                                        (테마 API)
```

### 11.2 구현 순서

1. idt 도메인(spec·정책·글꼴·CSS 정책) — 테스트 먼저
2. 마이그레이션 V103·V104 + ORM + 저장소
3. CRUD 유스케이스 + 접근 검사기 + 라우터 + DI
4. 에이전트 빌더 연결(Request/Info/binding/create·update·get)
5. agent_mcp `HtmlDocxConverter` 옵션 (별도 worktree·브랜치, 독립 PR)
6. `DocxThemeBuilder` + `ThemeApplier` + 어댑터·임베더 인자 + 생성기·노드 배선 + 미리보기
7. 프론트 타입·서비스·훅 → 테마 화면 → 빌더 모달
8. 로컬 DB 적용 → E2E(SC-1·2·5) → 회귀

### 11.3 세션 가이드

#### 모듈 맵

| 모듈 | 범위 | 저장소 | 주요 산출물 | 선행 |
|------|------|--------|-------------|------|
| module-1 | 도메인 + 마이그레이션 + ORM + 저장소 | idt | §11.2 1~2, 테스트 #1~6, #9~10 | — |
| module-2 | CRUD API + 빌더 연결 | idt | §11.2 3~4, 테스트 #11~14, L1 | module-1 |
| module-3 | 변환 MCP 옵션 | agent_mcp | §11.2 5, 테스트 M1~M8 | — (병렬 가능) |
| module-4 | 렌더·실행 배선·미리보기 | idt | §11.2 6, 테스트 #7~8, #15~23 | module-1·2 (module-3은 E2E 전에만 필요) |
| module-5 | 프론트 | idt_front | §11.2 7, 테스트 F1~F10 | module-2 API 계약 |
| module-6 | E2E·회귀·화면 확인 | 전체 | §8.5, SC-1·2·5 | module-1~5 |

#### 권장 세션 계획

| 세션 | 명령 | 내용 |
|------|------|------|
| 1 | `/pdca do document-theme --scope module-1,module-2` | 백엔드 기반 (가장 큼) |
| 2 | `/pdca do document-theme --scope module-3` | MCP (작음, 독립 PR) |
| 3 | `/pdca do document-theme --scope module-4` | 렌더·배선 |
| 4 | `/pdca do document-theme --scope module-5` | 프론트 |
| 5 | `/pdca do document-theme --scope module-6` → `/pdca analyze document-theme` | 실측·검증 |

배포 순서: agent_mcp(module-3) → idt → idt_front. 구버전 MCP는 `options`를 무시하므로 Word에 테마가 빠질 뿐 실패하지 않는다. 이 상태를 idt에서 감지할 방법은 없으므로 배포 순서를 지킨다.

---

## 12. 결정 기록 (Plan → Design)

| ID | 결정 | 근거 |
|----|------|------|
| D1 | 공유 라이브러리, 스킬 공개 범위 구조 (Plan) | 사용자 결정 |
| D2 | 구조화 항목 입력 (Plan) | 검증·결정적 렌더 |
| D3 | Word는 MCP `base_docx` (Plan) | 사용자 결정 |
| D4 | 기준 docx는 idt 생성, MCP는 일반 규칙 3개 | 스파이크 §1.4 |
| D5 | PDF는 CSS 주입 + `@page` margin box | 스파이크 §1.4 |
| D6 | LLM 프롬프트 불변 | Plan |
| D7 | 실행 시 테마 사용 불가 → 기본 모양 폴백 | Plan, fail-open |
| D8 | 로고는 DB MEDIUMBLOB, JSON data URL로 입출력 | 테마와 수명 동일, multipart 회피 |
| D9 | 프론트 편집+미리보기 (Plan) | 사용자 결정 |
| D10 | 설계안 C | Checkpoint 3 사용자 선택 |
| D11 | `/document-themes` 독립 경로 + 빌더 모달 링크, 사이드바 미추가 | Checkpoint 3 사용자 선택 |
| D12 | 권한은 연결 시 검사, 실행 시 `active`만 | 스킬 부착 선례, 노드에 소유자 정보 불필요 |
| D13 | `theme_id`는 FK 없는 소프트 참조 | 소프트 삭제 + 실행 시 판정 |
| D14 | 테마 글꼴이 임베드 대상이 아니면 폰트 임베드 생략, 머리글·바닥글 문구는 `font_extra_text`로 서브셋에 포함 | 임베더가 `h1…td`에 Pretendard를 강제 → 다른 글꼴 덮어씀, `<style>` 안 문자는 서브셋 제외 |
| D15 | Word 글꼴은 1차에 맑은 고딕 고정 매핑 | 받는 PC 기준, Pretendard·Noto는 일반 PC에 없음 |
| D16 | 목록 API는 GET + 쿼리 | 위키의 skills/list=POST 함정 회피 |
| D17 | 에이전트 수정 시 이미 연결된 테마를 그대로 다시 저장하면 권한 검사를 건너뜀 (`ensure_theme_usable(current_theme_id=)`) | 연결 후 삭제·비공개된 테마 때문에 에이전트의 다른 수정이 막히지 않게 함. 실행은 폴백, 화면은 `theme_available=false` 경고 (module-2 구현 중 추가) |
| D19 | 테마 변경 API(생성·수정·삭제)의 세션 의존성은 `Depends(get_session, scope="function")` — 응답 전에 커밋 | 화면 확인에서 발견: 기본 scope("request")는 응답을 보낸 뒤 커밋 → 201 직후 다른 연결의 목록 GET이 새 항목을 못 봄(실측 4/10 → 수정 후 0/20). 앱 전체 `get_session`도 같은 구조(미수정·보고) |
| D18 | 열람자 부서는 부서 저장소(`find_departments_by_user`)로 조회 | `User` 엔티티에 `department_ids`가 없음 — 스킬 상세 조회의 `getattr(user, "department_ids", [])`는 항상 빈 목록(기존 결함, 미수정·보고) |

### 12.1 구현 중 달라진 점 (module-1·2, 2026-11-27)

| 항목 | Design v0.1 | 구현 | 이유 |
|------|-------------|------|------|
| 생성 응답 | `{id, name, visibility, created_at}` | `DocumentThemeDetail` 전체 | 프론트가 생성 직후 캐시를 바로 채울 수 있음. 상위 호환 |
| 로고 크기 검사 | Pillow로 최대 2000×2000 | MIME·매직 바이트·200KB만 | 도메인을 순수하게 유지(Pillow 의존 제거). 200KB 상한으로 충분 |
| `document_theme` ORM의 departments FK | — | DDL(V103)에만 둠 | departments 없는 SQLite 테스트 보호 (skill_definition 선례) |
| Word 글꼴 이름 | `맑은 고딕` | `Malgun Gothic` | Word XML 표준 이름. 한글 Word에서도 맑은 고딕으로 표시 |
| 열람 불가 테마 수정·삭제 | 403 | 404 | 존재 비노출 원칙을 수정·삭제에도 적용. 열람 가능 + 비소유자만 403 |
| (module-3) Strong 규칙 대상 | 굵은 run 전체 | 본문 단락의 굵은 run만(표 셀 제외) | 표 머리행 굵게는 표 스타일 firstRow가 맡는다 |
| (module-3) `table_style` 단독 사용 | base_docx와 함께 | base_docx 없이도 동작(문서에 없으면 Table Grid + warning) | 일반 규칙으로 두는 편이 단순 |
| (module-4) 실행 시 테마 조회 포트 | `DocumentThemeRepositoryInterface` | 읽기 전용 `DocumentThemeReaderInterface` + `SessionScopedDocumentThemeReader` | 노드는 요청 세션 밖에서 돌고 find_by_id만 필요 (문서 유형 SessionScoped 저장소 선례) |
| (module-4) 생성기 어댑터 호출 | 항상 prepare 결과로 호출 | 테마가 있고 applier가 주입됐을 때만 새 인자로 호출, 아니면 기존 호출 그대로 | 테마 없는 경로의 호출 형태를 바꾸지 않아 회귀 위험 최소화 |
| (module-4) 서브셋 추가 문자 | 머리글·바닥글 문구 | + 쪽 번호를 켜면 `0123456789/` | 실렌더에서 쪽 번호 `/`가 대체 글꼴로 빠짐 확인 |
| (module-4 실렌더) 기존 결함 발견 | — | **테마와 무관하게 PDF 띄어쓰기가 검은 네모(.notdef)로 렌더** — master 코드로 테마 없이도 재현(`spikes/document-theme/master-plain-pdf-space-bug.png`). `DocumentCharsetPolicy.extract_chars`가 공백을 서브셋에서 빼서 Pretendard 서브셋에 U+0020 글리프가 없음 | 처리 방침은 사용자 결정 대기 |
| (module-5) 테마 선택 위치 | `DocumentGeneratorConfigPanel` 수정 | 새 컴포넌트 `DocumentThemeSelect`를 **모달**에 배치 | 패널 기존 테스트 9건이 QueryClient 없이 렌더 — 패널을 순수하게 두고 쿼리를 쓰는 선택기는 분리 |
| (module-5) 색 입력 | 색 견본(인라인 style) | `<input type="color">` + hex 입력 | 인라인 style·hex 리터럴 금지 규칙과 충돌 없이 같은 효과 |
| (module-5) 부서 공개의 부서 | 미정 | 로그인 사용자 `/me`의 `departments`(주 부서 기본) | 소유자 소속 부서 기준이 공개 범위 의미와 맞음 |
| (module-5) 삭제 확인 | 확인 문구 | 브라우저 confirm 대신 폼 안 확인 영역(`role=alertdialog`) | 브라우저 대화상자는 자동화·접근성에 불리 |
| (module-6 화면 확인) 이름 오류 표시 | 항상 | 이름 칸을 건드린 뒤에만 | 새 폼을 열자마자 오류가 보이는 문제 |
| (module-6 화면 확인) 미리보기 버튼 | 폼 전체 오류 시 비활성 | spec 오류일 때만 비활성 | 이름이 비어도 미리보기는 가능해야 함 |
| (module-6 화면 확인) 사용 0 삭제 문구 | "문서 유형 0개는…" | "이 테마를 쓰는 문서 유형이 없습니다. 삭제할까요?" | 어색한 문장 |
| (module-3) `ThemeTable` 단락 간격 | 미정 | `w:pPr spacing after=0 line=240`을 표 스타일에 넣으면 행 높이 문제 해소 — 컨테이너 렌더로 확인(`spikes/document-theme/docx-m3-p1.png`). module-4 `DocxThemeBuilder`에 반영 | 스파이크 §1.4 남은 조정 |

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-11-27 | 초안 (설계안 C, 화면 진입 D11) | 배상규 |
| 0.2 | 2026-11-27 | module-1·2 구현 반영: D17·D18, §12.1 달라진 점 | 배상규 |
