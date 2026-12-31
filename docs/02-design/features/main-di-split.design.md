# main-di-split 설계서

> **요약**: 공용 조립 함수를 역할별 5개 파일로 나누고, 그 위에 KB·RAGAS·Agent Builder 조립을 옮긴다.
>
> **프로젝트**: sangplusbot (백엔드 `idt/`)
> **작성자**: 배상규
> **작성일**: 2026-12-30
> **상태**: 초안 (v0.2)
> **계획서**: [main-di-split.plan.md](../../01-plan/features/main-di-split.plan.md)
> **선택한 설계안**: C. 역할별 분리

---

## 컨텍스트 앵커 (Context Anchor)

| 항목 | 값 |
|------|----|
| **WHY** | `main.py` 한 파일에 조립이 몰려 있고, 공용 함수까지 그 안에 있어 분리가 막혀 있다. |
| **WHO** | 백엔드 개발자. 청크 조회·삭제 API 수정은 문서를 관리하는 사용자에게도 영향이 있다. |
| **RISK** | 전역 변수를 옮기다 `None`으로 굳는 것, 라우터 순서가 바뀌는 것, 소스를 읽는 테스트가 깨지는 것. |
| **SUCCESS** | 라우트·의존성 등록이 분리 전과 같고, 새 테스트 실패가 0건이며, `main.py`가 5,900줄 이하다. |
| **SCOPE** | M1 클라이언트 수정 → M2 공용부 → M3 KB → M4 RAGAS → M5 Agent Builder → M6 재발 방지 |

---

## 1. 개요

### 1.1 설계 목표

1. `*_di.py`가 `main.py`를 import하지 않고도 조립할 수 있게 한다.
2. 코드 이동(M2~M5)에서는 HTTP 동작이 바뀌지 않는다.
3. 다음 사이클에서 나머지 도메인도 같은 방식으로 옮길 수 있다.

### 1.2 설계 원칙

- **의존은 한 방향**: 도메인 → runtime → llm → pii → core. 거꾸로 import하지 않는다.
- **전역 변수는 소유 모듈만 바꾼다**: 다른 모듈은 getter와 setter만 쓴다.
- **이동과 변경을 섞지 않는다**: 코드 이동, 클라이언트 통합, 반환 형식 변경은 커밋을 나눈다.
- **라우터 등록은 옮기지 않는다**: 순서가 곧 우선순위이므로 `create_app()`에 남긴다.

---

## 2. 아키텍처

### 2.0 설계안 비교

| 기준 | A. 최소 변경 | B. 컨테이너 객체 | **C. 역할별 분리** |
|------|:---:|:---:|:---:|
| 공용부 | `shared_di.py` 1개 | `AppContainer` | 역할별 5개 |
| 유지보수 | 중간 | 높음 | 높음 |
| 작업량·위험 | 낮음 | 높음 | 중간 |
| 기존 `*_di.py` 수정 | 없음 | 9개 | 없음 |

**선택: C** (사용자 결정). A는 500줄 넘는 공용 파일로 시작해 같은 문제가 되풀이된다. B는 기존 조립 파일과 테스트까지 바꿔야 해서 이번 범위를 넘는다.

### 2.1 구성도

```
                         main.py
        (앱·미들웨어·lifespan·라우터 순서·미이동 도메인)
             │             │                │
             ▼             ▼                ▼
   knowledge_base_di    ragas_di     agent_builder_di
             │             │                │
             │             │                ▼
             │             │          agent_run_di
             │             │                │
             └──────┬──────┴────────┬───────┘
                    ▼               ▼
               runtime_di      clients_di
                    │               │
                    ▼               │
                 llm_di             │
                    │               │
                    ▼               │
                 pii_di             │
                    │               │
                    ▼               │
                 core_di ◄──────────┘
```

화살표는 import 방향이다. 상위 파일은 한 단계를 건너뛰어 아래 파일을 직접 import해도 된다.

### 2.2 순환 의존을 피하는 배치

지금 코드에는 역할 이름만 보고 나누면 순환이 생기는 지점이 있다.

```
_pii_llm_factory  → PII 마스커 필요
get_prompt_guard  → get_utility_llm_provider → _pii_llm_factory
```

PII와 프롬프트 가드를 한 파일에 두면 LLM 파일과 서로 import하게 된다. 그래서 **PII는 LLM 아래(`pii_di`), 프롬프트 가드는 LLM 위(`runtime_di`)** 에 둔다.

### 2.3 공용 파일별 담당

옮기면서 다른 파일이 쓰게 되는 함수는 이름 앞의 `_`를 뗀다. 두 가지는 예외다. `_identity_headers`는 `main.py`에 같은 이름의 지역 변수가 있어 `make_identity_headers`로 바꿨다. `_llm_factory`는 지역 변수와 겹치기도 하고 마스킹이 없는 팩토리임을 드러내기 위해 `raw_llm_factory`로 바꿨다.

| 파일 | 옮기는 대상 |
|------|-------------|
| `core_di.py` | `get_app_logger`, `get_extension_hooks`, `mcp_cipher`, `make_identity_headers` |
| `clients_di.py` | (신규) `get_qdrant_client`, `get_es_client`, `get_openai_embedding` |
| `pii_di.py` | `get_pii_masker`, `get_pii_inspector`, `pii_guard_masker`, `pii_tracing_conflict`, `_build_pii_masker` |
| `llm_di.py` | `raw_llm_factory`, `pii_llm_factory`, `get_utility_llm_provider`, 근거 판정 LLM 공급자 2개, `build_search_pipeline_llm_model`과 키 이름 상수 |
| `runtime_di.py` | `get_prompt_guard`, `get_run_tracker`, `get_tracker_cost_calculator`, `get_memory_assembler`, `get_memory_extraction_service`, `get_middleware_provider`, `make_tool_access_resolver`, `assemble_user_auth_context`, 실행 근거·도구 내역 서비스, 분석 스냅샷 정책, 승인 게이트 설정, 테마 적용기, `create_attachment_store`, lifespan 슬롯 4개(§3.2) |

Agent Builder만 쓰는 함수(빈 결과 패턴, 능력 부정 패턴, 문서 양식 보관 경로, 배치 서비스, 승인 저장소, 이미지 블록 빌더)는 공용 파일이 아니라 M5에서 `agent_run_di.py` 또는 `agent_builder_di.py`로 옮긴다.

### 2.4 도메인 파일

| 파일 | 내용 | 진입점 |
|------|------|--------|
| `knowledge_base_di.py` | KB 팩토리 6개 | 기존 `create_*` 함수 유지 |
| `ragas_di.py` | 평가·모델 스윕 | `build_ragas_factories() -> RagasFactories` |
| `agent_run_di.py` | 위키 검색, `ToolFactory`, 문서·엑셀·이미지 생성기, 컴파일러, 실행 UseCase | `build_agent_run() -> AgentRunParts` |
| `agent_builder_di.py` | 생성·수정·삭제·구독·포크·목록 팩토리 | `build_agent_builder_factories() -> AgentBuilderFactories` |

653줄 함수를 그대로 옮기면 큰 함수의 위치만 바뀐다. 실행 조립과 CRUD 팩토리로 파일을 나누고, 실행 조립은 하위 `_build_*` 함수로 쪼갠다.

---

## 3. 상태와 데이터 구조

DB와 엔티티 변경은 없다. 메모리에 두는 앱 수명 객체만 다룬다.

### 3.1 지연 생성 싱글턴

`_app_logger`, `_utility_llm_provider`, `_pii_masker` 등은 만드는 함수와 전역 변수를 같은 파일로 함께 옮긴다. 생성 시점은 바뀌지 않는다.

### 3.2 lifespan이 채우는 슬롯

옮기는 코드가 읽는 4개만 `runtime_di.py`가 소유한다. `_default_llm_model`, `_ingest_use_case` 등 나머지는 이번에 `main.py`에 남긴다.

| 슬롯 | 값을 넣는 곳 |
|------|--------------|
| `_attachment_store` | `lifespan` |
| `_hybrid_search_use_case` | `lifespan` |
| `_routed_retrieval_use_case` | `lifespan` |
| `_supervisor_excel_workflow` | `create_analyze_excel_use_case`, 종료 시 `lifespan` |

```python
# runtime_di.py
_hybrid_search_use_case: HybridSearchUseCase | None = None

def set_hybrid_search_use_case(use_case: HybridSearchUseCase | None) -> None:
    global _hybrid_search_use_case
    _hybrid_search_use_case = use_case

def get_configured_hybrid_search_use_case() -> HybridSearchUseCase:
    if _hybrid_search_use_case is None:
        raise RuntimeError("HybridSearchUseCase not initialized")
    return _hybrid_search_use_case
```

```python
# 금지: import 시점의 None이 그대로 남는다
from src.api.runtime_di import _hybrid_search_use_case
```

예외 문구와 "값이 없을 때" 동작은 기존 함수를 그대로 옮긴다. Agent Builder 조립에는 `_attachment_store or create_attachment_store()`가 있는데, 조립 시점에는 `lifespan` 전이라 항상 새 저장소를 만든다. 두 저장소가 같은 경로를 쓰므로 이 동작도 유지한다.

### 3.3 공유 클라이언트

```python
# clients_di.py
@lru_cache(maxsize=1)
def get_qdrant_client() -> AsyncQdrantClient:
    return AsyncQdrantClient(host=settings.qdrant_host, port=settings.qdrant_port)
```

- **생성 시점**: `create_app()`의 조립 단계에서 한 번 부르고 클로저로 잡는다. 동기 의존성은 스레드 풀에서 실행되므로, 첫 요청에서 만들면 동시에 두 번 생성될 수 있다.
- **종료**: 이번에는 닫지 않는다. 지금도 닫지 않으며, 닫으려면 캐시 초기화와 테스트의 반복 기동까지 다뤄야 한다. 후속 항목으로 남긴다.
- **통합 조건**: 기존 생성 인자가 공용 getter와 같을 때만 바꾼다. 다르면 그대로 두고 이유를 주석에 적는다.

### 3.4 반환 형식

```python
@dataclass(frozen=True)
class AgentBuilderFactories:
    create: Callable[..., Any]
    update: Callable[..., Any]
    run: Callable[..., Any]
    get: Callable[..., Any]
    list_agents: Callable[..., Any]
    delete: Callable[..., Any]
    subscribe: Callable[..., Any]
    fork: Callable[..., Any]
    list_my: Callable[..., Any]
    list_available_sub_agents: Callable[..., Any]
    cost_calculator: Any          # LLM 단가 수정 API와 공유
    build_run_agent_uc: Callable[..., Any]  # 스케줄·RAGAS·시장 분석 등과 공유
```

RAGAS의 11개 반환값도 같은 방식으로 바꾼다. FastAPI가 의존성 시그니처를 읽으므로, 팩토리 함수를 `lambda`나 `partial`로 감싸지 않고 그대로 담는다.

---

## 4. API 명세

추가·변경·삭제하는 엔드포인트는 없다. M1에서 내부 구현이 바뀌는 API는 `doc_browse_router`의 청크 조회(GET 1개)와 문서 삭제(DELETE 2개)이며, 요청·응답 형식은 그대로다.

M1의 변경은 다음과 같다.

```python
# 변경 전: 요청마다 새 클라이언트
def _get_chunks_uc_factory():
    return GetChunksUseCase(qdrant_client=AsyncQdrantClient(...), ...)

# 변경 후: 조립할 때 한 번
_doc_browse_qdrant = get_qdrant_client()

def _get_chunks_uc_factory():
    return GetChunksUseCase(qdrant_client=_doc_browse_qdrant, ...)
```

M1 측정 결과 (2026-12-30, 로컬, 청크 조회 API, 응답 23,938바이트로 동일):

| 조건 | 수정 전 | 수정 후 |
|------|---------|---------|
| 앱 내부 호출, 첫 요청 | 2,802ms | 1,822ms |
| 앱 내부 호출, 이후 6회 | 1,378~2,042ms | 23~419ms |
| 앱 내부 호출, 동시 10건 | 4,150ms | 285ms |
| 실행 중인 서버(`127.0.0.1`), 6회 | 917~1,228ms | 미측정 (머지 후 재기동 필요) |

앞의 세 행은 두 버전을 동시에 실행해 잰 값이라 절대값보다 차이를 본다. `localhost`로 재면 주소 해석에 약 2초가 더해지므로 `127.0.0.1`을 쓴다.

---

## 5. UI/UX 설계

해당 없음. 프론트엔드 변경이 없다.

---

## 6. 오류 처리

| 상황 | 처리 |
|------|------|
| `lifespan` 전에 슬롯을 읽음 | 기존과 같이 `RuntimeError` |
| Qdrant/ES에 연결할 수 없음 | 생성은 성공한다 (2026-12-30, 닫힌 포트로 확인). 따라서 조립 시점에 만들어도 앱 기동을 막지 않는다. |
| 선택 모듈 조립 실패 | 기존과 같이 warning을 남기고 해당 기능만 제외 |
| 순환 import | 앱 기동과 계약 테스트(T-3)에서 실패 |

---

## 7. 보안 고려사항

- **신원 헤더**: `identity_headers`는 도구를 실제로 실행하는 경로에만 넘긴다. 일반 채팅은 도구를 전 사용자 공용 키로 캐시하므로 넘기면 사용자 신원이 섞인다. 기존 docstring을 함께 옮긴다.
- **PII**: `UtilityLLMProvider`에는 지금처럼 `pii_llm_factory`를 넘기고, 컴파일러에는 원본 `llm_factory`를 넘긴다. 뒤바뀌면 마스킹이 빠지거나 두 번 적용된다.
- **권한**: `make_tool_access_resolver`와 확장 훅이 옮긴 뒤에도 같은 UseCase에 들어가는지 배선 테스트로 확인한다.

---

## 8. 테스트 계획

### 8.1 동작 보존 비교

`idt/scripts/dump_app_wiring.py`를 만들어 이동 전후의 결과를 같은 환경에서 비교한다.

| 출력 | 방법 | 확인하는 것 |
|------|------|-------------|
| API 목록과 순서 | `app.openapi()`의 (경로, 메서드, operationId) | 등록 누락, 순서 변경 |
| 라우터 등록 순서 | `main.py`의 `include_router` 호출 (AST) | WebSocket처럼 OpenAPI에 없는 라우터 |
| 의존성 등록 대상 | `app.dependency_overrides` 키의 모듈·이름 | 빠진 의존성 |

- 현재 값은 OpenAPI 경로 287개, 의존성 등록 244개다 (2026-12-30, 로컬 `.env` 기준).
- 킬스위치에 따라 결과가 달라지므로 고정 파일로 커밋하지 않고, PR마다 전후를 비교한다.
- FastAPI 0.141.1에서는 `app.routes`에 `_IncludedRouter`가 들어 있어 직접 순회하지 않는다.
- 앱 조립에 약 46초가 걸렸다. 앱이 필요한 테스트는 한 번 만든 앱을 공유한다.

### 8.2 새 테스트

| ID | 테스트 | 모듈 | 성공 기준 |
|----|--------|:----:|:---------:|
| T-1 | 청크 조회·삭제 팩토리를 여러 번 불러도 클라이언트는 각 1회만 생성 | M1 | SC-1 |
| T-2 | setter로 넣은 값이 getter에 반영되고, 비우면 기존과 같은 오류 발생 | M2 | SC-3 |
| T-3 | `src/api/*_di.py`가 `main.py`를 import하지 않고, 공용 파일이 §2.1의 방향을 지킴 (함수 안 import 포함) | M2 | SC-4 |
| T-4 | 다른 모듈이 `runtime_di`의 슬롯 변수를 직접 import하지 않음 | M2 | SC-3 |
| T-5 | 앱 전체에서 고정 경로가 먼저 등록된 변수 경로에 가로채이지 않음 (예: `/agents/my`와 `/agents/{agent_id}`) | M2 | SC-2 |
| T-6 | `main.py` 줄 수가 상한 이하 | M6 | SC-5 |

### 8.3 기존 테스트 수정

`main.py` 소스를 읽는 테스트는 21개 파일이다. 옮긴 뒤 검사 대상을 못 찾아 실패하는 것과, **대상이 사라졌는데도 통과하는 것**을 나눠 다룬다.

| 유형 | 예 | 처리 |
|------|----|------|
| 특정 호출이 있는지 검사 | `test_memory_injection_di`, `test_prompt_guard_di`, `test_datetime_wiring`, `test_pii_masking_di`, `test_run_agent_sources`, `test_config_excel_multi_source` | 조립 파일 전체를 검사하는 공용 도우미로 교체 |
| `main.py`만 허용하는 경계 검사 | `answer_citation`·`source_viewer`·`judgment`·`tool_selection`의 `test_module_boundaries`, `test_extension_boundaries` | 실제로 import하는 새 파일만 허용 목록에 추가 |
| 특정 함수 내부 검사 | `test_ragas_headless_contracts`, `test_extension_boundaries`의 `_run_agent_headless` | 새 파일 경로로 변경 |
| 전역 변수 패치 | `_pii_masker`, `_prompt_guard`, `_attachment_store` | 소유 모듈을 패치하도록 변경 |

도우미 `tests/api/_composition_sources.py`는 `main.py`와 `src/api/*_di.py`의 구문 트리를 돌려준다. 검사 대상을 하나도 못 찾으면 실패하게 하고, 수정한 테스트는 배선을 일부러 빼서 실패하는 것까지 확인한다.

### 8.4 회귀와 실제 동작 확인

1. 이동 전 전체 `pytest`의 `FAILED` 목록을 정렬해 저장하고, 모듈마다 비교한다.
2. 앱을 기동해 `/health`를 확인한다.
3. 로컬에서 청크 조회, 문서 삭제(테스트용 문서), KB 검색, 에이전트 실행, 평가 실행을 각 1회 이상 요청한다.
4. M1은 수정 전후의 응답 시간을 각 5회 이상 측정한다.

---

## 9. 레이어 구조

모든 변경은 `src/api/`와 테스트, 스크립트에 있다. domain, application, infrastructure는 바꾸지 않으며, 이 레이어들이 `*_di.py`를 import하지 않는다.

---

## 10. 코딩 규칙

| 항목 | 규칙 |
|------|------|
| 파일 이름 | `{역할 또는 도메인}_di.py` |
| 함수 이름 | 싱글턴은 `get_*`, 조립은 `build_*`, 앱 등록은 `wire_*`. 이미 있는 `create_*`는 유지 |
| 함수 길이 | 40줄 이하를 목표로 하고, 넘는 함수는 Check 문서에 기록 |
| 주석 | 기존 설계 참조 주석을 함께 옮긴다 |
| 환경변수 | 추가 없음 |

---

## 11. 구현 가이드

### 11.1 파일 구조

```
idt/
├── src/api/
│   ├── main.py                 (수정)
│   ├── core_di.py              (신규)
│   ├── clients_di.py           (신규)
│   ├── pii_di.py               (신규)
│   ├── llm_di.py               (신규)
│   ├── runtime_di.py           (신규)
│   ├── knowledge_base_di.py    (신규)
│   ├── ragas_di.py             (신규)
│   ├── agent_run_di.py         (신규)
│   └── agent_builder_di.py     (신규)
├── scripts/dump_app_wiring.py  (신규)
├── tests/api/                  (신규 테스트, 도우미, 기존 테스트 수정)
└── CLAUDE.md                   (규칙 추가)
```

### 11.2 구현 순서

1. **M1**: T-1 작성 → 수정 전 응답 시간 측정 → `clients_di.py`와 청크 조회·삭제 수정 → 다시 측정
2. **M2**: 비교 스크립트와 `FAILED` 기준 목록 → T-2~T-5와 도우미 → core → pii → llm → runtime 순으로 이동
3. **M3**: KB 이동 → 클라이언트 통합 (커밋 분리)
4. **M4**: RAGAS 이동 → dataclass 전환 → 클라이언트 통합
5. **M5**: `agent_run_di.py` → `agent_builder_di.py` → dataclass 전환 → 클라이언트 통합
6. **M6**: 실제 줄 수로 상한 확정, T-6, `idt/CLAUDE.md` 규칙

각 모듈은 PR 하나로 내고, 앞 PR이 머지된 뒤 다음 모듈을 시작한다.

### 11.3 세션 가이드

#### 모듈 지도

| 모듈 | Scope Key | 내용 | 선행 조건 |
|------|-----------|------|-----------|
| M1 | `module-1` | 청크 조회·삭제 클라이언트 재사용 | 없음 |
| M2 | `module-2` | 공용부 4개 파일, 비교 도구, 계약 테스트 | M1, `wt/windows-desktop-agent`의 `main.py` 변경(8줄) 처리 |
| M3 | `module-3` | KB | M2 |
| M4 | `module-4` | RAGAS | M2 |
| M5 | `module-5` | Agent Builder | M2, M4 |
| M6 | `module-6` | 상한 테스트, 규칙 | M5 |

#### 권장 세션 구성

| 세션 | 범위 | 이유 |
|------|------|------|
| 1 | `--scope module-1` | 동작이 바뀌는 수정이라 따로 확인 |
| 2 | `--scope module-2` | 이후 모든 모듈의 기반 |
| 3 | `--scope module-3,module-4` | 의존이 적음. PR은 각각 낸다 |
| 4 | `--scope module-5` | 가장 크고 위험함 |
| 5 | `--scope module-6` + Check | 마무리 |

### 11.4 되돌리기

DB나 설정 변경이 없으므로 문제가 생긴 모듈의 PR만 되돌리면 된다. 뒤 모듈이 앞 모듈에 의존하므로 최근 것부터 되돌린다.

---

## 12. 결정 기록

| ID | 결정 | 이유 |
|----|------|------|
| D-1 | 공용부를 역할별 5개 파일로 분리 | 사용자 결정. 공용 파일이 다시 커지는 것을 막는다. |
| D-2 | PII는 LLM 아래, 프롬프트 가드는 LLM 위에 배치 | 순환 import를 피한다 (§2.2). |
| D-3 | 옮기는 코드가 읽는 슬롯 4개만 이동 | 나머지는 `main.py` 안에서만 쓰여 옮길 이유가 없다. |
| D-4 | 라우터 등록은 `main.py`에 유지 | 등록 순서가 라우트 우선순위다. |
| D-5 | 공유 클라이언트는 조립 시 생성하고 이번에는 닫지 않음 | 중복 생성을 막고 현재 종료 동작을 유지한다. |
| D-6 | 배선 스냅샷을 커밋하지 않고 PR마다 전후 비교 | 로컬 설정에 따라 결과가 달라진다. |
| D-7 | Agent Builder를 실행 조립과 CRUD로 분리 | 653줄 함수를 위치만 옮기는 것을 피한다. |

---

## 버전 이력

| 버전 | 날짜 | 변경 | 작성자 |
|------|------|------|--------|
| 0.1 | 2026-12-30 | 초안. C안 선택 | 배상규 |
| 0.2 | 2026-12-30 | module-2 구현 반영: 함수 이름 2개, T-5를 전체 경로 검사로 변경(처음 고른 두 경로는 등록 순서를 바꿔도 결과가 같았음) | 배상규 |
