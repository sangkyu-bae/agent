# kb-scope-publish-sync Design Document

> **Summary**: `KnowledgeBaseUseCase.update_scope` 로 KB 범위를 바꾸고(`kb-` 자동 생성 컬렉션 권한 동반), 좁히기는 KB 를 쓰는 에이전트 조회 포트로 막는다. 에이전트 공개가 KB 범위로 막히면 `ValueError` 를 상속한 구조화 오류(409 — 기존 상태 유지, `KB_SCOPE_TOO_NARROW`)를 내고, 공개 모달이 확인 후 KB 를 넓혀 다시 공개한다. (C안)
>
> **Project**: sangplusbot (idt + idt_front)
> **Author**: 배상규
> **Date**: 2026-12-05
> **Status**: v0.3
> **Planning Doc**: [kb-scope-publish-sync.plan.md](../../01-plan/features/kb-scope-publish-sync.plan.md)

---

## Context Anchor

| Key | Value |
|-----|-------|
| **WHY** | 빌더에서 만든 KB가 항상 개인 범위라 그 KB를 쓰는 에이전트를 부서에 공개할 수 없고, 화면에서 풀 방법이 없다 |
| **WHO** | P2 KB 운영자·에이전트 소유자 — 빌더로 에이전트와 KB를 만들어 부서에 배포하는 사람 |
| **RISK** | 범위 좁히기가 이미 공개된 에이전트·다른 사용자 검색을 깨뜨림 → 더 넓게 공개된 에이전트가 쓰면 막는다. 공유 컬렉션 권한을 잘못 바꿔 다른 KB 노출이 바뀜 → `kb-` 자동 생성 컬렉션만 함께 바꾼다 |
| **SUCCESS** | 빌더 KB를 붙인 에이전트를 공개 모달에서 확인 한 번으로 부서 공개 성공, KB 상세에서 범위 변경, 좁히기 차단 시 에이전트 목록 표시, 권한 없는 사용자 403, 공유 컬렉션 권한 불변 |
| **SCOPE** | KB 범위 변경 도메인 규칙·UseCase·API → KB 사용 에이전트 조회 → 에이전트 공개 구조화 오류 → 프론트 KB 상세 범위 변경·공개 모달 확인창 |

---

## 1. Overview

### 1.1 Design Goals

- KB 범위 변경을 소유자·ADMIN 이 화면에서 한다(넓히기·좁히기).
- 에이전트 공개가 KB 로 막히면 공개 모달 안에서 확인 한 번으로 풀린다.
- 기존 API 응답·오류 메시지·컬렉션 공유 구조를 깨지 않는다.

### 1.2 Design Principles

- 규칙(권한·부서·좁히기 판정)은 domain 순수 함수, 조회·트랜잭션은 UseCase.
- knowledge_base → agent_builder 저장소 직접 의존은 포트로 끊는다.
- 사람이 확정: 공개 모달은 확인 없이 KB 를 바꾸지 않는다.
- 오류 형식은 기존 `TOOL_ACCESS_DENIED` 선례(`{code, message, ...}`)를 따른다.

---

## 2. Architecture Options

### 2.0 Architecture Comparison

| 항목 | A. 최소 변경 | B. 깔끔한 분리 | **C. 절충 (선택)** |
|---|---|---|---|
| 범위 변경 | KB UseCase 메서드 | 전용 UseCase | KB UseCase 메서드 |
| 규칙 | UseCase 안 | 새 정책 클래스 | `KnowledgeBasePolicy` 순수 함수 |
| 사용 에이전트 조회 | KB 저장소가 에이전트 테이블 JOIN | 포트 + 서비스 | 포트 1 + infra 구현 1 |
| 공개 409 | 문자열 파싱 | 새 응답 스키마 | `ValueError` 상속 예외 + 구조화 detail |
| 프론트 | 문자열 파싱 | 모달·훅·서비스 다수 | `KbScopeCard` + 공개 모달 확인 단계 |

**선택**: C — 사용자 선택(2026-12-05).

### 2.1 Component Diagram

```
[KB 상세] KbScopeCard ── PATCH /knowledge-bases/{id}/scope ──▶ KnowledgeBaseUseCase.update_scope
                                                                ├─ KnowledgeBasePolicy.validate_scope_change (권한·부서)
                                                                ├─ KbAgentUsageReader.find_agents_using_kb  (포트, 좁히기일 때만)
                                                                ├─ KnowledgeBasePolicy.narrowing_blockers   (순수)
                                                                ├─ kb_repo.update_scope
                                                                └─ perm_repo.update_scope (kb- 자동 생성 컬렉션만)

[공개 모달] PublishAgentModal ── PATCH /agents/{id} {visibility}
      └─ 409 KB_SCOPE_TOO_NARROW {kbs[], required_scope, target_department_id}
           └─ 확인 → kbs 마다 PATCH /knowledge-bases/{id}/scope → 공개 재시도
UpdateAgentUseCase._validate_visibility_scope ── raise KbScopeTooNarrowError(ValueError)
```

### 2.2 Data Flow — 범위 변경

```
요청 {scope, department_id?}
 → KB 조회(없으면 404) → 권한(소유자·ADMIN, 아니면 403)
 → validate_scope_change: DEPARTMENT 면 부서 필수·요청자 소속, 아니면 department_id=None
 → 같은 범위·같은 부서면 그대로 반환
 → 좁히기(등급 하락)면 사용 에이전트 조회 → blockers 있으면 409 {agents[]}
 → kb_repo.update_scope → (kb- 컬렉션이면) perm_repo.update_scope → 로그 → 갱신된 KB 반환
```

### 2.3 Data Flow — 공개 확인창

```
공개 PATCH → 409 code=KB_SCOPE_TOO_NARROW
 → kbs 중 can_change=false 가 하나라도 있으면: 안내만("소유자에게 범위 변경을 요청하세요" + 이름)
 → 모두 can_change: 확인창("연결된 KB n개를 '{부서/전체}'로 넓힐까요?" + 이름)
     · required_scope=DEPARTMENT 이고 target_department_id 없으면 확인창 안에 부서 선택
 → 확인 → KB 마다 범위 PATCH(순차) → 공개 PATCH 재시도 → 성공 닫기
 → 중간 실패: 오류 표시, 이미 바꾼 KB 는 그대로(사용자가 KB 상세에서 되돌릴 수 있음)
```

### 2.4 Dependencies

| Component | Depends On | Purpose |
|---|---|---|
| `KnowledgeBasePolicy.narrowing_blockers` | `agent_builder.policies.VisibilityPolicy` (domain↔domain) | 범위 → 최대 공개 범위 |
| `KnowledgeBaseUseCase` | `KbAgentUsageReaderInterface`, `CollectionPermissionRepositoryInterface` | 조회·동반 변경 |
| `UpdateAgentUseCase` | `KnowledgeBasePolicy.can_manage_settings_ref` | can_change 계산 |

---

## 3. Data Model

### 3.1 Domain 추가

`src/domain/knowledge_base/interfaces.py`

```python
@dataclass(frozen=True)
class KbAgentRef:
    agent_id: str
    name: str
    visibility: str      # private|department|public
    user_id: str         # 에이전트 소유자

class KbAgentUsageReaderInterface(ABC):
    @abstractmethod
    async def find_agents_using_kb(self, kb_id: str, request_id: str) -> list[KbAgentRef]:
        """status=active 에이전트 중 agent_tool.tool_config.kb_id == kb_id (중복 제거)."""

class KnowledgeBaseRepositoryInterface:
    @abstractmethod
    async def update_scope(self, kb_id: str, scope: CollectionScope,
                           department_id: str | None, request_id: str) -> None: ...
```

`src/domain/knowledge_base/policy.py` (`KnowledgeBasePolicy` 에 추가)

```python
SCOPE_RANK = {PERSONAL: 0, DEPARTMENT: 1, PUBLIC: 2}

@staticmethod
def can_manage_settings_ref(user_id: int | None, role: UserRole, kb) -> bool:
    """User 엔티티 없는 호출자용 — can_manage_settings 와 같은 규칙."""

@staticmethod
def validate_scope_change(new_scope, department_id, user_dept_ids) -> str | None:
    """validate_scope 재사용. DEPARTMENT 가 아니면 None(부서 비움) 반환."""

@staticmethod
def is_narrowing(old: CollectionScope, new: CollectionScope) -> bool

@staticmethod
def narrowing_blockers(new_scope, agents: list[KbAgentRef]) -> list[KbAgentRef]:
    """VisibilityPolicy.max_visibility_for_scopes([new]) 보다 넓게 공개된 에이전트."""
```

`src/domain/knowledge_base/errors.py` (신규)

```python
class KbScopeNarrowingBlockedError(Exception):
    def __init__(self, kb_id: str, agents: list[KbAgentRef]): ...

class KbScopeTooNarrowError(ValueError):
    """에이전트 공개가 KB 범위로 막힘(409). ValueError 상속 — 기존 except ValueError 호환.
    str(e) 는 기존 문구 그대로."""
    def __init__(self, message: str, *, requested: str, max_visibility: str,
                 required_scope: str, target_department_id: str | None,
                 kbs: list[dict]): ...
```

- 등급: PERSONAL < DEPARTMENT < PUBLIC. 같은 등급의 부서만 바뀌는 것은 좁히기 아님(부서 일치 검사는 범위 밖).
- `required_scope`: private→PERSONAL, department→DEPARTMENT, public→PUBLIC (프론트 `scopeForVisibility` 와 같은 표).

### 3.2 DB

마이그레이션 없음. UPDATE 대상: `knowledge_base.scope·department_id·updated_at`, (kb- 컬렉션만) `collection_permissions.scope·department_id`.

사용 에이전트 조회(infra `src/infrastructure/knowledge_base/agent_usage_reader.py`):

```python
select(AgentDefinitionModel.id, .name, .visibility, .user_id)
  .join(AgentToolModel, AgentToolModel.agent_id == AgentDefinitionModel.id)
  .where(AgentDefinitionModel.status == "active",
         AgentToolModel.tool_config["kb_id"].as_string() == kb_id)
  .distinct()
```
SQLite(테스트)·MySQL 모두 JSON 경로 표현으로 동작 — module-5 에서 로컬 MySQL 로 확인.

---

## 4. API Specification

### 4.1 Endpoint List

| Method | Path | 설명 |
|---|---|---|
| PATCH | `/api/v1/knowledge-bases/{kb_id}/scope` | **신규** — KB 범위 변경 |
| PATCH | `/api/v1/agents/{agent_id}` | 기존 — KB 범위로 막히면 409 detail 구조화 |

### 4.2 PATCH `/knowledge-bases/{kb_id}/scope`

요청
```json
{ "scope": "DEPARTMENT", "department_id": "dept-1" }
```
응답 200: 기존 `KbInfoResponse`(갱신 값).

| 상태 | 조건 | detail |
|---|---|---|
| 403 | 소유자·ADMIN 아님 | 문자열 |
| 404 | KB 없음 | 문자열 |
| 409 | 좁히기 차단 | `{"code": "KB_SCOPE_NARROWING_BLOCKED", "message": "더 넓게 공개된 에이전트가 이 KB를 사용합니다", "agents": [{"agent_id", "name", "visibility", "owned": bool}]}` — 남의 에이전트도 `agent_id`·이름·공개 범위는 보이고 `owned=false`, 소유자 id 는 노출하지 않음 |
| 422 | 부서 누락·미소속 → 문자열(`_raise_http`). 알 수 없는 scope 값 → Pydantic 검증 422(배열 detail) | |

### 4.3 PATCH `/agents/{agent_id}` 409 (변경)

> v0.2: 기존 `save_error_http_exception` 이 "최대 허용" 문구를 **409** 로 내고 있었다(설계 v0.1 은 422 로 잘못 적음). 상태 코드는 409 그대로 두고 detail 만 구조화한다. KB 아닌 컬렉션 워커로 막히면 기존처럼 문자열 409.

```json
{
  "detail": {
    "code": "KB_SCOPE_TOO_NARROW",
    "message": "컬렉션 scope 제한으로 visibility를 'department'로 설정할 수 없습니다. 최대 허용: 'private'",
    "requested_visibility": "department",
    "max_visibility": "private",
    "required_scope": "DEPARTMENT",
    "target_department_id": "dept-1",
    "kbs": [{"kb_id": "...", "name": "...", "scope": "PERSONAL", "can_change": true}]
  }
}
```
- `kbs` 는 KB 워커 중 `required_scope` 보다 낮은 KB 만. 컬렉션(kb_id 없는) 워커 때문에 막히면 기존처럼 문자열 409(이번 범위 밖).
- `target_department_id` = 요청 `department_id` 또는 에이전트 `department_id`(없으면 null).
- `message` 는 기존 문구 그대로 — 프론트 `ApiError.message` 로 표시되던 곳은 그대로 보인다.

---

## 5. UI/UX Design

### 5.1 KB 상세 — `KbScopeCard` (신규, `components/knowledge-base/`)

- 위치: `KbChunkingSettingsCard` 위.
- 표시: 현재 범위 배지 + (DEPARTMENT 면) 부서 이름(`authStore` 의 `user.departments` 에서 찾음).
- 소유자(`kb.owner_id === 현재 사용자`)·ADMIN 에게만 "공개 범위 변경" 버튼 → 모달(PERSONAL/DEPARTMENT/PUBLIC 라디오, DEPARTMENT 면 부서 select — **내 소속 부서**(`user.departments`). ADMIN 이 소속 밖 부서로 바꾸는 일은 API 로만(화면 미지원, v0.3 결정).
- 409 면 모달 안에 "이 KB를 쓰는 에이전트가 더 넓게 공개돼 있어 좁힐 수 없습니다" + 에이전트 목록(이름·공개 범위).
- 성공 시 KB 상세·목록 쿼리 무효화.

### 5.2 공개 모달 — `PublishAgentModal` 확인 단계

- 공개 실패가 `ApiError.code === 'KB_SCOPE_TOO_NARROW'` 이면 모달 안 단계 전환:
  - 모두 `can_change`: "연결된 지식베이스 {n}개를 '{부서 공개/전체 공개}' 범위로 넓혀야 공개할 수 있습니다." + KB 이름 목록 + [넓히고 공개] [취소]. `required_scope=DEPARTMENT` 이고 `target_department_id` 가 null 이면 부서 select 추가.
  - 하나라도 `!can_change`: "다른 사용자의 지식베이스가 연결돼 있어 공개할 수 없습니다. 소유자에게 범위 변경을 요청하세요." + 이름 목록, [닫기].
- [넓히고 공개] → 순차 범위 PATCH → 공개 재시도 → 성공 닫기. 실패 시 오류 문구.
- 그 밖의 오류는 기존 처리 그대로.

### 5.3 Component List

| Component | Location | 변경 |
|---|---|---|
| `KbScopeCard` | `components/knowledge-base/KbScopeCard.tsx` | 신규 |
| `KnowledgeBaseDetailPage` | `pages/KnowledgeBaseDetailPage/index.tsx` | 카드 배치 |
| `PublishAgentModal` | `components/agent-store/PublishAgentModal.tsx` | 확인 단계 |
| 타입 | `types/knowledgeBase.ts` | `UpdateKbScopeRequest`, `KbScopeTooNarrowDetail`, `KbScopeNarrowingBlockedDetail`, 코드 상수 |
| 서비스·훅 | `services/knowledgeBaseService.ts`, `hooks/useKnowledgeBases.ts`(실제 파일명 Do 에서 확인) | `updateKbScope`, `useUpdateKbScope` |
| 상수 | `constants/api.ts` | `KNOWLEDGE_BASE_SCOPE(kbId)` |

### 5.4 Page UI Checklist

- [ ] KB 상세: 범위 배지, 소유자만 변경 버튼, 부서 select, 409 에이전트 목록
- [ ] 공개 모달: KB 확인 단계(이름 목록·넓히고 공개), 남의 KB 안내, 부서 선택(필요 시)

---

## 6. Error Handling

| 상황 | 처리 |
|---|---|
| 범위 변경 중 컬렉션 권한 UPDATE 실패 | 예외 전파 → 요청 세션 롤백(KB 범위도 원복) |
| kb- 컬렉션인데 권한 행 없음 | 경고 로그 후 KB 만 변경(권한 행이 없으면 바꿀 대상도 없음) |
| 사용 에이전트 조회 실패 | 예외 전파(좁히기는 판정 없이 허용하지 않음 — fail-closed) |
| 공개 확인 중 일부 KB 변경 실패 | 모달 오류 표시, 바뀐 KB 는 유지 |
| ADMIN 의 부서 지정 | API 는 소속과 무관하게 지정 가능(읽기 권한의 ADMIN 예외와 같음, 없는 부서 id 면 DB FK 오류). 화면은 소속 부서만 보여 준다 |
| 같은 범위·같은 부서 재저장 | 부서 검증 전에 그대로 반환(소속이 빠져도 422 아님, Act-1 G-6) |
| 소속 부서 0개에서 부서 공개 확인 | 공개 모달에 "소속 부서가 없어 넓힐 수 없습니다" 안내, 진행 버튼 비활성(Act-1 G-4) |

로그: `logger.info("KnowledgeBase scope changed", request_id, kb_id, before, after, department_id, collection_synced)`.

## 7. Security Considerations

- 범위 변경 권한은 소유자·ADMIN(`can_manage_settings`) — 문서 업로드 권한자(부서원)는 바꿀 수 없다.
- 409 응답의 남의 에이전트는 `agent_id`·이름·공개 범위만(소유자 id 미노출, `owned=false`).
- 409 `kbs` 는 이미 요청자가 읽기 권한을 통과한 KB 만 포함(`_resolve_kbs` 이후).

---

## 8. Test Plan

### 8.1 백엔드

| # | 대상 | 기대 |
|---|---|---|
| T-1 | `validate_scope_change` | DEPARTMENT 부서 누락·미소속 ValueError, PERSONAL/PUBLIC 은 부서 None |
| T-2 | `is_narrowing`·`narrowing_blockers` | 등급 비교, PUBLIC→DEPARTMENT 는 public 에이전트만 막음, 같은 등급 부서 변경은 좁히기 아님 |
| T-3 | `can_manage_settings_ref` | 소유자·ADMIN true, 그 외 false |
| T-4 | UseCase 넓히기 | KB 범위 변경, kb- 컬렉션 권한 동반, 공유 컬렉션 불변 |
| T-5 | UseCase 좁히기 차단 | 409 예외에 에이전트 목록, 저장 안 함 |
| T-6 | UseCase 좁히기 허용 | 사용 에이전트가 모두 새 범위 이하면 변경 |
| T-7 | UseCase 권한 | 남 → PermissionError, 같은 값 → 변경 없음 |
| T-8 | 컬렉션 권한 UPDATE 실패 | 예외 전파 |
| T-9 | 사용 에이전트 조회(SQLite) | active 만, 여러 워커 중복 제거, 다른 kb_id 제외 |
| T-10 | 라우터 | 200·403·404·409(구조화)·422 |
| T-11 | `UpdateAgentUseCase` | KB 로 막히면 `KbScopeTooNarrowError`(ValueError 이기도 함), kbs·can_change·required_scope·target_department_id. 컬렉션 워커로 막히면 일반 ValueError |
| T-12 | 에이전트 라우터 | 409 detail 구조화, message 는 기존 문구, 일반 ValueError 는 문자열 409 그대로 |
| T-13 | 기존 테스트 | `match="최대 허용"` 단언은 ValueError 상속이라 수정 없이 통과 |

### 8.2 프론트

| # | 대상 |
|---|---|
| F-1 | KbScopeCard: 소유자만 버튼, 범위 변경 요청 본문, 부서 필수 |
| F-2 | KbScopeCard: 409 에이전트 목록 표시 |
| F-3 | 공개 모달: 409 KB_SCOPE_TOO_NARROW → 확인 → 범위 PATCH → 공개 재시도 성공 |
| F-4 | 공개 모달: 남의 KB 안내만, 범위 PATCH 호출 없음 |
| F-5 | 공개 모달: 부서 미정이면 부서 선택 후 진행 |

### 8.3 로컬 E2E (module-5)

빌더에서 KB 빠른 구성으로 에이전트 생성 → 공개 모달 부서 공개 → 409 → 확인창 → 성공. KB 상세에서 개인으로 좁히기 → 409 목록. MySQL JSON 조회 확인.

---

## 9. Clean Architecture — Layer Assignment

| Component | Layer | Location |
|---|---|---|
| `KbAgentRef`, `KbAgentUsageReaderInterface`, `update_scope` 인터페이스 | Domain | `domain/knowledge_base/interfaces.py` |
| 정책 함수 4개 | Domain | `domain/knowledge_base/policy.py` |
| 예외 2개 | Domain | `domain/knowledge_base/errors.py` |
| `update_scope` UseCase | Application | `application/knowledge_base/use_case.py` |
| 구조화 오류 발생 | Application | `application/agent_builder/update_agent_use_case.py` |
| `update_scope` 저장, 사용 에이전트 조회 | Infrastructure | `infrastructure/knowledge_base/repository.py`, `agent_usage_reader.py`(신규) |
| PATCH `/scope`, 409 매핑 | Interface | `knowledge_base_router.py`, `agent_builder_router.py` |
| DI | Interface | `api/main.py` (KB UseCase 팩토리에 reader·perm_repo) |

## 10. Coding Convention Reference

- 한 UseCase 한 세션: KB 팩토리의 같은 `session` 으로 reader·perm_repo 조립. Repository 내부 commit 금지.
- 함수 40줄·if 2단계. `update_scope` 는 `_ensure_narrowing_allowed`·`_sync_collection_permission` 헬퍼로 나눈다.
- 프론트 코드 상수(`KB_SCOPE_TOO_NARROW` 등)는 `src/types/knowledgeBase.ts`. MSW `formData()` 금지.

---

## 11. Implementation Guide

### 11.1 File Structure

```
idt/
  src/domain/knowledge_base/{interfaces.py, policy.py}          (수정)
  src/domain/knowledge_base/errors.py                           (신규)
  src/application/knowledge_base/use_case.py                    (update_scope)
  src/application/agent_builder/update_agent_use_case.py        (구조화 오류)
  src/infrastructure/knowledge_base/repository.py               (update_scope)
  src/infrastructure/knowledge_base/agent_usage_reader.py       (신규)
  src/api/routes/knowledge_base_router.py                       (PATCH /scope, 409)
  src/api/routes/agent_builder_router.py                        (409 매핑)
  src/api/main.py                                               (DI)
  tests/domain/knowledge_base/test_scope_change_policy.py       (신규)
  tests/application/knowledge_base/test_update_scope.py         (신규)
  tests/infrastructure/knowledge_base/test_agent_usage_reader.py (신규)
  + 라우터·UpdateAgentUseCase 테스트 보강
idt_front/src/
  types/knowledgeBase.ts, constants/api.ts, services·hooks(KB)
  components/knowledge-base/KbScopeCard.tsx (+test)
  pages/KnowledgeBaseDetailPage/index.tsx
  components/agent-store/PublishAgentModal.tsx (+test)
  __tests__/mocks (KB scope 핸들러)
```

### 11.2 Implementation Order

1. [ ] domain: 정책 함수·포트·예외 (T-1~3)
2. [ ] infra: `update_scope`, 사용 에이전트 조회 (T-9)
3. [ ] UseCase `update_scope` + 라우터 + DI (T-4~8, T-10)
4. [ ] 에이전트 공개 구조화 오류 (T-11~13)
5. [ ] 프론트 계약·KbScopeCard·공개 모달 (F-1~5)
6. [ ] 로컬 E2E

### 11.3 Session Guide

#### Module Map

| Module | Scope Key | Description | Estimated |
|---|---|---|:-:|
| 도메인 규칙 | `module-1` | 정책 함수 4·포트·예외 | ~150줄 |
| KB 범위 변경 API | `module-2` | 저장소·사용 에이전트 조회·UseCase·라우터·DI | ~300줄 |
| 공개 구조화 오류 | `module-3` | UpdateAgentUseCase·라우터 409 | ~120줄 |
| 프론트 | `module-4` | 계약·KbScopeCard·공개 모달 확인 단계 | ~350줄 |
| 로컬 E2E | `module-5` | 화면·MySQL JSON 조회 | 실측 |

#### Recommended Session Plan

| Session | Scope | 비고 |
|---|---|---|
| 1 | `--scope module-1,module-2,module-3` | 백엔드 완결, 전체 pytest(백그라운드) |
| 2 | `--scope module-4` | 계약 동기화, 프론트 회귀 `--no-file-parallelism` |
| 3 | `--scope module-5` | 서버는 사용자 기동 |

---

## Version History

| Version | Date | Changes | Author |
|---------|------|---------|--------|
| 0.1 | 2026-12-05 | 최초 작성 — C안 | 배상규 |
| 0.3 | 2026-12-06 | Check 반영 — 화면 부서 선택은 소속 부서만(ADMIN 소속 밖은 API), 409 남의 에이전트 agent_id 노출 명시, 잘못된 scope 는 Pydantic 422, 같은 값 판정 우선, 소속 부서 0개 안내 | 배상규 |
| 0.2 | 2026-12-05 | Do 반영 — 공개 막힘은 기존 409 유지(v0.1 의 422 정정), ADMIN 부서 지정 허용, 미사용 `_lookup_kb_scopes` 제거 | 배상규 |
