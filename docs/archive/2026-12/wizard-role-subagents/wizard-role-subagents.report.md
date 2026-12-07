# wizard-role-subagents Completion Report

> **Status**: Complete
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규 (with Claude)
> **Completion Date**: 2026-12-07
> **PDCA Cycle**: 자연어 에이전트 생성 E2E 후속 P1-2
> **구현 위치**: worktree `../wt/wizard-role-subagents` (branch `feat/wizard-role-subagents`, base 161edd81, 미커밋)

---

## Executive Summary

### 1.1 Project Overview

| Item | Content |
|------|---------|
| Feature | 위저드 역할 분담 → 서브에이전트 생성 |
| Start Date | 2026-12-05 |
| End Date | 2026-12-07 |
| Duration | 3일 |

### 1.2 Results Summary

```
┌─────────────────────────────────────────────┐
│  Match Rate: 96.3% (Check 95.1% → Act-1)     │
├─────────────────────────────────────────────┤
│  ✅ Success Criteria:  6 / 6                 │
│  ✅ Act-1 수정:        3 (G-1·G-6·G-8)       │
│  ➕ 추가(승인):        2 (A-1·A-2)            │
│  ⏸️ 이월:             4 Minor + 실측 발견 5   │
└─────────────────────────────────────────────┘
```

### 1.3 Value Delivered

| Perspective | Content |
|-------------|---------|
| **Problem** | "세 담당으로 나눠줘" 같은 요청이 서브에이전트로 만들어지지 않아, 위저드 결과가 요청과 다른 단일 에이전트였다(E2E ③ 실패). |
| **Solution** | 위저드 파이프라인에 역할 분담 단계를 넣어 담당별 하위 에이전트 계획(명시 요청 또는 기준 충족 시 제안)을 만들고, 스튜디오 저장 한 번에 하위 에이전트를 먼저 만든 뒤 부모가 참조하게 했다. 하위 결과가 부모에 모두 전달되도록 실행 경로도 고쳤다. |
| **Function/UX Effect** | 삼성전자 요청에서 역할 카드(공시·재무 = DART 3, 시세 = KIS 3, 부모 = 문서생성기) → 저장 1회로 3개 생성, 실패 주입 시 0건. 부모 실행 6분 56초·$0.75로 Word 보고서에 매출액 333.6조·영업이익 43.6조·자산/부채/자본총계와 일봉 시세가 들어갔다. 의도 판단 LLM 이 실패하면 빈 추천으로 넘어가지 않고 [다시 시도] 카드를 띄운다. |
| **Core Value** | 자연어로 "나눠서 일하는 에이전트"를 요청하면 실제로 그 구조로 만들어지고 실행된다. 단순 요청(규정 상담)과 논스톱 경로는 결과가 바뀌지 않는다. |

---

## 1.4 Success Criteria Final Status

| # | Criteria | Status | Evidence |
|---|---------|:------:|----------|
| SC-1 | 삼성전자 요청 → 하위 2(DART/KIS) + 부모 결과물 도구 | ✅ | API 실측 role_plan explicit, 화면 역할 카드 확인 |
| SC-2 | 저장 1회로 하위 2 + 부모, 실패 주입 시 0건 | ✅ | DB: 하위 2(private, "부모 · 담당") + 부모 sub_agent 2 / 실패 주입 422·고아 0 / 세션 경계 테스트 |
| SC-3 | 부모가 하위에 위임, 보고서에 재무·시세 수치 | ✅ | 1차 재무 누락 → 하위 결과 전체 전달 수정 후 run 3517b3c1 SUCCESS. 당기순이익만 절단 누락 |
| SC-4 | 규정 상담 → 역할 단계 생략, 결과 불변 | ✅ | roles skipped "역할 분담 요청 없음" |
| SC-5 | 담당 언급 없는 요청 → 제안, [나누지 않기] = 기존 | ✅ | suggested 2담당 → roles=[] → 도구 7개 그대로 |
| SC-6 | 4담당 → 3개 + 이유 | ✅ | 3담당 + note |

**Success Rate**: 6/6 (100%)

## 1.5 Decision Record Summary

| Source | Decision | Followed? | Outcome |
|--------|----------|:---------:|---------|
| Plan | 위저드 먼저, 새 하위 생성 후 참조 | ✅ | 위저드 → 스튜디오 → 저장 흐름에 자연스럽게 얹힘 |
| Plan | 명시 요청은 계획, 나머지는 제안(결과물 제외 도구 3↑ + 출처 2↑) | ✅ | SC-4·5 회귀 없음 |
| Plan | 결과물 도구는 부모 | ✅ (+문서 검색) | Check G-1 로 문서 검색 도구도 부모 전용 |
| Plan | 하위 지침은 계획 LLM 1회 | ✅ | 경량 모델로도 2·3담당 계획 정상(Design v0.2 반영) |
| Design | C안: 파이프라인 ROLES 단계 + new_sub_agents 재귀 1단 | ✅ | 같은 세션 롤백으로 고아 0 |
| Design | 논스톱도 new_sub_agents | ❌ (의도적 편차) | 논스톱 회귀 잠금 유지를 위해 ROLES 위저드 전용 |
| Do(사용자) | SC-3 하위 결과 누락을 이번 사이클에서 수정 | ✅ | 재무 수치 복구, 비용 증가(아래 5.1) |
| Do(사용자) | 의도 판단 실패 A안(멈추고 다시 시도) | ✅ | 위저드에서만 intent_failed |

---

## 2. Related Documents

| Phase | Document | Status |
|-------|----------|--------|
| Plan | [wizard-role-subagents.plan.md](wizard-role-subagents.plan.md) | ✅ v0.2 |
| Design | [wizard-role-subagents.design.md](wizard-role-subagents.design.md) | ✅ v0.2 (§12 구현 반영) |
| Check | [wizard-role-subagents.analysis.md](wizard-role-subagents.analysis.md) | ✅ v0.2 |
| 출발점 | [nl-agent-builder-e2e-2026-12-05.md](../../../03-analysis/nl-agent-builder-e2e-2026-12-05.md) P1-2 | 참조 |

---

## 3. Completed Items

### 3.1 기능

| 영역 | 내용 |
|------|------|
| domain | `roles.py`(RoleSplitPolicy·RoleDraft·RolePlan: 명시/제안/생략 판정, 검증·담당 3개·도구 10개 상한, 하위 이름, 부모 지침 "## 담당 위임" 부록), `stages.py` ROLES, `policies.py` 논스톱 ROLES 제외·`halts_on_intent_failure`, `interfaces.py` RolePlannerPort |
| infrastructure | `role_planner.py` LLMRolePlanner(시간 초과·실패·파싱 오류 → degraded)·NullRolePlanner |
| application | 파이프라인 ROLES 실행·roles_proposed 정지·에코 재검증·부모 도구로 프롬프트, `intent_failed` 정지, compose appendix, CreateAgentUseCase `new_sub_agents`(상한 선검사·하위 먼저 생성·참조), `sub_agent_result.py`(하위 워커 산출 전부 전달) |
| API | 파이프라인 요청 `roles_decided`·`roles`, 응답 `roles_proposed`·`intent_failed`·`role_plan`, 생성 요청 `new_sub_agents`(최대 3) |
| front | 위저드 RolesStep(빼기·나누지 않기·이대로 진행)·진행바 역할 분담·의도 실패 카드, 스튜디오 "저장 시 생성" 초안 목록·빼기, 선택 창 상한에 초안 포함, 저장 payload |

### 3.3 Deliverables

| Deliverable | Location |
|-------------|----------|
| 백엔드 | `idt/src/domain/agent_create_pipeline/roles.py` 외 13파일 |
| 프론트 | `idt_front/src/pages/AgentCreateEntryPage/components/RolesStep.tsx`, `components/agent-builder/NewSubAgentDraftList.tsx` 외 9파일 |
| 테스트 | 백엔드 신규 9파일(roles·role_planner·use_case_roles·intent_failed·router_roles·new_sub_agents·tx·sub_agent_result) + 기존 갱신, 프론트 신규 RolesStep + 6파일 보강 |
| 문서 | Plan v0.2 · Design v0.2 · Analysis v0.2 · 이 보고서 |

---

## 4. Incomplete Items

### 4.1 Carried Over

| Item | Reason |
|------|--------|
| 하위 결과 이어 붙인 길이 상한(A-1) | 부모 입력 토큰 증가 가능 — 실측 1건으로는 판단 근거 부족 |
| 하위 생성 시 viewer_role 전달(G-7) | 관리자 KB·그래프 권한이 하위에 적용 안 됨 — 일반 사용자 영향 없음 |
| `mcp_{server}` 출처 인식(G-5) | 현재 카탈로그 표기는 `mcp:` 접두 |
| 편집 저장에 new_sub_agents 없음 테스트(F-6) | 코드상 생성 분기에만 있음 |
| 실측 중 발견(범위 밖) | ① 도구 선택기가 서버 id/짧은 이름을 돌려 추천 전부 버려짐(empty_selection) ② 추천 도구가 실행마다 달라 재무·기업 조회·문서생성기 누락(P1-4) ③ 그 구성에서 변환 도구가 하위로, 미배정 수집 도구는 부모에 남음 ④ 당기순이익 절단(하위 간 참고자료 4000자) |

---

## 5. Quality Metrics

### 5.1 Final Analysis Results

| Metric | Result |
|--------|--------|
| Match Rate | 96.3% (Structural 97 · Functional 96 · Contract 98 · Runtime 95) |
| 백엔드 전체 회귀 | 15,943 passed / 56 failed — 55건 master 동일, 신규 1건(tool_selection 소비자 선언) 수정 |
| 파이프라인·역할·저장 | 215 passed |
| 프론트 변경 영역 | 943 passed (빌더 페이지는 부하 시 5초 시간 초과, 제한 완화 시 46/46) |
| tsc / eslint | 212 = master, 새 위반 0 |
| 실행 비용 | 역할 분담 부모 실행 $0.75·6분 56초 (E2E 단일 에이전트 기준선 $0.58·약 2분) |

### 5.2 Resolved Issues

| Issue | Resolution |
|-------|------------|
| 하위가 마지막 메시지 1개만 반환해 재무 수치 누락 | 워커 산출 전부를 워커별 최신 순으로 전달 |
| 의도 판단 LLM 실패 시 조용히 진행 | 위저드 intent_failed 정지 + 다시 시도 |
| G-1 KB 붙인 위저드에서 하위가 KB 없는 검색 도구 | 문서 검색 도구 부모 전용 |
| G-6 담당별 도구 11개↑ → 응답 500/저장 422 | 10개로 자르고 나머지 부모 |
| G-8 초안이 선택 창 상한에 안 잡힘 | reservedCount 로 합산 |

---

## 6. Lessons Learned

### 6.1 Keep
- 실제 실행 결과물(보고서 docx)까지 열어 수치를 확인한 것이 SC-3 결함(하위 결과 1개 전달)을 찾았다. 실행 성공 여부만 보면 놓쳤다.
- 실패 주입으로 롤백을 실측(422·고아 0)해 TestClient 테스트 부재를 보완했다.

### 6.2 Problem
- OpenAI 크레딧 소진으로 실측이 끊겼고, 의도 판단 실패가 화면에서 조용히 넘어가는 문제가 그때 드러났다.
- worktree 프론트를 띄울 때 junction 으로 공유한 vite 캐시를 사용자 5173 서버와 서로 덮어써 탭이 멈췄다. localhost 탭은 렌더러를 공유해 함께 멈췄다.
- `ruff --fix --select I001` 도 큰 import 블록 전체를 재정렬했다.

### 6.3 Try
- worktree 화면 확인 런처에 `cacheDir` 분리를 기본으로 넣고 `[::1]` 주소로 연다.
- 사용자 백엔드가 8000 에 떠 있으면 worktree 백엔드는 다른 포트(8020)로 띄운다.
- import 정렬은 바뀐 줄만 손으로.

---

## 8. Next Steps

### 8.1 Immediate
- [ ] 커밋·PR — 백엔드 응답 필드와 프론트가 함께 바뀌므로 **한 PR**로 (module-2·4 동시 머지)
- [ ] 문서(plan·design·analysis·report)는 archive PR 로 분리
- [ ] 배포 시 마이그레이션 없음, 백엔드 → 프론트 순서

### 8.2 Next PDCA Cycle 후보

| Item | Priority |
|------|----------|
| P1-4 도구 추천 누락·형식 오류(empty_selection) | High — 역할 분담 품질이 추천 도구에 달려 있음 |
| 하위 결과 길이 상한·하위 간 참고자료 절단 | Medium |
| builder-doc-type-guard(P1-3) PR #259 마무리 | 진행 중 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 1.0 | 2026-12-07 | 완료 보고서 | 배상규 |
