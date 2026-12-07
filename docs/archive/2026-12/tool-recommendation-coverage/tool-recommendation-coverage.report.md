# tool-recommendation-coverage Completion Report

> **Status**: Complete
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규 (with Claude)
> **Completion Date**: 2026-12-07
> **PDCA Cycle**: 자연어 에이전트 생성 E2E 후속 P1-4
> **구현 위치**: worktree `../wt/tool-recommendation-coverage` (branch `feat/tool-recommendation-coverage`, base 42c55b9a, 미커밋)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 위저드 도구 추천 누락 해소 (번호 id·서버 묶음·같은 서버 제안) |
| Start / End | 2026-12-07 / 2026-12-07 |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 98.3% (Act 없음)                │
├─────────────────────────────────────────────┤
│  ✅ Success Criteria:  6 / 6                 │
│  ✅ 실측 4종 × 10회:   40 / 40 기대 도구 전부 │
│  ➕ 실측 중 발견·수정:  2                     │
│  ⏸️ 이월:              1 Minor               │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | 위저드 도구 추천이 복합 요청에서 핵심 도구를 놓쳤다. ③ 종목 보고서는 6번 모두 실패했다 — 모델이 긴 MCP 도구 id 를 `internal:get_financials` 처럼 지어내 전부 버려졌고, 고유번호 조회·시세 도구도 고르지 않았다. |
| **Solution** | 셀렉터 프롬프트에 도구를 짧은 번호(t1…)로 보여주고 서버가 실제 id 로 되돌린다. 후보를 MCP 서버별로 묶어 서버 이름·설명을 붙이고, 빌더 추천 상한을 12개로 올렸다. 도구 카드에는 추천된 서버의 나머지 도구를 "○○ 도구 N개 더 보기" 접힌 묶음으로 제안한다. |
| **Function/UX Effect** | 4종 요청 × 10회 모두 기대 도구가 빠짐없이 추천됐다(기준선 ① 5/6 ② 0/6 ③ 0/6 ④ 4/6). ③은 재현율 0.17 → 1.0, 지어낸 id 로 버려지는 추천 0건. 빠진 도구(현재가 등)는 같은 서버 묶음을 펼쳐 바로 켤 수 있다. 셀렉터 입력 토큰은 오히려 약 10% 줄었다. |
| **Core Value** | 도구를 추가하면 에이전트가 그 도구로 일한다는 약속이 추천 단계에서 깨지지 않는다. 역할 분담·실행 품질이 추천 도구에 달려 있어 효과가 뒤 단계로 이어진다. 일반 채팅 도구 선별도 같은 셀렉터라 함께 좋아진다. |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---------|:------:|----------|
| SC-1 | id 형식 때문에 버려지는 추천 0건 | ✅ | 실경로 프로브 4종 × 10회 dropped 0 (기준선 ③ 6회 × 3개) |
| SC-2 | 4종 평균 재현율 ≥ 0.9 | ✅ | 1.0 (기준선 0.65) |
| SC-3 | ③ 재현율 ≥ 0.8 | ✅ | 1.0, 10/10 |
| SC-4 | 추천 ≤ 12, 단순 요청 +2 이내 | ✅ | 평균 2.0/2.0/6.8/4.0, 최대 7. ① +1.2, ④ +0.3 |
| SC-5 | 화면 ③ 확인 | ✅ | 추천 카드 핵심 도구 + "mcp-kis-server 도구 N개 더 보기"에서 get_quote 켜기 |
| SC-6 | 일반 채팅 선별 회귀 0 | ✅ | 공용 셀렉터 테스트 통과, 백엔드 전체 신규 실패 0 |

**Success Rate**: 6/6 (100%)

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|--------|----------|:---------:|---------|
| Plan | 짧은 번호 id | ✅ | 형식 오류 18 → 0 (시제품), 실경로 0 |
| Plan | 서버별 묶음 + 서버 이름·설명 | ✅ | ③ 재현율 0.67(번호만) → 0.83(묶음, 시제품) → 1.0(실경로) |
| Plan | 빌더 top_k 12 | ✅ | 최대 추천 7개로 상한 안 |
| Plan | 같은 서버 접힌 묶음 | ✅ | 화면에서 빠진 도구 1클릭 추가 |
| Plan | 일반 채팅에도 적용 | ✅ | 공용 셀렉터, 회귀 0 |
| Design | 설명 200자 유지(400자 기각) | ✅ | 시제품 V3: 재현율 향상 없이 +2.5k 토큰 |
| Plan v0.2 | ③ 시세 도구 대체 인정, ② data_analysis 선택 | ✅ | 기대 집합을 요청의 실제 필요에 맞춤 |
| Do(사용자) | 도구 목록 API 에 서버 이름 추가 | ✅ | 묶음 제목 UUID → 서버 이름, 기존 계약 어긋남 해소 |
| Do(사용자) | wizard-tool-dependencies 와 조율: 이 사이클 먼저 | ✅ | 그 사이클은 aliasing.py 재사용하도록 메모 |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [tool-recommendation-coverage.plan.md](tool-recommendation-coverage.plan.md) | ✅ v0.3 |
| Design | [tool-recommendation-coverage.design.md](tool-recommendation-coverage.design.md) | ✅ v0.2 (§12) |
| Check | [tool-recommendation-coverage.analysis.md](tool-recommendation-coverage.analysis.md) | ✅ 98.3% |
| 출발점 | [nl-agent-builder-e2e-2026-12-05.md](../../../03-analysis/nl-agent-builder-e2e-2026-12-05.md) P1-4 | 참조 |

---

## 3. Completed Items

| 영역 | 내용 |
|------|------|
| domain | `tool_selection/aliasing.py` — 후보 묶기(내부 → MCP 이름순 → 이름 없는 서버), 번호 부여, 번호 → 실제 id 해석. `ToolCandidate.server_description` |
| infrastructure | 셀렉터 프롬프트 묶음·번호 렌더와 시스템 규칙(조회 도구 동반, 같은 묶음 함께 사용 — 서버 이름 하드코딩 없음), 셀렉터가 해석 후 기존 검증·병합. 파이프라인 후보 리더가 MCP 서버 이름·설명 채움 |
| application | 도구 목록 API 응답 `mcp_server_name` |
| config | `AGENT_PIPELINE_SELECTOR_TOP_K` 12 |
| front | `SameServerSuggestions`(접힌 묶음, 해제 상태 체크박스, 형제 없으면 숨김), `ToolsStep` 연결(확정 후 숨김) |
| 테스트 | 백엔드 신규 22건(aliasing 9·셀렉터 7·리더/설정 4+·카탈로그 3), 기존 2건 기대값 갱신 / 프론트 신규 7건 |

---

## 4. Incomplete Items

| Item | Reason |
|------|--------|
| 비활성 서버에 속한 도구가 카탈로그에 남으면 이름 없는 묶음(G-7) | 화면 깨짐 없음, 빈도 낮음 |
| wizard-tool-dependencies 범위 조정 | 다른 사이클. aliasing.py 재사용, 셀렉터 별칭 제외 — 그 세션 Plan 에 반영 필요 |

---

## 5. Quality Metrics

| Metric | Result |
|--------|--------|
| Match Rate | 98.3% (Structural 100 · Functional 96 · Contract 100 · Runtime 98) |
| 실측 | 4종 × 10회 40/40, 형식 오류 0, p50 1.2~2.3초 |
| 백엔드 전체 | 16,209 passed / 61 failed — 54 master 동일, 7 환경·기준점 차이(로컬 전용 샘플 PDF, #270 이 고친 계약 테스트), 신규 0 |
| 프론트 변경 영역 | 44파일 470 passed, tsc 212 = master |

### Resolved Issues (실측 중 발견)

| Issue | Resolution |
|-------|------------|
| 서버 저장소를 cipher 없이 만들어 위저드 호출마다 "identity_config unreadable" ERROR | 다른 지점과 같이 `_mcp_cipher()` 전달 |
| 도구 목록 API 가 서버 이름을 안 보내 묶음 제목이 UUID | 응답 `mcp_server_name` 추가(유틸리티 페이지 표시도 함께 해소) |

---

## 6. Lessons Learned

### Keep
- 설계 전에 프롬프트 변형 4종을 같은 시나리오로 재는 시제품이 방향을 정했다(번호 → 묶음 → 설명 길이 기각).
- 같은 기준선 프로브 스크립트를 Plan·Design·Do 에서 반복해 숫자로 비교했다.

### Problem
- 실경로가 아닌 스모크(서버 이름 직접 주입)로는 cipher 누락 ERROR 를 못 봤다 — 실경로 프로브에서야 드러남.
- 다른 세션이 같은 문제를 병행 계획(wizard-tool-dependencies) — Plan 단계에서 진행 중 사이클 확인이 늦었다.

### Try
- Do 단계 실측은 처음부터 실제 조립 경로(리더·저장소)로 한다.
- 새 Plan 전에 메모리의 진행 중 사이클과 겹침을 먼저 본다.

---

## 8. Next Steps

- [ ] origin/master 병합(#268~#271, 특히 #270 이 main.py 수정) 후 커밋·PR — 백엔드·프론트 한 PR, 문서는 archive PR
- [ ] 배포: 마이그레이션 없음, 백엔드 → 프론트
- [ ] wizard-tool-dependencies 진행 시 aliasing.py 재사용으로 범위 축소

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-07 | 완료 보고서 | 배상규 |
