# document-theme 분석 보고서 (Check)

> **Plan**: `docs/01-plan/features/document-theme.plan.md` (v0.2)
> **Design**: `docs/02-design/features/document-theme.design.md` (v0.2, §12.1 달라진 점 포함)
> **정적 대조 원본**: `docs/03-analysis/document-theme.gap-detector.md` (gap-detector, 실측 전 기준)
> **실측 증거**: `docs/archive/2026-11/document-theme/spikes/e2e/`
> **작성일**: 2026-11-29

---

## Context Anchor

| 키 | 값 |
|----|----|
| **WHY** | 생성 문서가 항상 기본 모양으로 나와서 회사 문서로 바로 쓸 수 없다. 스킬·프롬프트로는 모양을 바꿀 수 없다. |
| **WHO** | P2 KB 운영자/에이전트 소유자, 문서생성기 결과물을 받는 최종 사용자 |
| **RISK** | Word 변환기 반영 범위(스파이크로 해소), PDF 글꼴 제약, 폰트 임베더와 테마 CSS 충돌, idt·MCP 배포 순서 |
| **SUCCESS** | 같은 테마를 연결한 문서의 PDF·Word에 테마 값이 반영되고, 테마 미지정 문서 유형은 기존 결과와 같다 |
| **SCOPE** | ① 도메인·DB·저장소 ② CRUD·API·빌더 연결 ③ 변환 MCP ④ 렌더·실행 배선·미리보기 ⑤ 프론트 ⑥ E2E |

---

## 전략 정합성

### 문제 해결 여부

해결됐다. 운영자가 화면에서 테마를 만들고 문서 유형에 연결하면, 실제 에이전트 실행으로 생성된 PDF·Word에 테마가 입혀진다(실측). LLM 프롬프트는 바꾸지 않았고(D6), 모양은 저장된 테마 값만 정한다.

### 성공 기준

| SC | 상태 | 근거 |
|----|:----:|------|
| SC-1 PDF 테마 값 일치 | ✅ | 실에이전트 실행 PDF: A4, Pretendard, 머리글·바닥글, 쪽 번호 "1 / 2", 제목 #1F3864, 로고 1개, 띄어쓰기 정상 (`e2e/check.json`, `run_pdf.p1.png`) |
| SC-2 Word 테마 값 일치 | ✅ | 실행 DOCX: 여백 25/25/20/20, 머리글 문구·로고, PAGE 필드, Heading 1 20pt·#1F3864, Normal 맑은 고딕, 표 `ThemeTable`, Strong 6곳 (`check.json`, `run_docx.p1.png`) |
| SC-3 테마 미지정 결과 불변 | ✅ | 테마 없음 경로는 어댑터 호출 형태 그대로(`test_no_theme_keeps_legacy_call`, `test_defaults_unchanged`), MCP M1, 백엔드 전체 회귀 55건 = master 상시 목록 |
| SC-4 남의 private 조회·연결 불가 | ✅ | `test_private_of_other_is_not_found`, `test_unusable`, 연결 시 `ThemeNotUsableError` |
| SC-5 화면 흐름 | ✅ | 실브라우저: 생성 → 미리보기 → 빌더 연결 → 재진입 유지 → 삭제 확인(사용 수) → 사용 불가 경고 (`e2e/ui-*.jpg`) |

**5/5 충족.**

### 결정 기록 이행

D1~D19 모두 코드에 반영됨(gap-detector §7). Do 중 추가된 결정: D17(같은 테마 재저장 검사 생략), D18(부서는 부서 저장소로 조회), D19(변경 API는 응답 전 커밋).

---

## 1. 분석 범위

- 정적 대조: gap-detector(설계 문서 전체 ↔ idt·idt_front·agent_mcp 코드)
- 실측: module-6 백엔드 E2E(인프로세스, 실 DB·변환 MCP·LLM), 실브라우저 화면 확인(worktree 서버)

## 2. 일치율

| 축 | 점수 | 근거 |
|----|:----:|------|
| Structural | 97 | §11.1 파일, 엔드포인트 6개, 컴포넌트 5개 모두 존재. `agentDetailMapping.ts`는 직접 수정 없이 변환 유틸로 처리(동작 동일) |
| Functional | 92 | FR-01~12 실제 로직, TODO 없음. 감점: G-2·G-3 |
| Contract | 97 | `theme_id`·`theme_name`·`theme_available`, `logo_data_url` 3상태, 목록 응답, preview `application/pdf` 3자 일치. 감점: G-9·G-10 |
| Runtime | 100 | L1(API, 인프로세스 E2E 전 항목 통과), L2/L3(실브라우저 SC-5 전 흐름 통과). 확인 중 발견한 4건은 그 자리에서 수정·재확인 |

```
Overall = 0.15×97 + 0.25×92 + 0.25×97 + 0.35×100 = 96.8%
```

> gap-detector의 89.5%는 실측 전 정적 공식 값이다. 실측 결과를 반영해 위 값으로 판정한다.

### 2.1 실측 중 발견·수정한 것 (Do 단계에서 처리 완료)

| 항목 | 내용 | 조치 |
|------|------|------|
| 쪽 번호 `/` 대체 글꼴 | CSS `content` 안 문자가 서브셋에서 빠짐 | `margin_texts`에 숫자·`/` 추가 |
| PDF 띄어쓰기 검은 네모 | 기존 결함(master 재현). 서브셋에 U+0020 없음 | 임베더 `_ALWAYS_SUBSET_CHARS` (사용자 결정으로 이번 브랜치에서 수정) |
| 저장 직후 목록 누락 | `get_session` 기본 scope가 응답 후 커밋 → 4/10 누락 | 테마 변경 API `scope="function"` → 0/20 |
| 이름 오류 즉시 표시·미리보기 비활성·사용 0 문구 | 화면 확인 | 폼 수정 + 테스트 |

---

## 3. Gap 목록 (남은 것)

### Critical

없음.

### Important

| ID | 내용 | 근거 | 권장 |
|----|------|------|------|
| G-2 | 부서가 삭제되면 FK `ON DELETE SET NULL`로 `visibility=department, department_id=NULL` 행이 생기고, 엔티티 변환 시 `__post_init__` ValueError → 그 테마를 포함한 목록·상세 500. 실행 경로는 폴백으로 버팀 | `V103...sql`, `domain/document_theme/schemas.py:129-131`, `document_theme_repository.py:46-60` | 저장소 `_to_entity`에서 부서가 사라진 부서 공개 테마를 private으로 읽기(소유자만 보이게) + 테스트. skill·agent도 같은 구조지만 이번에는 테마만 |
| G-3 | 빌더 모달의 테마 선택이 포커스 시 다시 불러오지 않음(Design §5.2-3). 전역 `refetchOnWindowFocus: false`, `staleTime` 1분 → "테마 관리" 새 탭에서 만든 테마가 최대 1분간 안 보임 | `lib/queryClient.ts:6-9`, `DocumentThemeSelect.tsx:25` | 선택기 쿼리만 `refetchOnWindowFocus: true` + `staleTime: 0` |

### Minor

| ID | 내용 | 권장 |
|----|------|------|
| G-4 | 생성·수정 시 `department_id`가 소유자 소속 부서인지 서버 검증 없음 | 소속 부서만 허용(부서 저장소 조회) |
| G-5 | PUT의 부분 spec은 기본값 기준 복원(문서화됨, 화면은 전체 spec 전송) | 그대로 |
| G-6 | 부서 공개 → 비공개 전환 시 `department_id` 잔존(권한 영향 없음) | 그대로 |
| G-7 | CSS 숫자 포맷 `:g`(Design §7은 `.2f`) | Design 갱신 |
| G-8 | 미리보기에서 applier 예외 시 테마 없는 견본을 조용히 반환 | 미리보기만 예외를 오류로 노출 |
| G-9 | 미리보기 `responseType: 'blob'`이라 422/503/502 `detail`이 메시지로 안 풀릴 수 있음 | blob 오류 본문을 JSON으로 읽어 메시지화 |
| G-10 | 요청 스키마 `name max_length=200` vs 정책 100 | 100으로 맞춤 |
| G-11 | 검색 LIKE의 `%`·`_` 미이스케이프 | 그대로(열람 범위 안) |
| G-12 | 읽기 전용으로 남의 부서 공개 테마를 볼 때 부서 이름이 안 보일 수 있음 | 부서 select 대신 텍스트 표시 |
| G-13 | 테스트 공백: M6 단독, M8(pypandoc 미설치 skip), F8·F10 단위 수준 | M6 추가 |

### 범위 밖 기존 결함 (보고만)

| 내용 | 비고 |
|------|------|
| 앱 전체 `get_session`이 응답 후 커밋 — 만들기 직후 목록 누락, 커밋 실패가 성공 응답으로 가려짐 | 전역 영향, 사용자 결정 필요 |
| `final_answer`가 문서 다운로드 링크를 버림 | 문서생성기 공통 |
| 스킬 상세 조회 `_viewer_dept_ids`가 존재하지 않는 `User.department_ids`를 읽음 → 부서 공개 스킬 403 가능 | skill_builder |
| 문서생성기 설정 모달의 "PDF 한글 폰트가 깨질 수 있습니다" 경고 문구가 현재 동작과 맞지 않음 | 제거 여부 결정 필요 |

---

## 4. 테스트·회귀

| 범위 | 결과 |
|------|------|
| 백엔드 전체 pytest | 55 failed = master 상시 목록과 동일(신규 실패 0), 신규 테스트 전부 통과 |
| agent_mcp doc-convert | 130 passed, 1 skipped(pypandoc 미설치) |
| 프론트 vitest 전체 | 10 failed / 5파일 = master 상시 목록과 동일 |
| eslint(수정 파일) | 0 |
| tsc | 신규 오류 0 |

---

## 4.1 Act-1 (2026-11-29, 사용자 결정: Important + 쉬운 Minor + PDF 경고 제거)

| ID | 조치 | 테스트 |
|----|------|--------|
| G-2 | 저장소 `_to_entity`: 부서가 사라진 부서 공개 테마는 private으로 읽음 | `TestOrphanDepartment` (SQLite 실세션, 목록·상세) |
| G-3 | `useDocumentThemes(params, { refreshOnFocus })` — 빌더 테마 선택만 `refetchOnWindowFocus: 'always'`·`staleTime: 0` | `DocumentThemeSelect` 포커스 테스트(앱 전역 설정과 같은 QueryClient로 Red 확인 후 Green) |
| G-4 | `ensure_owner_department`: 생성·수정 시 부서 공개는 소유자 소속 부서만(422) | 생성·수정 각 1건 |
| G-9 | 공통 인터셉터: blob 응답의 JSON 오류 본문을 풀어 `detail` 메시지 사용(모든 blob 요청에 적용) | `documentThemeService.test.ts` |
| G-10 | 요청 스키마 `name max_length` 200 → 100 | 생성·수정 스키마 |
| G-13(M6) | base_docx 없을 때 Strong 규칙 미적용 단독 테스트 | `test_strong_rule_not_applied_without_base_docx` |
| PDF 경고 | "PDF 한글 폰트 깨짐·DOCX 권장" 문구와 상수 제거 | 패널 테스트 2건 교체 |

남은 Minor(이월): G-5·G-6·G-7(문서 갱신)·G-8·G-11·G-12.

Act-1 후 전체 회귀: 백엔드 14,077 passed / 55 failed(master 상시 목록과 파일별 동일), 프론트 2,290 passed / 10 failed(master 상시 5파일과 동일), agent_mcp 131 passed / 1 skipped.

## 5. 판정

일치율 **96.8%** (≥ 90%). Critical 없음, Important 2건(G-2·G-3)은 작은 수정으로 해결 가능.

## 버전 이력

| 버전 | 날짜 | 변경 |
|------|------|------|
| 0.1 | 2026-11-29 | 최초 분석 (gap-detector 정적 대조 + module-6 실측 반영) |
