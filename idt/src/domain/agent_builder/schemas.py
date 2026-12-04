"""도메인 스키마: AgentDefinition, WorkerDefinition, WorkflowDefinition, WorkflowSkeleton, SupervisorConfig."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from src.domain.agent_builder.policies import IterationLimitPolicy, TokenLimitPolicy
from src.domain.llm.reasoning_effort_policy import REASONING_EFFORT_VALUES
from src.domain.llm_model.entity import LlmModel


class _Unset:
    """'값을 보내지 않음' 표지 — None(해제)과 구분한다 (agent-reasoning-effort §4.1)."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET = _Unset()

# action-category-compose-node D-01: 허용값은 ToolCategoryPolicy.ALLOWED 와 같다.
# None = 미분류(react 경로). "action"은 관리자가 명시 지정할 때만 의미를 가진다.
ToolCategory = Literal["search", "collect", "analysis", "action"]


@dataclass(frozen=True)
class SupervisorConfig:
    """Supervisor 루프 실행 설정. WorkflowCompiler에 전달."""

    max_iterations: int = IterationLimitPolicy.DEFAULT
    # agent-token-limit D3: 하드코딩 8000 → 정책 상수 (에이전트별 값은 실행 시 주입)
    token_limit: int = TokenLimitPolicy.DEFAULT
    quality_gate_enabled: bool = False
    max_retries_per_worker: int = 2


@dataclass(frozen=True)
class ToolMeta:
    """도구 메타데이터 (TOOL_REGISTRY 값)."""

    tool_id: str
    name: str
    description: str
    requires_env: list[str] = field(default_factory=list)
    # Design Ref: action-category-compose-node §2.1 (Plan FR-02) — 기본값 None.
    # 이전 기본값 "action"은 사실상 '미분류' 버킷이었고, action 전용 노드가
    # 생기면 미분류 도구 전체를 끌고 간다. 미분류는 None(react)으로 표현한다.
    category: ToolCategory | None = None
    # builtin-tools D1: tool_catalog 신규 INSERT 시드 전용 초기값.
    # 런타임 SoT는 tool_catalog.is_builtin(관리자 토글) — 기존 행에는 영향 없음.
    builtin_default: bool = False
    # approval-gate D§3.3: builtin_default 와 동형. 런타임 SoT는
    # tool_catalog.requires_approval(관리자 토글)이고 이 값은 신규 DB 시드 전용.
    # 기본 False 이므로 기존 내부 도구 10종은 게이트 대상이 아니다 (무회귀).
    requires_approval_default: bool = False


@dataclass
class WorkerDefinition:
    """에이전트가 사용할 단일 워커 정의."""

    tool_id: str
    worker_id: str
    description: str
    sort_order: int = 0
    tool_config: dict | None = None
    worker_type: str = "tool"
    ref_agent_id: str | None = None
    category: str | None = None
    # compose-tool-instructions: 도구별 사용 지침 (초안 조합 전달용, 저장 스키마 아님)
    instruction: str = ""

    def __post_init__(self) -> None:
        if self.worker_type not in ("tool", "sub_agent"):
            raise ValueError(f"worker_type must be 'tool' or 'sub_agent', got '{self.worker_type}'")
        if self.worker_type == "sub_agent" and not self.ref_agent_id:
            raise ValueError("ref_agent_id is required when worker_type='sub_agent'")
        if self.worker_type == "tool" and not self.tool_id:
            raise ValueError("tool_id is required when worker_type='tool'")


@dataclass
class WorkflowSkeleton:
    """워크플로우 골격: 선택된 도구 워커 목록 + flow_hint (시스템 프롬프트 제외).

    도구 미지정 시 workers=[]인 순수 대화형 골격으로도 생성된다
    (agent-instruction-required: LLM 도구 자동선택 제거).
    """

    workers: list[WorkerDefinition]
    flow_hint: str


@dataclass
class WorkflowDefinition:
    """WorkflowCompiler 입력: LangGraph 컴파일 전용 Value Object."""

    supervisor_prompt: str
    workers: list[WorkerDefinition]
    flow_hint: str


@dataclass
class AgentDefinition:
    """에이전트 정의 도메인 객체 (agent_definition + agent_tool JOIN 결과)."""

    id: str
    user_id: str
    name: str
    description: str
    system_prompt: str
    flow_hint: str
    workers: list[WorkerDefinition]
    llm_model_id: str
    status: str
    created_at: datetime
    updated_at: datetime
    visibility: str = "private"
    department_id: str | None = None
    temperature: float = 0.70
    # agent-recursion-limit: supervisor 반복 한도 (기본 25, 10~1000).
    # 실행 시 SupervisorConfig·LangGraph recursion_limit의 단일 소스.
    max_iterations: int = IterationLimitPolicy.DEFAULT
    # agent-token-limit D3: supervisor 토큰 예산 (기본 50000, 8000~500000).
    # 실행 시 SupervisorConfig.token_limit의 단일 소스. 단위는 산출 글자 수 ÷ 4 추정치.
    token_limit: int = TokenLimitPolicy.DEFAULT
    # agent-user-context: 사용자 컨텍스트 prepend opt-out flag (default True).
    # WorkflowCompiler.compile()에서 prepend 여부 결정에 사용.
    include_user_context: bool = True
    llm_model: LlmModel | None = None
    forked_from: str | None = None
    forked_at: datetime | None = None
    # builtin-middleware D5: 적용 미들웨어 타입 스냅샷 (agent_middleware 영속).
    # None = 미지정/미로드 — repository.update는 None이면 동기화를 건너뛴다
    # (find_by_id 로드 후 미들웨어 무변경 수정 시 스냅샷 소실 방지).
    middleware_types: list[str] | None = None
    # agent-reasoning-effort §3.2: 추론 강도. None = 모델 기본값(미전달).
    # 모델별 허용 여부는 저장 use case 와 실행 시점 정책이 판정한다.
    reasoning_effort: str | None = None

    def __post_init__(self) -> None:
        if not (0.0 <= self.temperature <= 2.0):
            raise ValueError(f"temperature must be 0.0~2.0, got {self.temperature}")
        if (
            self.reasoning_effort is not None
            and self.reasoning_effort not in REASONING_EFFORT_VALUES
        ):
            raise ValueError(f"unknown reasoning_effort: {self.reasoning_effort!r}")
        IterationLimitPolicy.validate(self.max_iterations)
        TokenLimitPolicy.validate(self.token_limit)
        if self.visibility == "department" and self.department_id is None:
            raise ValueError("department visibility requires department_id")

    def to_workflow_definition(self) -> WorkflowDefinition:
        """LangGraph 컴파일용 Value Object로 변환. workers를 sort_order 기준 정렬.

        table-compute-worker §3.1: 엑셀 생성 워커가 있으면 '표 계산' 워커를 실행용
        워크플로에만 덧붙인다(self.workers 는 그대로). 순환 import 회피용 지역 import.
        """
        from src.domain.agent_builder.table_compute_policy import attach_table_compute

        return WorkflowDefinition(
            supervisor_prompt=self.system_prompt,
            workers=attach_table_compute(
                sorted(self.workers, key=lambda w: w.sort_order)
            ),
            flow_hint=self.flow_hint,
        )

    def apply_update(
        self,
        system_prompt: str | None,
        name: str | None,
        visibility: str | None = None,
        department_id: str | None = None,
        temperature: float | None = None,
        max_iterations: int | None = None,
        llm_model_id: str | None = None,
        middleware_types: list[str] | None = None,
        token_limit: int | None = None,
        reasoning_effort: "str | None | _Unset" = UNSET,
    ) -> None:
        """업데이트 적용.

        reasoning_effort 만 None 이 '해제'다 — 생략(UNSET)이 무변경 (Design §4.1).
        """
        if middleware_types is not None:
            # builtin-middleware D5: 전체 교체 (None = 미변경)
            self.middleware_types = middleware_types
        if system_prompt is not None:
            self.system_prompt = system_prompt
        if name is not None:
            self.name = name
        if visibility is not None:
            self.visibility = visibility
        if department_id is not None:
            self.department_id = department_id
        if temperature is not None:
            self.temperature = temperature
        if max_iterations is not None:
            self.max_iterations = max_iterations
        if token_limit is not None:
            self.token_limit = token_limit
        if llm_model_id is not None:
            self.llm_model_id = llm_model_id
        if reasoning_effort is not UNSET:
            self.reasoning_effort = reasoning_effort
        self.__post_init__()

    def replace_sub_agents(self, sub_workers: list["WorkerDefinition"]) -> None:
        """tool 워커는 보존하고 sub_agent 워커만 교체. sort_order를 재정렬한다.

        수정(edit) 경로에서 서브에이전트 구성만 갱신할 때 사용. 도구(tool) 워커는
        불변으로 유지된다.
        """
        tool_workers = [w for w in self.workers if w.worker_type == "tool"]
        for i, worker in enumerate(sub_workers):
            worker.sort_order = len(tool_workers) + i
        self.workers = tool_workers + sub_workers

    def replace_tool_workers(self, tool_workers: list["WorkerDefinition"]) -> None:
        """sub_agent 워커는 보존하고 tool 워커만 교체. sort_order를 재정렬한다.

        agent-update-tool-editing D §3.1 — replace_sub_agents 의 대칭 연산.
        수정(edit) 경로에서 도구 구성만 목표 상태로 갱신할 때 사용한다.
        서브에이전트는 항상 도구 워커 뒤로 재배치된다.
        """
        sub_workers = [w for w in self.workers if w.worker_type == "sub_agent"]
        for i, worker in enumerate(tool_workers):
            worker.sort_order = i
        for j, worker in enumerate(sub_workers):
            worker.sort_order = len(tool_workers) + j
        self.workers = tool_workers + sub_workers
