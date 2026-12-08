# tool-recommendation-coverage Analysis Report

> **Analysis Type**: Gap Analysis (Design v0.1 ↔ 구현) + 실측
>
> **Project**: sangplusbot (idt + idt_front)
> **Analyst**: 배상규 (with Claude)
> **Date**: 2026-12-07
> **Design Doc**: [tool-recommendation-coverage.design.md](tool-recommendation-coverage.design.md)
> **Plan Doc**: [tool-recommendation-coverage.plan.md](tool-recommendation-coverage.plan.md) (v0.2)
> **구현 위치**: worktree `../wt/tool-recommendation-coverage` (branch `feat/tool-recommendation-coverage`, base 42c55b9a, 미커밋)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 위저드 도구 추천이 id 형식 오류와 누락으로 복합 요청의 핵심 도구를 빠뜨려, 뒤 단계(역할 분담·실행)가 빈손으로 진행됨 |
| **WHO** | P2 에이전트 소유자. 일반 채팅 도구 선별(같은 셀렉터)도 간접 수혜 |
| **RISK** | ① 번호 매핑 오류 ② 토큰·지연 증가 ③ 상한 12 로 과잉 추천 ④ 일반 채팅 선별 회귀 ⑤ 특정 서버 하드코딩 |
| **SUCCESS** | 4종 × 10회 형식 오류 0, 평균 재현율 ≥ 0.9, ③ ≥ 0.8, 추천 ≤ 12, 화면 ③ 1회 |
| **SCOPE** | 공용 셀렉터(번호 id·서버 묶음) + 파이프라인 후보 서버 이름·설명 + top_k 12 + 위저드 같은 서버 접힌 묶음 |

---

## Strategic Alignment Check

### Success Criteria Status

| SC | 결과 | 근거 |
|----|:----:|------|
| SC-1 형식 오류 0 | ✅ | 실경로 프로브(scratchpad `trc_m5_probe.py`, CatalogCandidateReader + DB 저장소 + 설정 top_k 12) 4종 × 10회 dropped 0. 기준선 ③ 6회 모두 지어낸 id 3개씩 버림 |
| SC-2 평균 재현율 ≥ 0.9 | ✅ | 1.0 (기준선 0.65) |
| SC-3 ③ ≥ 0.8 | ✅ | 10/10, 재현율 1.0 (기준선 0/6, 0.17) |
| SC-4 추천 ≤ 12, 단순 요청 +2 이내 | ✅ | 평균 ① 2.0(기준 0.8, +1.2 — data_analysis 추가) ② 2.0(2.0) ③ 6.8(2.0) ④ 4.0(3.7, +0.3), 최대 7 |
| SC-5 화면 ③ | ✅ | 추천 카드에 find_corp·get_financials·list_disclosures·get_price_history·document_generator, "mcp-kis-server 도구 N개 더 보기" 펼쳐 get_quote 켜기 → 본문으로 이동·묶음 수 감소 |
| SC-6 일반 채팅 회귀 0 | ✅ (§5) | 일반 채팅 선별 공용 셀렉터 테스트 통과. 기존 테스트 2건은 기대값만 새 형식으로 수정(§3.2) |

**6/6 충족.**

### Decision Record Verification

| 결정 | 지켜졌나 | 비고 |
|------|:-------:|------|
| 짧은 번호 id | ✅ | `aliasing.py` resolve 후 기존 sanitize |
| 서버 묶음 + 설명 200자 유지 | ✅ | 시제품 V3(400자) 효과 없음 근거 |
| top_k 12 | ✅ | 설정 기본값 |
| 같은 서버 접힌 묶음(해제 상태) | ✅ | 내부 도구 제외, locked 숨김 |
| 일반 채팅 공용 적용 | ✅ | 공용 셀렉터 |
| 특정 서버 하드코딩 금지 | ✅ | 시스템 프롬프트 테스트(P-2)가 서버 이름 부재를 단정 |

---

## 1. Runtime Results

| 시나리오 | 기대 도구 전부 | 재현율 | 형식 오류 | 평균/최대 추천 | p50 |
|---|:-:|:-:|:-:|:-:|:-:|
| ① 여신 규정 | 10/10 | 1.0 | 0 | 2.0 / 2 | 2.3s |
| ② 예금금리 엑셀 | 10/10 | 1.0 | 0 | 2.0 / 2 | 1.4s |
| ③ 종목 보고서 | 10/10 | 1.0 | 0 | 6.8 / 7 | 1.4s |
| ④ 고객 문의 | 10/10 | 1.0 | 0 | 4.0 / 4 | 1.2s |

- 후보 69개 중 MCP 58개 전부 서버 이름 채워짐.
- 입력 토큰: 시제품 같은 프롬프트 형태에서 7.9k(현행) → 7.1k(V2), NFR "+50% 이내" 충족(오히려 −10%).
- ③ 추가 선택: tavily_search 10/10, compute_indicators 8/10 (관련 도구, 상한 이내).

---

## 2. Gap Analysis

### 2.1 Match Rate

| 항목 | 점수 |
|------|:----:|
| Structural | 100% |
| Functional | 96% |
| API Contract | 100% |
| Runtime (SC 6/6, 프로브 40/40, 화면 통과) | 98% |
| **Overall** = 100×0.15 + 96×0.25 + 100×0.25 + 98×0.35 | **98.3%** |

### 2.2 Gap List (gap-detector + 직접 확인)

| # | 심각도 | 위치 | 내용 | 처리 |
|---|---|---|---|---|
| G-1 | Important→해소 | `test_llm_tool_selector.py` | 기존 테스트 2건 수정 — 회귀 증거 필요 | §5 회귀 결과로 해소. 2건은 기대값만 변경(프롬프트에 실제 id 대신 번호 표기, 묶음 머리말 줄 제외) |
| G-2 | Minor | Plan FR-04 | "용도 + 핵심 인자 요약" ↔ 구현은 Args 블록 절단 유지(시제품 근거) | Plan v0.3 문구 정정 |
| G-3 | Minor | Plan FR-05 | 서버 이름 없을 때 "서버 id 대체" ↔ 프롬프트는 "MCP 도구 n", 화면은 서버 id | Plan v0.3 문구 정정 |
| G-4 | Minor | `prompts.py` | 상수 docstring 위치 어긋남 | **수정함** |
| G-5 | Minor | `adapters.py` | find_all_active 에 상수 request_id | 문제 없음(포트에 request_id 없음) |
| G-7 | Minor | 서버 조회 | 비활성 서버의 도구가 카탈로그에 남으면 이름 없는 묶음 | 이월(화면 깨짐 없음) |

### 2.3 Design 과 다르게 구현 (Design v0.2 반영)

| # | 내용 | 이유 |
|---|------|------|
| D-1 | `SameServerSuggestions` 에 `selectedIds`·`locked` props 없음, 부모가 `!locked` 로 숨김 | 선택된 도구는 visibleIds 에 들어가 형제에서 빠지므로 불필요 |
| D-2 | 파이프라인 `MCPServerRepository` 에 `cipher=_mcp_cipher()` 전달(Design §3.5 는 "cipher 없이") | module-5 실측: cipher 없으면 신원 헤더 서버마다 위저드 호출 때 "identity_config unreadable" ERROR |
| D-3 | 도구 목록 API 응답 `mcp_server_name` 추가(Design §4 "API 변경 없음"과 다름) | module-5 화면: 묶음 제목이 UUID. 프론트 타입에는 원래 있던 필드를 백엔드가 채우지 않던 기존 계약 어긋남 해소. 유틸리티 페이지 "MCP 서버:" 표시도 함께 고쳐짐 |

---

## 3. Code Quality

- ruff: 바뀐 파일 새 위반 0(남은 E501·UP042 는 기존). tsc 212 = master, eslint 새 위반 0.
- 번호는 요청 안에서만 생성·소비, 캐시는 실제 id 기준 유지.

---

## 5. Test & Regression

| 범위 | 결과 |
|------|------|
| 도메인 aliasing (A-1~A-6) | 9 passed |
| 셀렉터 (P-1·P-2·S-1~S-4) + 기존 셀렉터 테스트 | 통과 |
| 후보 리더·설정 (R-1·R-2·C-1) | 통과 |
| 도구 목록 서버 이름(추가 3건) | 통과 |
| 프론트 F-1~F-4 + 추가 1 | 통과, 변경 영역 44파일 470 passed |
| 백엔드 전체 회귀 | 16,209 passed / 61 failed. 같은 파일을 메인 master(25b5abf5)에서 돌리면 54건 동일 실패. worktree 에만 있는 7건은 환경·기준점 차이: blueprint 6건은 git 미등록 로컬 샘플 `idt/samples/golden_sample_report.pdf` 가 worktree 에 없음, PII 경계 계약 1건은 worktree 기준점(42c55b9a) 이후 master #270(b720029e)이 고친 테스트. 이번 변경은 두 영역 파일을 건드리지 않음 → **신규 실패 0** |

---

## 6. 권장

| 항목 | 조치 |
|------|------|
| Plan v0.3 | FR-04·FR-05 문구를 구현 결정에 맞춤 |
| Design v0.2 | D-1~D-3, G-5 반영 |
| 이월 | G-7 비활성 서버 도구 이름 |
| 조율 | wizard-tool-dependencies 는 머지된 aliasing.py 재사용, 셀렉터 별칭 범위 제외 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-07 | 최초 분석 — 98.3%, SC 6/6 | 배상규 |
