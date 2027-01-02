"""WorkflowCompiler: WorkflowDefinition → Custom StateGraph CompiledGraph 동적 컴파일."""
import dataclasses
from datetime import UTC, date, datetime
from typing import Any, Awaitable, Callable, Optional, TYPE_CHECKING
from zoneinfo import ZoneInfoNotFoundError

from src.application.tool_access.validation import (
    excluded_tools_notice,
    partition_tool_workers,
)
from src.domain.tool_access.value_objects import ToolAccessSet

from langchain_core.messages import AIMessage, HumanMessage
from langchain.agents import create_agent
from langgraph.graph import END, StateGraph

from src.application.agent_builder.action_pipeline import create_action_node
from src.application.agent_builder.collect_pipeline import (
    create_collect_node,
    resolve_input_schema,
)
from src.application.agent_builder.message_normalization import ensure_user_tail
from src.application.agent_builder.search_pipeline import (
    is_draft_output as _is_draft_output,
    split_draft_output as _split_draft_output,
    create_search_pipeline_node,
    is_search_result as _is_search_result,
    is_worker_output as _is_worker_output,
    latest_user_question,
)
from src.application.agent_builder.answer_basis_notes import collect_basis_notes
from src.application.deep_search.workflow import create_deep_search_node
from src.domain.deep_search.freshness import FRESHNESS_NOTES_KEY
from src.application.hallucination.grounded_generation import (
    GroundedGenerator,
    GroundedResult,
)
from src.application.agent_run.context import get_current_run_context
from src.application.agent_run.wiki_scope import wiki_agent_scope
from src.application.image_generation.answer_links import render_image_summary
from src.domain.image_generation.exceptions import ImageGenerationError
from src.domain.image_generation.policies import ImageGenerationPolicy
from src.domain.image_generation.schemas import ImageRequestDraft
from src.domain.image_generation.tool_config import ImageGenerationToolConfig
from src.domain.image_generation.value_objects import (
    GenerateImageCommand,
    GenerationMode,
    ImageQuality,
    ImageSize,
    SourceImage,
)
from src.application.agent_builder.message_content import (
    image_blocks,
    is_multimodal,
    message_text,
)
from src.domain.agent_attachment.policies import ImageAttachmentPolicy
from src.domain.deep_search.policies import DeepSearchBudgetPolicy
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.domain.tabular_source.table_summary_policy import TableSummaryPolicy
from src.domain.agent_builder.evidence_budget_policy import (
    EvidenceBudgetPolicy,
    EvidenceBudgetResult,
    EvidenceItem,
)
from src.application.agent_builder.large_table_summary_middleware import (
    LargeTableSummaryMiddleware,
)
from src.domain.agent_builder.rag_tool_config import clamp_llm_name
from src.domain.agent_builder.action_tool_config import ActionToolConfig
from src.domain.agent_builder.policies import (
    ActionArgumentPolicy,
    CapabilityDenialPolicy,
    FinalAnswerDraftPolicy,
    GatedCategoryPolicy,
    GatedWorkerPolicy,
)
from src.domain.approval.entity import GateSettings
from src.domain.approval.policies import ApprovalPolicy, ApprovalSignalPolicy
from src.domain.middleware.entities import MiddlewareType
from src.application.agent_builder.sub_agent_context import (
    SubAgentContextStrategy,
    SubAgentInput,
    TaskWithOriginStrategy,
    legacy_input,
    resolve_strategy,
)
from src.application.agent_builder.sub_agent_references import (
    missing_sub_agents_notice,
    resolve_sub_agents,
)
from src.application.agent_builder.sub_agent_result import (
    collect_sub_agent_answer,
    collect_sub_agent_parts,
)
from src.application.agent_builder.supervisor_hooks import (
    AttachmentRoutingHooks,
    DefaultHooks,
    SupervisorHooks,
)
from src.application.agent_builder.supervisor_nodes import (
    _current_turn_messages,
    _set_purpose_if_context,
    build_initial_state,
    create_quality_gate_node,
    create_supervisor_node,
    route_after_gated_worker,
    route_after_quality,
    route_to_worker,
    route_to_worker_or_final,
)
from src.application.agent_builder.supervisor_state import SupervisorState
from src.application.agent_builder.tool_table_sources import (
    table_sources_from_messages,
)
from src.application.agent_builder.direct_answer_node import (
    DIRECT_ANSWER_GROUNDING_RETRIES,
    DIRECT_ANSWER_NODE,
    create_direct_answer_node,
)
from src.application.agent_builder.worker_run_cap_hooks import WorkerRunCapHooks
from src.application.agent_builder.reasoning_effort import resolve_run_effort
from src.application.approval.gate_interface import ApprovalGateInterface
from src.application.approval.gate_middleware import StatelessGate
from src.application.middleware.middleware_builder import MiddlewareBuilder
from src.application.pii_masking.guarded_llm import GuardedLlm
from src.application.pii_masking.message_masker import PiiMessageMasker
from src.domain.pii_masking.schemas import PiiRunScope
from src.application.agent_run.auth_context import get_current_auth_context
from src.application.agent_run.prompt_rendering import (
    WIKI_FOLDER_HEADER_TAG,
    render_datetime_block,
    render_user_context_block,
    render_worker_context_block,
)
from src.application.visualization.analysis_prompt import (
    ANALYSIS_OUTPUT_GUIDE,
    DATA_GAP_GUIDE,
)
from src.application.visualization.chart_builder_node import (
    create_chart_builder_node,
)
from src.application.visualization.chart_router import (
    create_chart_router_node,
    route_after_chart_router,
)
from src.domain.visualization.analysis_output_policy import (
    ANALYSIS_OUTPUT_SANITIZER,
)
from src.domain.visualization.chart_policy import ChartStylePolicy
from src.domain.visualization.policies import VisualizationRoutingPolicy
from src.infrastructure.visualization.llm_chart_builder import LangChainChartBuilder
from src.infrastructure.visualization.llm_classifier import (
    LangChainVisualizationClassifier,
)
from src.application.agent_run.step_tracking import (
    STEP_OUTPUT_SUMMARY_KEY,
    _summarize_state_input,
    _summarize_state_output,
    track_step,
)
from src.application.agent_run.tracker import RunTracker
from src.domain.agent_run.auth_context import AuthContext
from src.domain.agent_run.clock import to_local
from src.domain.extension_hooks import SupplementalGrant
from src.domain.agent_builder.interfaces import AgentDefinitionRepositoryInterface
from src.domain.agent_builder.policies import (
    CircularReferencePolicy,
    CollectPipelinePolicy,
    EmptyResultPolicy,
    IterationLimitPolicy,
    NestingDepthPolicy,
    QualityGatePolicy,
    SearchPipelinePolicy,
    TokenLimitPolicy,
    ToolCallBudgetPolicy,
    ToolErrorPolicy,
)
from src.domain.agent_builder.schemas import (
    AgentDefinition,
    SupervisorConfig,
    WorkerDefinition,
    WorkflowDefinition,
)
from src.domain.agent_builder.sub_agent_reference import is_missing
from src.domain.hallucination.computed_values import (
    RESULT_SHEET_MARKER,
    TABLE_COMPUTE_MARKER,
)
from src.domain.agent_builder.table_compute_policy import is_table_compute
from src.domain.agent_builder.tool_registry import get_tool_meta
from src.domain.excel.services.excel_merge import skipped_notes
from src.domain.excel_generator.policies import (
    TABLE_COMPUTE_MAX_COLS,
    TABLE_COMPUTE_MAX_ROWS,
)
from src.domain.agent_run.value_objects import NodeType, RunId, RunPurpose
from src.domain.hallucination.grounding_outcome import GroundingOutcome
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm_model.entity import LlmModel
from src.domain.llm_model.interfaces import LlmModelRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.mcp.exceptions import McpWiringError
from src.domain.mcp.tool_argument_policy import ToolArgumentPolicy
from src.domain.tool_catalog.mcp_tool_id import parse_mcp_tool_id
from src.infrastructure.agent_builder.tool_factory import ToolFactory

if TYPE_CHECKING:
    from src.infrastructure.llm.usage_callback import UsageCallback


# search-node-query-pipeline D2: _is_search_result / _is_worker_output 정의는
# search_pipeline 모듈로 이동(메시지 규약 단일 출처). 본 모듈은 alias import로 사용.

# wiki-agentic-navigation D1: wiki_read 워커 react agent에 목차와 함께 주입되는 지시.
# wiki-guided-routing D2: 지침(URL·절차)은 그대로 옮겨 적게 한다 — 수퍼바이저가
# 다음 워커의 task에 그 값을 실을 수 있어야 한다.
_WIKI_INSTRUCTION_VERBATIM = (
    "본문에 URL·절차 같은 작업 지침이 있으면 그 값을 그대로 옮겨 적으세요"
    "(요약·변형 금지). "
)

_WIKI_WORKER_INSTRUCTION = (
    "위 목차에서 질문과 관련된 문서 id를 골라 wiki_read 도구로 본문을 열람하고, "
    "열람한 본문에 근거해 답하세요. "
    + _WIKI_INSTRUCTION_VERBATIM
    + "관련 문서가 없으면 '위키에서 확인되지 않습니다'라고 답하세요.\n"
)

# wiki-folder-summaries D6: 폴더 모드 워커 지시 — 지도→wiki_list→wiki_read 체인.
_WIKI_FOLDER_WORKER_INSTRUCTION = (
    "위 지도에서 질문과 관련된 폴더를 wiki_list 도구로 열어 문서 id를 찾고, "
    "wiki_read 도구로 본문을 열람한 뒤 답하세요. "
    + _WIKI_INSTRUCTION_VERBATIM
    + "목록에 없는 내용은 추측하지 말고, 관련 문서가 없으면 "
    "'위키에서 확인되지 않습니다'라고 답하세요.\n"
)


def _instantiate(middleware_plan) -> list:
    """builtin-middleware D6: 워커마다 새 미들웨어 인스턴스 (상태 공유 금지)."""
    if middleware_plan is None:
        return []
    return middleware_plan.instantiate()


def _gate_settings(middleware_plan):
    """approval-gate Design §2.2 — 적용 목록에서 게이트 설정을 꺼낸다.

    게이트가 적용 목록에 없으면 None → 어떤 워커도 게이트를 달지 않는다.
    is_enforced 는 AppliedMiddleware 가 실어 주므로 mode="off" 를 이길 수
    있다 (관리자 강제).
    """
    if middleware_plan is None:
        return None
    applied = getattr(middleware_plan, "applied", None) or []
    entry = next(
        (a for a in applied if a.middleware_type is MiddlewareType.APPROVAL_GATE),
        None,
    )
    if entry is None:
        return None
    return GateSettings.from_config(entry.config, is_enforced=entry.is_enforced)


def _extract_approval_pending(result_messages: list, worker_id: str) -> dict:
    """approval-gate Design §2.1 ② — 워커 트레이스 → SupervisorState 승격.

    ToolErrorPolicy.summarize 와 같은 계열이다: react agent 내부 트레이스는
    state 로 유출되지 않으므로(worker-toolmessage-leak-fix D1), 사라지기 전에
    여기서 신호만 건져 올린다.

    worker_id 는 마커에도 담기지만 래퍼가 아는 값을 권위로 삼는다.
    빈 dict = 신호 없음 (last_worker_error 의 빈 문자열과 동형).
    """
    signal = ApprovalSignalPolicy.extract(result_messages)
    if signal is None:
        return {}
    return {
        "tool_id": signal.tool_id,
        "tool_args": signal.tool_args,
        "draft": signal.draft,
        "tool_call_id": signal.tool_call_id,
        "worker_id": worker_id,
    }


# worker-context-injection §4.1: supervisor가 task를 주지 못한 경우(강제 라우팅·
# 구조화 출력 누락)의 폴백 지시 — 변경 전과 동일한 문구를 유지한다.
# worker-capability-denial-guard Act-1 (Gap-02): [현재 작업] 꼬리 리마인더.
_WORKER_SCOPE_REMINDER = (
    "(이 작업의 결과만 전달하세요. 대화의 다른 질문, 특히 이 에이전트가 무엇을 "
    "할 수 있는지에 관한 능력 질문에는 답하지 마세요 — 상위 노드가 판단합니다.)"
)

_FALLBACK_WORKER_INSTRUCTION = (
    "위 대화 맥락과 이전 단계 결과를 참고하여 "
    "당신의 역할에 해당하는 작업을 수행하세요."
)


def _wiki_worker_id(workers: list[WorkerDefinition]) -> str:
    """wiki_read 워커의 worker_id. 없으면 ''. (wiki-guided-routing D3/D4)"""
    for w in workers:
        if w.worker_type == "tool" and w.tool_id == "wiki_read":
            return w.worker_id
    return ""


def _with_empty_signal(fn, patterns):
    """수집 워커 노드에 '빈 결과' 신호 주입 데코레이터.

    Design Ref: supervisor-early-finish-fix §4.2 (D-06). Plan SC: FR-04.

    react / collect / search / deep-search 4개 팩토리를 노드 등록 루프 한 지점에서
    덮는다. _wrap_step은 tracker·callback·run_id가 하나라도 없으면 원본 함수를
    그대로 반환하므로(추적 미배선 경로) 신호 배선에 쓸 수 없다 — 그래서 별도.

    신호는 state 채널로만 올린다. 메시지를 추가하면 워커 산출물=AIMessage 1건
    규약이 깨져 고아 tool 메시지 400을 부른다 (그래프 계약 ①).
    """
    async def wrapped(state):
        out = await fn(state)
        if not isinstance(out, dict):
            return out
        # 오류가 이미 잡혔으면 빈 결과 판정을 건너뛴다 — 블록 2개 동시 렌더 방지(§6.1).
        if out.get("last_worker_error"):
            out["last_worker_empty"] = ""
            return out
        messages = out.get("messages") or []
        body = message_text(messages[-1]) if messages else None
        # 정상일 때도 항상 덮어쓴다 — 이전 턴 신호가 잔류하지 않도록.
        out["last_worker_empty"] = EmptyResultPolicy.detect(body, patterns)
        return out

    return wrapped


def _with_denial_signal(fn, patterns: tuple[str, ...] | None):
    """워커 노드에 '능력 부정' 신호 주입 데코레이터 — 전 워커 적용.

    Design Ref: worker-capability-denial-guard §4.2 (D-04). Plan SC: FR-04, FR-05.

    _with_empty_signal은 수집 워커(search/collect)만 덮지만, 능력 부정은 어떤
    워커도 할 수 있다 — 실측 결함(런 031564e4)은 미분류 react 워커였다. 그래서
    노드 등록 루프에서 worker_map 전체를 감싼다. 패턴이 특정적이라 전 워커
    적용의 오탐 비용은 낮고, 걸리더라도 되물음 1회로 상한이 잡힌다.

    신호는 state 채널로만 올린다(그래프 계약 ①). 빈 결과 데코레이터 바깥에서
    감싸 두 신호가 같은 out dict에 독립적으로 실린다.
    """
    async def wrapped(state):
        out = await fn(state)
        if not isinstance(out, dict):
            return out
        # 오류가 이미 잡혔으면 판정을 건너뛴다 — 블록 2개 동시 렌더 방지(§6.1).
        if out.get("last_worker_error"):
            out["last_worker_denial"] = ""
            return out
        messages = out.get("messages") or []
        body = message_text(messages[-1]) if messages else None
        # 정상일 때도 항상 덮어쓴다 — 이전 턴 신호가 잔류하지 않도록.
        out["last_worker_denial"] = CapabilityDenialPolicy.detect(body, patterns)
        return out

    return wrapped


def _conversation_block(messages: list) -> str:
    """생성·합성 노드 입력의 대화 블록 — 워커 산출물을 뺀 나머지 메시지.

    chat-image-attachment D-04: 텍스트만 (이미지 블록 제외).
    `_split_fill_context`·`_split_budgeted_context` 공용.
    """
    return "\n".join(
        message_text(m) for m in messages if not _is_worker_output(m)
    )


def _render_denial_notice(
    messages: list,
    patterns: tuple[str, ...] | None,
    worker_descriptions: str = "",
) -> str:
    """final_answer용 워커 능력 주장 주의 블록. 이번 턴 워커 산출에 능력 부정
    문구가 없으면 ''.

    Design Ref: worker-capability-denial-guard §6.2 Q1. Plan SC: FR-10.

    state 채널(last_worker_denial)은 supervisor가 소비 후 리셋하므로 여기서는
    이번 턴 워커 산출(마지막 사용자 메시지 이후)을 같은 정책으로 재판정한다 —
    새 state 필드 없이 결정적.

    Act-1 Gap-04 (실런 295d2915): 판단 근거를 '에이전트 지침'으로 두면 지침
    자체가 결함 문구를 담은 경우 이길 수 없다. Plan Core Value대로 근거는
    등록 워커 목록이다 — supervisor 결정 프롬프트와 같은 설명 목록을 **발동
    시에만** 싣는다. 그래프 계약 ②(라우팅 프롬프트의 능력 화이트리스트 금지)는
    supervisor 과차단 사례에서 왔고, 여기는 답변 종합 노드의 조건부 근거다.
    """
    if not patterns:
        return ""
    for msg in _current_turn_messages(messages):
        if not _is_worker_output(msg):
            continue
        reason = CapabilityDenialPolicy.detect(message_text(msg), patterns)
        if not reason:
            continue
        catalog = (
            f"\n이 에이전트에 등록된 워커(능력 판단의 근거):\n{worker_descriptions}"
            if worker_descriptions else ""
        )
        return (
            "\n\n[워커 능력 주장 주의]\n"
            f"워커 산출에 에이전트 전체 능력을 부정하는 선언이 있습니다: {reason}. "
            "이는 그 워커 하나의 도구 범위일 뿐 에이전트 전체의 능력이 아니며, "
            "다른 워커 설명에 적힌 제한도 그 워커에만 적용됩니다. "
            "등록된 워커가 제공하는 기능은 가능하다고 답하고, "
            "워커의 불가 선언을 그대로 옮기지 마세요. 사용자가 그 기능을 원하면 "
            "필요한 입력(예: 대상 번호)을 물어보세요."
            f"{catalog}"
        )
    return ""


def _blocked_step_summary(messages: list) -> str:
    """react agent 트레이스에서 도구 차단 응답을 찾아 step 요약으로 만든다.

    Design Ref: worker-context-injection §6.3 (FR-09).

    `MCPToolAdapter`(infrastructure)는 application을 참조할 수 없으므로 차단을
    직접 기록하지 못한다. 대신 domain 정책이 정한 접두어로 응답을 식별해,
    노드 레벨인 여기서 `_wrap_step`이 소비할 요약을 만든다.

    Args:
        messages: 워커 react agent가 반환한 내부 메시지들

    Returns:
        차단이 있으면 요약 문자열, 없으면 ''.
    """
    blocked = [
        m for m in messages
        if ToolArgumentPolicy.is_blocked_message(message_text(m))
    ]
    if not blocked:
        return ""
    first = message_text(blocked[0])
    detail = first.split("\n")[1] if "\n" in first else ""
    return f"도구 호출 {len(blocked)}건 차단 (근거 없는 인자). {detail}".strip()


def _tool_call_step_summary(messages: list, limit: int | None) -> str:
    """react agent 트레이스의 도구 호출 횟수를 step 요약으로 만든다.

    Design Ref: mcp-tool-category-routing Analysis Gap-01 (FR-12).

    `ToolCallLimitMiddleware`는 상한 초과를 langchain 내부에서 차단하므로 그
    사실이 실행 이력에 남지 않는다. 이 사이클의 핵심 지표("스크랩 4~5회 →
    몇 회?")를 운영 중에 측정하려면 횟수 자체가 보여야 한다.

    내부 트레이스는 state로 유출되기 전에 폐기되므로(worker-toolmessage-leak-fix
    D1) `_blocked_step_summary`와 같은 위치에서 횟수만 건져 올린다.

    Args:
        messages: 워커 react agent가 반환한 내부 메시지들
        limit: 이 워커에 적용된 호출 상한. None이면 상한 표기를 생략한다.

    Returns:
        도구 호출이 있으면 요약 문자열, 없으면 '' (잡음 방지).
    """
    count = sum(1 for m in messages if getattr(m, "type", "") == "tool")
    if count == 0:
        return ""
    summary = f"도구 호출 {count}회"
    if limit is not None and count >= limit:
        summary += f" (상한 {limit} 도달)"
    return summary


def _build_worker_input(state: SupervisorState) -> list:
    """워커 react agent에 넘길 메시지 배열을 조립한다.

    Design Ref: worker-context-injection §4.1 (FR-05).

    worker_task는 ensure_user_tail의 instruction으로 넘길 수 없다. ensure_user_tail은
    tail이 user면 no-op이라(message_normalization.py:35-37) 첫 워커 호출
    (= tail이 사용자 질문)에서 지시가 통째로 유실된다. 지시는 무조건 append하고,
    ensure_user_tail은 본래 역할인 prefill 방어(AI-last 방지)만 맡는다.

    fix-anthropic-prefill-error: 직전 워커 AIMessage-last 상태로 react agent에
    진입하면 Claude 4.6+ 가 prefill을 거부한다(400).

    Args:
        state: supervisor 그래프 상태. worker_task가 비면 폴백 지시를 쓴다.

    Returns:
        워커에 전달할 메시지 리스트. 원본 state["messages"]는 변형하지 않는다.
    """
    messages = list(state["messages"])
    task = state.get("worker_task", "")
    if task:
        # worker-capability-denial-guard Act-1 (Gap-02): system 규범만으로는
        # 워커가 task 밖 능력 질문에 답했다(실런 2회). 지시와 가장 가까운
        # 꼬리에 범위 리마인더를 한 번 더 둔다. D-08: 절대 프레이밍 금지.
        messages.append(HumanMessage(
            content=f"[현재 작업]\n{task}\n{_WORKER_SCOPE_REMINDER}"
        ))
    return ensure_user_tail(messages, instruction=_FALLBACK_WORKER_INSTRUCTION)


def _tool_names(tools: list) -> list[str]:
    """worker-context-injection §4.1: 워커에 바인딩된 도구 이름만 추린다.

    이름이 문자열이 아닌 객체(테스트 대역 등)는 조용히 제외한다.
    """
    names = []
    for tool in tools or []:
        name = getattr(tool, "name", None)
        if isinstance(name, str) and name:
            names.append(name)
    return names


def _draft_context(worker_outputs: list):
    """초안 메시지 → (DraftContext | None, 정책 블록에 흡수된 메시지 id 집합).

    action-category-compose-node D-07: 초안 메시지 '이후'에 같은 워커 이름으로
    들어온 비초안 산출(재개 시 주입된 집행 결과)은 outcome으로 채택하고, 역시
    [워커 작업 결과]에서 뺀다.
    """
    sections: list[tuple[str, str, str]] = []
    later_outputs: dict[str, str] = {}
    absorbed: set[int] = set()
    draft_names: set[str] = set()
    for m in worker_outputs:
        parsed = _split_draft_output(m)
        if parsed is not None:
            sections.append(parsed)
            draft_names.add(parsed[0])
            absorbed.add(id(m))
        elif getattr(m, "name", None) in draft_names:
            later_outputs[getattr(m, "name")] = message_text(m)
            absorbed.add(id(m))
    ctx = FinalAnswerDraftPolicy.detect(sections, later_outputs)
    return ctx, (absorbed if ctx is not None else set())


def _is_tool_message(msg) -> bool:
    """tool 역할 메시지 판정 — final_answer LLM 입력에서 제외 (고아 tool 400 방어)."""
    if isinstance(msg, dict):
        return msg.get("role") == "tool"
    return getattr(msg, "type", "") == "tool"


def _summarize_charts(charts: list[dict]) -> str:
    """state["charts"] → 프롬프트용 메타 요약(개수·type·title만, DQ5). 키 부재 시 graceful."""
    lines = []
    for i, chart in enumerate(charts, 1):
        chart_type = chart.get("type", "unknown")
        title = (
            ((chart.get("options") or {}).get("plugins") or {}).get("title") or {}
        ).get("text", "") or "(제목 없음)"
        lines.append(f"{i}. {chart_type} — {title}")
    return "\n".join(lines)


# ── deep-search-pipeline 배선 상수 (FR-13/D9) ────────────────────
LEGACY_SEARCH_MODE = "legacy"
DEEP_SEARCH_MODE = "deep"
# AD-3: 1단계 적용 대상은 웹검색뿐. 내부 문서검색은 플래그와 무관하게 legacy.
DEEP_SEARCH_TOOL_ID = "tavily_search"
_SEARCH_MODES = frozenset({LEGACY_SEARCH_MODE, DEEP_SEARCH_MODE})


# agent-token-limit D9: 한도 도달 사유별 final_answer 안내 블록.
_LIMIT_NOTICE_TITLES = {
    "iteration": "반복 한도 도달 안내",
    "token": "토큰 한도 도달 안내",
}
_LIMIT_NOTICE_CAUSES = {
    "iteration": "실행 반복 한도에 도달하여",
    "token": "토큰 예산 한도에 도달하여",
}


def _grounding_outcome(result: GroundedResult) -> GroundingOutcome:
    """근거 루프 결과 → 실행 기록용 요약 (direct-answer-grounding-policy §2.2).

    stripped 는 문장 제거가 일어났을 때 제거 대상 지적 수 — 로그 removed_count 와 같다.
    """
    if not result.judged:
        return GroundingOutcome.skipped("judge_failed")
    high = len(result.verdict.high_claims) if result.verdict is not None else 0
    return GroundingOutcome(
        judged=True, high=high, stripped=high if result.stripped else 0,
    )


def _no_worker_block(state: SupervisorState) -> str:
    """워커 산출이 0건일 때의 결과 블록.

    한도 도달이면 그대로 '수집된 결과 없음'. 그 외는 supervisor 가 워커 없이 답 없는
    FINISH 를 해 들어온 경우다 — 대화에 이미 자료가 있으니 그것으로 답을 쓰게 한다.
    '결과 없음'만 주면 모델이 '결과 없음'이라고 답할 수 있다(2026-11-30 시장 분석).
    """
    if state.get("limit_reached"):
        return "(수집된 결과 없음)"
    return (
        "(수집된 결과 없음)\n"
        "워커를 호출하지 않았습니다. 대화에 주어진 자료와 지침으로 답변을 작성하세요."
    )


def _render_limit_notice(reason: str) -> str:
    """limit_reason → 안내 지시 블록. 미지 사유(빈 값·구 스냅샷)는 일반 문구."""
    title = _LIMIT_NOTICE_TITLES.get(reason, "실행 한도 도달 안내")
    cause = _LIMIT_NOTICE_CAUSES.get(reason, "실행 한도에 도달하여")
    return (
        f"\n\n[{title}]\n"
        f"{cause} 지금까지 수집된 정보만으로 답변합니다. "
        "이 사실을 답변에서 자연스럽게 언급하고, 수집 정보가 부족한 부분은 "
        "추측하지 말고 부족하다고 명시하세요."
    )


class WorkflowCompiler:
    """WorkflowDefinition → Custom StateGraph CompiledGraph 동적 컴파일."""

    # approval-gate Check G9: 게이트 구현 교체 지점 (기본 StatelessGate).
    # 인스턴스별로 바꾸려면 compiler.approval_gate = InterruptGate() 로 덮는다.
    approval_gate: "ApprovalGateInterface" = StatelessGate()
    # pii-masking-integration §2.1: 클래스 기본값 — __new__ 픽스처가 깨지지 않도록.
    _pii_masker: PiiMessageMasker | None = None


    def __init__(
        self,
        tool_factory: ToolFactory,
        llm_factory: LLMFactoryInterface,
        logger: LoggerInterface,
        hooks: SupervisorHooks | None = None,
        agent_repository: AgentDefinitionRepositoryInterface | None = None,
        llm_model_repository: LlmModelRepositoryInterface | None = None,
        excel_analysis_workflow_getter: Callable[[], Any] | None = None,
        chart_max_count: int = 0,
        pipeline_llm_model: LlmModel | None = None,
        search_compress_threshold: int | None = None,
        search_pipeline_mode: str | None = None,
        # agent-stream-noise-fix §4.6: None 이면 큰 표 요약(워커·collect) 비활성.
        table_summary_policy: TableSummaryPolicy | None = None,
        document_template_repository=None,
        document_composer=None,
        document_generation_type_repository=None,
        document_generator=None,
        document_theme_reader=None,
        wiki_toc_provider=None,
        middleware_provider=None,
        presentation_generator=None,
        blueprint_repository=None,
        excel_generator=None,
        tool_catalog_repository=None,
        *,
        agent_timezone: str | None = None,
        # table-compute-worker §3.5: 파일 없는 표 계산 결과 상한
        table_compute_max_rows: int = TABLE_COMPUTE_MAX_ROWS,
        table_compute_max_cols: int = TABLE_COMPUTE_MAX_COLS,
        # claude-agent-e2e-fixes §5.4: 같은 워커 연속 호출 상한.
        # main.py 가 설정에서 주입.
        # 0(미주입)이면 비활성 — 수퍼바이저 프롬프트·라우팅 바이트 동일.
        max_consecutive_worker_calls: int = 0,
        # supervisor-early-finish-fix D-07: 빈 결과 판정 보조 문구.
        # config를 직접 import하지 않고 main.py가 정규화해 주입한다
        # (agent_timezone과 동일 규약). None이면 구조적 신호만 동작한다.
        empty_result_patterns: tuple[str, ...] | None = None,
        # worker-capability-denial-guard D-03: 능력 부정 판정 문구. 동일 규약 —
        # main.py가 정규화해 주입한다. None이면 판정이 꺼진다(무회귀).
        capability_denial_patterns: tuple[str, ...] | None = None,
        # draft-grounding-check §5.4: 근거 재작성 루프. 미주입이면 비활성(무회귀).
        grounded_generator: GroundedGenerator | None = None,
        draft_grounding_max_retries: int = 2,
        answer_grounding_max_retries: int = 1,
        # subagent-context-scope FR-08: 서브에이전트 입력 조립 전략. 미주입이면
        # 기본 전략([원 질문]+[참고 자료]+[현재 작업]).
        sub_agent_context_strategy: SubAgentContextStrategy | None = None,
        # chat-image-attachment D-03: 서브에이전트 provider 용 이미지 블록 재생성.
        # None 이면 서브에이전트는 이미지를 받지 못한다(마커).
        image_block_builder=None,
        image_detail: str = "high",
        # image-generation-tool Design §4.3: 이미지 생성 전용 노드 의존. None 이면 안내 노옵.
        image_generation_use_case=None,
        image_generation_max_per_turn: int = 4,
        # pii-masking-integration §2.1 / D-03: 외부 LLM 경계의 PII 마스킹.
        # None 이면 해제 — 미들웨어·프록시 모두 붙지 않는다(무회귀).
        pii_masker: PiiMessageMasker | None = None,
        # answer-citation-verification S8: 답변 인용 서비스(duck typing begin()).
        # None 이면 인용 지시·검증·정리 없이 기존 final_answer 그대로.
        citation_service: Any | None = None,
        # document-generator-evidence-budget §4.1: 생성기 근거 할당 정책.
        # 미주입이면 기본 정책(20,000자) — 버그 수정이라 끄는 경로를 두지 않는다.
        evidence_budget_policy: EvidenceBudgetPolicy | None = None,
        # sub-agent-handoff-quality §3.3: 하위 결과를 부모에 넘기기 전에 줄인다.
        # None 이면 기존 동작(원문 그대로).
        sub_agent_answer_condenser: Any | None = None,
    ) -> None:
        self._evidence_budget = evidence_budget_policy or EvidenceBudgetPolicy()
        self._sub_agent_answer_condenser = sub_agent_answer_condenser
        self._pii_masker = pii_masker
        self._citation_service = citation_service
        self._tool_factory = tool_factory
        self._llm_factory = llm_factory
        self._logger = logger
        self._hooks = hooks or DefaultHooks()
        self._agent_repository = agent_repository
        self._llm_model_repository = llm_model_repository
        # analysis-node-agent: 분석 노드의 엑셀 분기에서 재사용할 ExcelAnalysisWorkflow.
        # None이면 엑셀 분기 비활성 → 문맥 분석으로 graceful fallback.
        self._excel_analysis_workflow_getter = excel_analysis_workflow_getter
        # supervisor-chart-builder-node: 차트 최대 개수. 0이면 chart_builder 노드 비활성
        # (chart_router → quality_gate 직결, 하위호환).
        self._chart_max_count = chart_max_count
        # search-node-query-pipeline D3: rewrite/validate/compress용 경량 LLM 모델.
        # None이면 per-run 에이전트 LLM 사용 (하위호환).
        self._pipeline_llm_model = pipeline_llm_model
        self._search_compress_threshold = search_compress_threshold
        self._table_summary_policy = table_summary_policy
        # deep-search-pipeline FR-13: 미주입(None)은 하위호환 legacy — 경고 없음.
        # 알 수 없는 값은 생성 시점에 1회 경고하고 legacy로 폴백한다.
        self._search_pipeline_mode = self._normalize_search_mode(search_pipeline_mode)
        self._pipeline_llm_cache = None
        # document-template-extractor Design §4-1: 합성 노드 의존 (미주입 시 안내 노옵).
        self._document_template_repository = document_template_repository
        self._document_composer = document_composer
        # doc-generator §4-4: 생성 노드 의존 (미주입 시 안내 노옵 — D9).
        self._document_generation_type_repository = document_generation_type_repository
        self._document_generator = document_generator
        # document-theme D12: 실행 시 테마 조회 (active 여부만 판정, 미주입 시 테마 없음).
        self._document_theme_reader = document_theme_reader
        # wiki-agentic-navigation D1: 위키 목차 블록 공급자 (미주입 시 완전 비활성).
        self._wiki_toc_provider = wiki_toc_provider
        # builtin-middleware D6: 미들웨어 공급자 (미주입 시 미들웨어 0 — 무회귀).
        self._middleware_provider = middleware_provider
        # golden-sample-blueprint §2.1: 발표자료 생성 노드 의존 (미주입 시 안내 노옵).
        self._presentation_generator = presentation_generator
        self._blueprint_repository = blueprint_repository
        # excel-generator-node §2.1: 엑셀 생성 노드 의존 (미주입 시 안내 노옵).
        self._excel_generator = excel_generator
        self._table_compute_max_rows = table_compute_max_rows
        self._table_compute_max_cols = table_compute_max_cols
        self._max_consecutive_worker_calls = max_consecutive_worker_calls
        # Design Ref: mcp-tool-category-routing §5 D-08 — 도구 카테고리·호출
        # 상한 조회용 카탈로그 저장소. 미주입(None)이면 카탈로그 단계를 통째로
        # 건너뛰어 이 사이클 이전과 동일한 2단계 해석이 된다 (FR-14).
        self._tool_catalog_repository = tool_catalog_repository
        # runtime-datetime-context D3: [현재 날짜] 블록 기준 타임존 (main.py가
        # settings.agent_timezone 주입). None이면 블록 생략 — 기존 동작·테스트 무회귀.
        self._agent_timezone = agent_timezone
        # supervisor-early-finish-fix D-07: 미주입이면 빈 튜플 — 구조적 신호만 동작.
        self._empty_result_patterns = tuple(empty_result_patterns or ())
        # worker-capability-denial-guard D-03: 미주입이면 빈 튜플 — 판정 비활성.
        self._capability_denial_patterns = tuple(capability_denial_patterns or ())
        self._grounded = grounded_generator
        self._draft_grounding_max_retries = draft_grounding_max_retries
        self._answer_grounding_max_retries = answer_grounding_max_retries
        self._sub_agent_context_strategy = (
            sub_agent_context_strategy or TaskWithOriginStrategy()
        )
        self._image_block_builder = image_block_builder
        self._image_detail = image_detail
        self._image_generation_use_case = image_generation_use_case
        self._image_generation_max_per_turn = image_generation_max_per_turn

    async def compile(
        self,
        workflow: WorkflowDefinition,
        llm_model: LlmModel,
        request_id: str,
        temperature: float = 0.0,
        supervisor_config: SupervisorConfig | None = None,
        depth: int = 0,
        visited: set[str] | None = None,
        *,
        tracker: Optional[RunTracker] = None,
        callback: Optional["UsageCallback"] = None,
        run_id: Optional[RunId] = None,
        auth_ctx: AuthContext | None = None,
        include_user_context: bool = True,
        agent_id: str | None = None,
        subject_user_id: str | None = None,
        memory_block: str = "",
        pii_scope: PiiRunScope | None = None,
        tool_access: "ToolAccessSet | None" = None,
        excluded_sink: list | None = None,
        missing_sink: list | None = None,
        supplemental_grant: SupplementalGrant | None = None,
        reasoning_effort: str | None = None,
        direct_answer: bool = False,
        direct_answer_grounding: bool = True,
    ):
        # direct_answer — reference-direct-answer §4.2: 내부 호출자 opt-in. depth 0 이면
        # 워커·supervisor 없이 direct_answer 노드 1개 그래프를 돌려준다. 서브에이전트
        # 재귀에는 넘기지 않는다(depth>0 이면 무시).
        # direct_answer_grounding — direct-answer-grounding-policy §4.2: 직답의 근거
        # 판정 여부. 기본 True(기존 동작). 직답이 아니면 쓰지 않는다.
        # reasoning_effort — agent-reasoning-effort §2.2: 호출자가 이 그래프의 모델
        # 기준으로 이미 판정한 값. None 이면 LLM 생성 호출 형태가 변경 전과 같다.
        # 서브에이전트에는 넘기지 않는다 — 서브는 자기 저장값을 자기 모델로 판정.
        # supplemental_grant — graph-rag-foundation FR-20: 대화 경로만 넘기는 보조 검색
        # 허용값. None 이면 도구 생성 호출 형태가 변경 전과 같다(인자 미전달).
        # pii_scope — pii-masking-integration §3.1 (FR-08): 런 1개의 vault. 호출자
        # (RunAgentUseCase)가 만들어 넘기고 서브에이전트 재귀에도 그대로 전달한다.
        # subject_user_id — mcp-identity-header §1.1: MCP 신원 헤더의 실행 주체.
        # 인증 컨텍스트가 없는 스케줄·승인 재개 런도 채우므로 auth_ctx 와 별개다.
        # memory_block — agent-memory-injection §6.1 D1: 호출자(RunAgentUseCase)가
        # 조립한 사용자 메모리 블록. 기본 "" 이면 변경 전과 프롬프트 바이트 동일(D5).
        # 서브에이전트 재귀(_compile_sub_agent)에는 넘기지 않는다 — depth=0 한정(D4).
        # tool_access — tool-access-control §2.1 ①: 실행자 허용 도구 집합. None = 필터
        # 없음(기존 동작). 프로덕션 호출 지점이 넘기는지는 AST 계약 테스트가 고정한다.
        # excluded_sink — 권한으로 뺀 워커를 호출자에게 돌려주는 수집 리스트(서브에이전트 포함).
        # missing_sink — sub-agent-reference-integrity §3.3: 삭제되어 뺀 하위 에이전트를
        # 돌려주는 수집 리스트(중첩 포함). None 이어도 제외·안내·로그는 그대로 한다.
        NestingDepthPolicy.validate_depth(depth)

        # Design Ref: tool-access-control §2.1 ① — 판정은 워커 목록 한 지점에서 한다.
        # 전용 노드(문서·발표·이미지·엑셀)는 ToolFactory 를 거치지 않으므로 여기서
        # 빼야 덮인다. 권한 제외는 '도구 생성 실패'가 아니라서 failed_worker_ids 에
        # 넣지 않는다 — 전부 빠져도 대화형으로 컴파일된다.
        excluded_notice = ""
        # reference-direct-answer Analysis G1: 직답은 도구를 만들지 않는다 —
        # 권한 제외 안내·제외 목록을 만들지 않는다.
        direct = direct_answer and depth == 0
        if tool_access is not None and not direct:
            kept_workers, excluded_workers = partition_tool_workers(
                tool_access, workflow.workers
            )
            if excluded_workers:
                workflow = dataclasses.replace(workflow, workers=kept_workers)
                excluded_notice = excluded_tools_notice(excluded_workers)
                if excluded_sink is not None:
                    excluded_sink.extend(excluded_workers)
                self._logger.info(
                    "tool workers excluded — no permission",
                    request_id=request_id, depth=depth,
                    run_id=str(run_id) if run_id is not None else None,
                    tool_ids=[w.tool_id for w in excluded_workers],
                )

        config = supervisor_config or SupervisorConfig()
        self._logger.info(
            "WorkflowCompiler compile start",
            request_id=request_id,
            worker_count=len(workflow.workers),
            provider=llm_model.provider,
            model_name=llm_model.model_name,
            depth=depth,
        )
        # Design §6.1: scope 없이 불려도 경계는 유지한다.
        # 호출자가 scope를 빠뜨려도 우회가 되지 않게 한다.
        if self._pii_masker is not None and pii_scope is None:
            pii_scope = self._pii_masker.new_scope()
        try:
            # Design Ref: pii-masking-integration §2.1 (FR-05) — raw 는 create_agent
            # 워커 전용(미들웨어가 경계). 그 외 노드는 guarded 를 받는다.
            raw_llm = (
                self._llm_factory.create(llm_model, temperature)
                if reasoning_effort is None
                else self._llm_factory.create(
                    llm_model, temperature, reasoning_effort=reasoning_effort,
                )
            )
            llm = self._guard_llm(raw_llm, pii_scope)
            policy = QualityGatePolicy()

            # Design Ref: agent-memory-injection §6.1 D2 — prepend 블록 조립 헬퍼.
            # user_context_block·datetime_block은 검색 파이프라인·워커에도 전달되고,
            # 메모리·wiki 목차는 supervisor/final_answer 프롬프트(prefix)에만 실린다.
            (
                user_context_block, datetime_block, wiki_toc_block, prefix,
            ) = await self._render_prepend_blocks(
                auth_ctx=auth_ctx,
                include_user_context=include_user_context,
                memory_block=memory_block,
                workflow=workflow,
                agent_id=agent_id,
                request_id=request_id,
            )
            # Design Ref: sub-agent-reference-integrity §3.3 — 삭제된 하위는 생성 실패가
            # 아니므로 워커 목록에서 뺀다. 전부 빠져도 대화형으로 조립된다.
            sub_definitions: dict[str, AgentDefinition] = {}
            missing_notice = ""
            if not direct:
                workflow, sub_definitions, missing_notice = (
                    await self._drop_missing_sub_agents(
                        workflow, depth=depth, visited=visited or set(),
                        request_id=request_id, run_id=run_id,
                        missing_sink=missing_sink,
                        viewer_user_id=subject_user_id,
                        viewer_department_ids=(
                            auth_ctx.department_ids if auth_ctx else ()
                        ),
                    )
                )
            # tool-access-control FR-11: 제외 안내는 supervisor·final_answer 가 함께 본다.
            effective_supervisor_prompt = (
                prefix + excluded_notice + missing_notice + workflow.supervisor_prompt
            )
            # Design Ref: reference-direct-answer §2.1
            # — 워커·MCP·미들웨어 조립 전에 끝낸다
            if direct:
                return self._compile_direct(
                    llm, effective_supervisor_prompt, request_id,
                    self._step_wrapper(tracker, callback, run_id),
                    grounding=direct_answer_grounding,
                )

            # ToolFactory가 bind_auth_ctx를 지원하면 현재 auth_ctx 주입.
            # (Phase 5에서 ToolFactory에 메서드 추가됨)
            if hasattr(self._tool_factory, "bind_auth_ctx"):
                self._tool_factory.bind_auth_ctx(auth_ctx)

            # builtin-middleware D6: 적용 플랜 준비 — 최상위(depth=0) 1회.
            # sub_agent 재귀에는 미전달. agent_id 미상이면 enforced만
            # (default_builtin=False — 사용자 opt-out 무시 방지).
            middleware_plan = None
            if depth == 0 and self._middleware_provider is not None:
                middleware_plan = await self._middleware_provider.prepare(
                    agent_id, request_id, default_builtin=False
                )

            # Design Ref: mcp-tool-category-routing §5 D-09 —
            # 도구 카테고리·호출 상한은 compile()당 1회만 조회한다.
            catalog_meta = await self._load_catalog_metadata(request_id)

            # approval-gate Design §2.2: 게이트 발동은 두 축의 합성이다.
            #   도구 축 = tool_catalog.requires_approval ("무엇이 위험한가")
            #   에이전트 축 = 적용 미들웨어 ∪ enforced ("누가 통제받는가")
            # 둘 다 compile()당 1회만 해석하고 워커 루프에서 조합한다.
            gated_tool_ids = GatedWorkerPolicy.collect_gated_tool_ids(catalog_meta)
            # approval-gate-run-termination D-01 (Plan FR-08): 에이전트에 게이트가
            # 없어도 승인 필요 도구가 있으면 도메인 기본 게이트 — fail-closed.
            gate_settings = self._effective_gate_settings(
                middleware_plan, workflow.workers, gated_tool_ids,
                agent_id=agent_id, request_id=request_id,
            )

            worker_map: dict[str, object] = {}
            # search/analysis 처럼 LLM 래핑 없이 직접 실행되는 "함수형 노드" id 집합.
            # 노드 등록 시 _wrap_worker 우회 판별에 사용(취약한 isinstance 휴리스틱 대체).
            function_node_ids: set[str] = set()
            # analysis-chart-router: analysis 카테고리 워커는 직후 chart_router로 보낸다.
            analysis_worker_ids: set[str] = set()
            # mcp-tool-category-routing §5 D-07 (FR-11): 런당 1회로 제한할 워커.
            # collect 한정 — search는 REGISTRY 분류라 관리자 지정 없이 동작이
            # 바뀌므로 제외한다(module-3 개정, FR-14 취지 보존).
            collect_worker_ids: list[str] = []
            # action-category-compose-node D-11: action 워커도 런당 1회 — 재개 런에서
            # supervisor가 같은 워커를 다시 태워 이중 작성·이중 발송하는 경로 차단.
            action_worker_ids: list[str] = []
            # supervisor-early-finish-fix D-06 / 열린질문 Q-01 확정:
            # '빈 결과' 판정 대상 = 외부에서 자료를 수집하는 워커만.
            # 제외 — sub_agent·생성 노드(문서/발표/엑셀)·analysis: 빈 산출이
            #   정상일 수 있어 오탐을 만든다.
            # 제외 — wiki 워커: 지식 열람이라 본문이 짧은 것이 정상이고(구조적
            #   신호 오탐), 실패 처리는 이미 [직전 수집 실패] 경로가 담당한다.
            empty_signal_worker_ids: set[str] = set()
            # Analysis Gap-01 (FR-12): 워커별로 실제 적용된 도구 호출 상한.
            # _wrap_worker가 '상한 도달' 판정에 쓴다. wiki 분기(D-06)는 상한이
            # 없으므로 담지 않는다 — None이면 횟수만 기록된다.
            worker_run_limits: dict[str, int] = {}
            # Design Ref: fix-mcp-tool-call-not-reaching-server §6.2 —
            # 도구 생성에 실패해 그래프에서 제외된 워커. supervisor 목록에서도 뺀다.
            failed_worker_ids: set[str] = set()

            for worker_def in workflow.workers:
                if worker_def.worker_type == "sub_agent":
                    sub_node = await self._compile_sub_agent(
                        worker_def=worker_def,
                        llm_model=llm_model,
                        request_id=request_id,
                        temperature=temperature,
                        supervisor_config=config,
                        depth=depth + 1,
                        visited=visited or set(),
                        tracker=tracker,
                        callback=callback,
                        run_id=run_id,
                        auth_ctx=auth_ctx,
                        include_user_context=include_user_context,
                        subject_user_id=subject_user_id,
                        pii_scope=pii_scope,
                        # tool-access-control §2.1 ③: 하위 그래프도 같은 실행자 기준
                        tool_access=tool_access,
                        excluded_sink=excluded_sink,
                        missing_sink=missing_sink,
                        resolved=sub_definitions.get(worker_def.worker_id),
                        # graph-rag-foundation FR-20: 같은 호출자 → 같은 허용값
                        supplemental_grant=supplemental_grant,
                    )
                    worker_map[worker_def.worker_id] = sub_node
                    # subagent-context-scope FR-10: 래퍼가 이미 노드 함수다.
                    # 누락 시 _wrap_worker가 함수에 .ainvoke를 호출해 런 실패
                    # (회귀 3a25eb7 — isinstance 휴리스틱 → id 집합 전환 때 빠짐).
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # Design Ref: worker-context-injection §4.1 (FR-03, GAP-01) —
                # 생성 노드는 LLM 호출이 주입 생성기 내부에서 일어나 컴파일러에
                # 프롬프트 훅이 없었다. 각 생성기 계약에 블록을 전달한다.
                # 외부 도구를 호출하지 않으므로 도구 사용 규범은 제외한다.
                generator_context_block = render_worker_context_block(
                    agent_prompt=workflow.supervisor_prompt,
                    worker_description=worker_def.description,
                    tool_names=None,
                    include_tool_norm=False,
                )

                # document-template-extractor Design §4-1: 전용 합성 노드.
                # ToolFactory 미경유 (단일 툴 react agent 미채택 — Plan §3-3).
                if worker_def.tool_id == "document_extractor":
                    worker_map[worker_def.worker_id] = (
                        self._create_document_extractor_node(
                            llm, worker_def,
                            auth_ctx=auth_ctx, request_id=request_id,
                            worker_context_block=generator_context_block,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # doc-generator Design §4-4: 전용 생성 노드 (추출기 동형).
                # 조사·분석은 상류 워커 담당 — 노드는 누적 컨텍스트만 소비 (D1).
                if worker_def.tool_id == "document_generator":
                    worker_map[worker_def.worker_id] = (
                        self._create_document_generator_node(
                            llm, worker_def,
                            auth_ctx=auth_ctx, request_id=request_id,
                            worker_context_block=generator_context_block,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # golden-sample-blueprint §2.2: 발표자료 생성 노드 (문서생성기 동형).
                if worker_def.tool_id == "presentation_generator":
                    worker_map[worker_def.worker_id] = (
                        self._create_presentation_generator_node(
                            llm, worker_def,
                            auth_ctx=auth_ctx, request_id=request_id,
                            callback=callback,
                            worker_context_block=generator_context_block,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # image-generation-tool Design §4.3 / D-01: 이미지 생성 전용 노드.
                # ToolFactory 미경유 — 구조화 출력·생성·저장·상한·원장을 노드가 완결.
                if worker_def.tool_id == "image_generate":
                    worker_map[worker_def.worker_id] = (
                        self._create_image_generate_node(
                            llm, worker_def,
                            auth_ctx=auth_ctx, request_id=request_id,
                            worker_context_block=generator_context_block,
                            subject_user_id=subject_user_id,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # excel-generator-node §2.1: 엑셀 생성 전용 노드 (문서생성기 동형).
                # ToolFactory 미경유 — 소싱·저장·링크까지 노드가 완결.
                # table-compute-worker §3.3 C-1: 같은 tool_id 의 계산 전용 워커
                if is_table_compute(worker_def):
                    worker_map[worker_def.worker_id] = self._create_table_compute_node(
                        llm, worker_def, auth_ctx=auth_ctx, request_id=request_id,
                        worker_context_block=generator_context_block,
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue
                if worker_def.tool_id == "excel_export":
                    worker_map[worker_def.worker_id] = (
                        self._create_excel_generator_node(
                            llm, worker_def,
                            auth_ctx=auth_ctx, request_id=request_id,
                            worker_context_block=generator_context_block,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    continue

                # approval-gate-run-termination D-03 (Plan FR-11): 미분류 승인 필요
                # 도구는 초안 작성 노드(action)로 승격 — implicit 이면 폴백 허용.
                category, implicit_action = GatedCategoryPolicy.promote(
                    self._resolve_category(worker_def, catalog_meta),
                    gated=self._should_gate_worker(
                        worker_def, gate_settings, gated_tool_ids,
                    ),
                )

                # analysis 노드는 도구를 직접 쓰지 않으므로 tool 생성을 생략한다.
                if category == "analysis":
                    # Design Ref: worker-context-injection §4.1 (FR-03, GAP-01) —
                    # 에이전트 프롬프트는 이미 받고 있었으나 자기 역할은 몰랐다.
                    # 도구가 없으므로 도구 사용 규범은 제외한다.
                    worker_map[worker_def.worker_id] = self._create_analysis_node(
                        llm, worker_def.worker_id,
                        render_worker_context_block(
                            agent_prompt=workflow.supervisor_prompt,
                            worker_description=worker_def.description,
                            tool_names=None,
                            include_tool_norm=False,
                        ),
                    )
                    function_node_ids.add(worker_def.worker_id)
                    analysis_worker_ids.add(worker_def.worker_id)
                    continue

                # Design Ref: fix-mcp-tool-call-not-reaching-server §6.1 E6 —
                # 레거시 mcp_{server} 워커는 서버의 도구 전체를 받아야 한다.
                # 첫 도구만 넘기면 나머지는 LLM 도구 목록에 없어 호출이 성립하지
                # 않고 MCP 서버에 요청이 가지 않는다(module-1 실측).
                mcp_ref = parse_mcp_tool_id(worker_def.tool_id)
                if mcp_ref is not None:
                    # Design Ref: §6.2 — MCP 서버 1개 장애가 에이전트 전체를
                    # 죽이지 않도록 워커 단위로 격리한다. tool_registry가 서버
                    # 단위로 쓰는 격리 철학을 워커 레벨에 맞춘 것.
                    # 배선 오류(E1/E2)는 격리 대상이 아니다 — 조용한 실패 재발 방지.
                    # tool-access-control FR-12: 레거시 서버 단위 참조는 허용 도구만
                    # 바인딩한다 (None = admin, 전부). 개별 도구 참조는 위 필터로 끝.
                    name_filter: dict = {}
                    if tool_access is not None and mcp_ref.is_server_level:
                        name_filter["allowed_tool_names"] = (
                            tool_access.allowed_mcp_tool_names(mcp_ref.server_id)
                        )
                    try:
                        worker_tools = await self._tool_factory.create_all_async(
                            worker_def.tool_id, request_id,
                            tool_config=worker_def.tool_config,
                            subject_user_id=subject_user_id,
                            **name_filter,
                        )
                    except McpWiringError:
                        # Design Ref: §6.2 — 배선 누락은 개발자 실수다.
                        # 격리하면 워커만 조용히 사라져 이 사이클의 실패 모드가
                        # 그대로 재발한다. 즉시 드러나도록 전파한다.
                        raise
                    except Exception as e:
                        self._logger.error(
                            "MCP worker tool creation failed",
                            request_id=request_id,
                            worker_id=worker_def.worker_id,
                            tool_id=worker_def.tool_id,
                            exception=e,
                        )
                        failed_worker_ids.add(worker_def.worker_id)
                        continue
                else:
                    worker_tools = [self._tool_factory.create(
                        worker_def.tool_id, request_id,
                        tool_config=worker_def.tool_config,
                        **(
                            {"supplemental_grant": supplemental_grant}
                            if supplemental_grant is not None else {}
                        ),
                    )]
                # search 노드·wiki 분기는 단일 도구 계약을 유지한다.
                tool = worker_tools[0]

                # Design Ref: worker-context-injection §4.1 (FR-02/03) —
                # 워커 react agent는 supervisor_prompt도 자기 역할도 보지 못해
                # 도구 인자를 지어냈다. 블록은 항상 datetime 뒤·노드별 기존
                # 지시 앞에만 붙이며 기존 지시 문자열은 건드리지 않는다.
                worker_context_block = render_worker_context_block(
                    agent_prompt=workflow.supervisor_prompt,
                    worker_description=worker_def.description,
                    tool_names=_tool_names(worker_tools),
                )

                # Design Ref: action-category-compose-node §2.1 / D-02·D-03·D-09·D-12 —
                # 명시 action은 react가 아니라 '작성 1회 → 도구 1회 호출' 함수 노드.
                # 본문 키를 정할 수 없으면 워커만 격리한다(§6.1 #1, fail-closed).
                if category == "action":
                    action_node = self._create_action_worker_node(
                        worker_def, tool, llm, request_id=request_id,
                        gated=self._should_gate_worker(
                            worker_def, gate_settings, gated_tool_ids,
                        ),
                        user_context_block=user_context_block,
                        datetime_block=datetime_block,
                        worker_context_block=worker_context_block,
                        implicit=implicit_action,
                    )
                    if action_node is None and implicit_action:
                        # D-03: 암묵 승격은 격리 대신 react+게이트로 폴백한다.
                        category = None
                    elif action_node is None:
                        failed_worker_ids.add(worker_def.worker_id)
                        continue
                if category == "action":
                    worker_map[worker_def.worker_id] = action_node
                    function_node_ids.add(worker_def.worker_id)
                    # D-12: 작성은 수집이 아니다 — empty_signal 판정 대상에서 제외.
                    action_worker_ids.append(worker_def.worker_id)
                    continue

                if category in ("search", "collect"):
                    # deep-search-pipeline FR-13: 모드에 따라 legacy/deep 팩토리 선택.
                    # mcp-tool-category-routing §5 D-03 (FR-05): collect는 react
                    # 루프 없는 단일샷 노드 — 산출이 도구 원본이라 하류가 근거로 쓴다.
                    worker_map[worker_def.worker_id] = (
                        self._create_worker_node_for_category(
                            category=category,
                            worker_id=worker_def.worker_id,
                            tool_id=worker_def.tool_id,
                            tool=tool,
                            llm=llm,
                            user_context_block=user_context_block,
                            datetime_block=datetime_block,  # §D4 (FR-05a)
                            # worker-context-injection §4.1 (FR-03, GAP-01):
                            # 실제 검색어·도구 인자를 작성하는 LLM이 에이전트 맥락을
                            # 모르면 근거 없는 값을 지어낸다.
                            worker_context_block=worker_context_block,
                        )
                    )
                    function_node_ids.add(worker_def.worker_id)
                    # D-06: search/collect는 수집이 목적 — 판정 대상.
                    empty_signal_worker_ids.add(worker_def.worker_id)
                    if category == "collect":
                        collect_worker_ids.append(worker_def.worker_id)
                else:
                    if worker_def.tool_id == "wiki_read" and wiki_toc_block:
                        # D1: 워커 LLM도 목차를 봐야 열람할 문서 id를 고를 수 있다.
                        # wiki-folder-summaries D6: 폴더 지도 모드면 wiki_list를
                        # 동봉해 지도→진입→열람 체인이 한 react 루프에서 완결.
                        is_folder_mode = wiki_toc_block.startswith(
                            WIKI_FOLDER_HEADER_TAG
                        )
                        wiki_tools = [tool]
                        instruction = _WIKI_WORKER_INSTRUCTION
                        # tool-access-control §2.1 ④: 동봉 도구도 따로 판정한다. 불허면
                        # 폴더 지도 지시도 쓰지 않는다(없는 도구를 쓰라고 안내하지 않게).
                        if is_folder_mode and tool_access is not None and not tool_access.allows("wiki_list"):
                            self._logger.info(
                                "wiki_list bundling skipped — no permission",
                                request_id=request_id,
                            )
                        elif is_folder_mode:
                            instruction = _WIKI_FOLDER_WORKER_INSTRUCTION
                            try:
                                wiki_tools.append(
                                    self._tool_factory.create(
                                        "wiki_list", request_id
                                    )
                                )
                            except ValueError as e:
                                # 미배선 시 동봉 생략 — wiki_read 단독 폴백
                                self._logger.warning(
                                    "wiki_list bundling skipped",
                                    request_id=request_id, exception=e,
                                )
                        worker_agent = create_agent(
                            # pii-masking-integration §2.1: 워커는 raw 모델 + 미들웨어.
                            model=raw_llm, tools=wiki_tools,
                            # name → 모델 산출 AIMessage.name (OpenAI 64자 상한)
                            name=clamp_llm_name(worker_def.worker_id),
                            # §D5 + worker-context-injection §4.1:
                            # 날짜 → 워커 컨텍스트 → 목차 → 기존 지시
                            system_prompt=(
                                datetime_block + worker_context_block
                                + wiki_toc_block + instruction
                            ),
                            # mcp-tool-category-routing §5 D-06: wiki 분기는
                            # 호출 상한 예외 — 폴더 모드가 지도→wiki_list→
                            # wiki_read로 최소 2회를 쓰는 기존 워크플로우를 지킨다.
                            middleware=(
                                self._pii_middleware(pii_scope)
                                + _instantiate(middleware_plan)
                                + self._approval_gate_middleware(
                                    worker_def=worker_def,
                                    gate_settings=gate_settings,
                                    gated_tool_ids=gated_tool_ids,
                                )
                                + self._table_summary_middleware()
                            ),
                        )
                    else:
                        # §D5 (FR-05b) + worker-context-injection §4.1 (FR-02):
                        # 날짜 블록 + 워커 컨텍스트 블록. 둘 다 비면 넘기지 않는다
                        # (미배선 시 기존 호출 형태 보존).
                        combined_prompt = datetime_block + worker_context_block
                        worker_kwargs = (
                            {"system_prompt": combined_prompt} if combined_prompt else {}
                        )
                        # mcp-tool-category-routing §5 D-05 (FR-10): 미분류
                        # react 워커의 도구 호출 예산. 관찰된 4~5회 반복 호출을
                        # 워커 내부에서 봉쇄한다. 워커마다 새 인스턴스 (D6).
                        budget = self._tool_call_budget_middleware(
                            tool_id=worker_def.tool_id,
                            catalog_meta=catalog_meta,
                            is_wiki_branch=False,
                        )
                        if budget:
                            # Analysis Gap-01: 관측을 위해 적용 상한을 기록한다.
                            worker_run_limits[worker_def.worker_id] = (
                                budget[0].run_limit
                            )
                        worker_agent = create_agent(
                            model=raw_llm, tools=worker_tools,
                            # name → 모델 산출 AIMessage.name (OpenAI 64자 상한)
                            name=clamp_llm_name(worker_def.worker_id),
                            # FR-03: PII 미들웨어는 맨 앞 — 재시도·폴백이 안쪽에서
                            # 돌고 승인 게이트는 원복된 인자를 본다.
                            middleware=(
                                self._pii_middleware(pii_scope)
                                + _instantiate(middleware_plan)
                                + budget
                                + self._approval_gate_middleware(
                                    worker_def=worker_def,
                                    gate_settings=gate_settings,
                                    gated_tool_ids=gated_tool_ids,
                                )
                                + self._table_summary_middleware()
                            ),
                            **worker_kwargs,
                        )
                    worker_map[worker_def.worker_id] = worker_agent
                    # D-06: 미분류 react 워커는 외부 도구로 수집한다 — 판정 대상.
                    # wiki 워커는 지식 열람이라 제외 (Q-01).
                    if worker_def.tool_id not in ("wiki_read", "wiki_list"):
                        empty_signal_worker_ids.add(worker_def.worker_id)

            # final-answer-node D2: answer_agent 가상 워커 방식 제거 —
            # 최종 답변은 supervisor의 선택이 아닌 라우팅(route_to_worker_or_final)이 보장.
            # Design Ref: §6.2 — 도구 생성에 실패한 워커는 supervisor가 라우팅할 수
            # 없다. 전부 실패했다면 빈 그래프를 만드는 대신 실패시킨다(U14).
            workers_for_supervisor = [
                w for w in workflow.workers if w.worker_id not in failed_worker_ids
            ]
            if workflow.workers and not workers_for_supervisor:
                raise ValueError(
                    "All workers failed tool creation — cannot compile workflow "
                    f"(failed: {sorted(failed_worker_ids)})"
                )

            # 첨부/시각화 라우팅: analysis 워커가 있고 외부 주입 훅이 없을(기본) 때만
            # AttachmentRoutingHooks로 대체. 명시적 주입 훅은 존중(테스트/확장).
            # viz_policy는 chart_router와 동일 정책 — 강제 라우팅·prompt·라우터 판단 정렬.
            effective_hooks = self._hooks
            viz_policy = None
            if analysis_worker_ids:
                viz_policy = VisualizationRoutingPolicy()
                if isinstance(self._hooks, DefaultHooks):
                    effective_hooks = AttachmentRoutingHooks(
                        sorted(analysis_worker_ids), viz_policy=viz_policy,
                        logger=self._logger,
                    )

            # mcp-tool-category-routing §5 D-07 (FR-11): collect 워커 재라우팅 상한.
            # 위에서 정해진 훅을 감싸므로 첨부·시각화 강제 라우팅 판단은 보존된다.
            # collect 워커가 없으면 감싸지 않는다 — 기존 동작 그대로 (FR-14).
            capped_worker_ids = collect_worker_ids + action_worker_ids
            if capped_worker_ids:
                effective_hooks = WorkerRunCapHooks(
                    effective_hooks, sorted(capped_worker_ids),
                    logger=self._logger,
                )

            # approval-gate-run-termination D-02: 노드가 만들어진 게이트 워커만.
            sub_agent_worker_ids = frozenset(
                w.worker_id for w in workflow.workers if w.worker_type == "sub_agent"
            )
            # Analysis G2: 도구를 호출하지 않는 analysis 노드는 제외 — 안내는 게이트가
            # 실제로 걸리는 워커(action 노드·react+게이트)에만 붙는다.
            gated_worker_ids = frozenset(
                w.worker_id for w in workers_for_supervisor
                if w.worker_id in worker_map
                and w.worker_id not in analysis_worker_ids
                and self._should_gate_worker(w, gate_settings, gated_tool_ids)
            )
            supervisor_fn = create_supervisor_node(
                llm=llm,
                workers=workers_for_supervisor,
                supervisor_prompt=effective_supervisor_prompt,
                hooks=effective_hooks,
                logger=self._logger,
                analysis_worker_ids=sorted(analysis_worker_ids),
                viz_policy=viz_policy,
                # doc-generator D6: 문서 생성 라우팅 판단 기준 (강제 아님)
                docgen_guidance_block=self._render_docgen_guidance_block(
                    workflow.workers, catalog_meta
                ),
                # wiki-guided-routing D3/D4: 위키 지침 우선 기준(조건부) + 실패 폴백용
                # wiki 워커 id. 목차가 없거나 wiki 워커가 없으면 둘 다 빈 문자열.
                wiki_guidance_block=self._render_wiki_guidance_block(
                    workers_for_supervisor, wiki_toc_block
                ),
                # G-06: 빌트인 wiki_read는 문서 0건 에이전트에도 있다 — 목차가 없으면
                # 실패 블록의 "위키 확인" 안내도 꺼야 하므로 id를 넘기지 않는다.
                wiki_worker_id=(
                    _wiki_worker_id(workers_for_supervisor) if wiki_toc_block else ""
                ),
                # approval-gate-run-termination §4.2: 게이트 워커 안내 (빈 집합=바이트 동일)
                gated_worker_ids=gated_worker_ids,
                max_consecutive_worker_calls=self._max_consecutive_worker_calls,
            )
            quality_gate_fn = create_quality_gate_node(
                policy=policy, logger=self._logger,
            )

            # M3 (AGENT-OBS-003): 노드 함수를 track_step 컨텍스트 매니저로 감싸
            # ai_run_step 자동 영속화 + ai_tool_call.step_id / ai_llm_call.step_id FK 자동 연결.
            # tracker/callback/run_id 중 하나라도 None이면 원본 fn 그대로 반환 (관측성 비활성).
            # reference-direct-answer §11.2-3: 직답 그래프도 같이 쓰도록 메서드로 추출.
            _wrap_step = self._step_wrapper(tracker, callback, run_id)

            graph = StateGraph(SupervisorState)
            graph.add_node(
                "supervisor",
                _wrap_step("supervisor", NodeType.SUPERVISOR, supervisor_fn),
            )
            # agent-instruction-required: 워커 0개(순수 대화형)면 quality_gate로
            # 향하는 진입 간선이 없어 고아 노드가 된다 → 워커가 있을 때만 등록.
            if worker_map:
                graph.add_node(
                    "quality_gate",
                    _wrap_step("quality_gate", NodeType.GATE, quality_gate_fn),
                )

            for worker_id, worker_agent in worker_map.items():
                if worker_id in function_node_ids:
                    node_fn = worker_agent
                else:
                    # Analysis Gap-01 (FR-12): 이 워커에 적용된 상한을
                    # 함께 넘겨 '상한 도달' 여부까지 이력에 남긴다.
                    node_fn = self._wrap_worker(
                        worker_id, worker_agent,
                        tool_call_limit=worker_run_limits.get(worker_id),
                    )
                # supervisor-early-finish-fix D-06: 수집 워커 4개 팩토리를 여기
                # 한 지점에서 덮는다. _wrap_step 안쪽에 둬야 추적 미배선 경로
                # (tracker None → 원본 반환)에서도 신호가 살아남는다.
                if worker_id in empty_signal_worker_ids:
                    node_fn = _with_empty_signal(node_fn, self._empty_result_patterns)
                # worker-capability-denial-guard D-04: 전 워커. 빈 결과 데코레이터
                # 바깥에서 감싸 두 신호가 같은 out dict에 독립적으로 실린다.
                node_fn = _with_denial_signal(
                    node_fn, self._capability_denial_patterns,
                )
                graph.add_node(
                    worker_id,
                    _wrap_step(worker_id, NodeType.WORKER, node_fn),
                )

            # final-answer-node D4: 최상위(depth=0) 그래프에만 최종 답변 노드 등록.
            # sub_agent는 원시 결과를 부모에게 그대로 반환(토큰 이중 정제 방지).
            # 프롬프트는 사용자 컨텍스트 블록이 포함된 effective_supervisor_prompt 사용.
            if depth == 0:
                graph.add_node(
                    "final_answer",
                    _wrap_step(
                        "final_answer",
                        NodeType.OTHER,
                        self._create_final_answer_node(
                            llm, effective_supervisor_prompt,
                            # denial-guard Act-1 Gap-04: supervisor와 같은 워커
                            # 설명 목록 — 능력 부정 주의 블록 발동 시에만 실린다.
                            worker_descriptions="\n".join(
                                f"- {w.worker_id}: {w.description}"
                                for w in workers_for_supervisor
                            ),
                            request_id=request_id,
                        ),
                    ),
                )

            # analysis-chart-router: analysis 워커가 있을 때만 라우터 노드 등록.
            if analysis_worker_ids:
                chart_router_fn = create_chart_router_node(
                    policy=VisualizationRoutingPolicy(),
                    logger=self._logger,
                    classifier=LangChainVisualizationClassifier(llm),
                )
                graph.add_node(
                    "chart_router",
                    _wrap_step("chart_router", NodeType.OTHER, chart_router_fn),
                )
                # supervisor-chart-builder-node: chart_max_count>0일 때만 빌더 노드 등록.
                # 빌더는 compile 내 per-run llm으로 생성(에이전트 모델 일관, classifier와 동일).
                if self._chart_max_count > 0:
                    chart_builder = LangChainChartBuilder(
                        llm=llm,
                        logger=self._logger,
                        style_policy=ChartStylePolicy(),
                        max_count=self._chart_max_count,
                    )
                    graph.add_node(
                        "chart_builder",
                        _wrap_step(
                            "chart_builder",
                            NodeType.OTHER,
                            create_chart_builder_node(chart_builder, self._logger),
                        ),
                    )

            graph.set_entry_point("supervisor")

            route_map = {wid: wid for wid in worker_map}
            route_map["__end__"] = END
            if depth == 0:
                # FINISH 시 워커 실행 이력이 있으면 final_answer 필수 경유 (D1).
                route_map["final_answer"] = "final_answer"
                # supervisor-early-finish-fix D-05: 되물음 1회 경로(자기순환).
                # 상한은 finish_challenge_pending 수명주기가 보장한다 — supervisor가
                # 재진입 시 플래그를 소진하므로 두 번째 FINISH는 통과한다.
                route_map["supervisor"] = "supervisor"
                graph.add_conditional_edges(
                    "supervisor", route_to_worker_or_final, route_map,
                )
            else:
                graph.add_conditional_edges("supervisor", route_to_worker, route_map)

            for worker_id in worker_map:
                if worker_id in analysis_worker_ids:
                    # analysis 워커 직후에만 라우터 경유 (그 외 워커는 quality_gate 직결).
                    graph.add_edge(worker_id, "chart_router")
                elif worker_id in gated_worker_ids or worker_id in sub_agent_worker_ids:
                    # Analysis G3: 서브 에이전트는 내부 게이트 여부를 컴파일 시점에
                    # 알 수 없어 항상 조건부 — 신호가 없으면 기존과 같은 quality_gate.
                    # approval-gate-run-termination D-02 (Plan FR-01): 승인 대기면
                    # supervisor·quality_gate 재진입 없이 종료. 비게이트 간선은 불변.
                    graph.add_conditional_edges(
                        worker_id, route_after_gated_worker,
                        {"end": END, "quality_gate": "quality_gate"},
                    )
                else:
                    graph.add_edge(worker_id, "quality_gate")

            if analysis_worker_ids:
                if self._chart_max_count > 0:
                    # visualize → chart_builder → quality_gate, text → quality_gate
                    graph.add_conditional_edges(
                        "chart_router",
                        route_after_chart_router,
                        {"visualize": "chart_builder", "text": "quality_gate"},
                    )
                    graph.add_edge("chart_builder", "quality_gate")
                else:
                    # 하위호환: 빌더 비활성 시 라우터는 viz_decision만 기록하고 진행.
                    graph.add_edge("chart_router", "quality_gate")

            if depth == 0:
                # final-answer-node D3: 워커별 quality_gate를 이미 통과했으므로 END 직행.
                graph.add_edge("final_answer", END)

            # quality_gate는 워커가 있을 때만 등록되므로 발신 간선도 동일 조건.
            if worker_map:
                qg_route_map = {"supervisor": "supervisor"}
                for wid in worker_map:
                    qg_route_map[wid] = wid
                graph.add_conditional_edges(
                    "quality_gate", route_after_quality, qg_route_map
                )

            compiled = graph.compile()
            self._logger.info("WorkflowCompiler compile done", request_id=request_id)
            return compiled
        except Exception as e:
            self._logger.error(
                "WorkflowCompiler compile failed", exception=e, request_id=request_id,
            )
            raise

    async def _render_prepend_blocks(
        self,
        *,
        auth_ctx: AuthContext | None,
        include_user_context: bool,
        memory_block: str,
        workflow: WorkflowDefinition,
        agent_id: str | None,
        request_id: str,
    ) -> tuple[str, str, str, str]:
        """(user_context_block, datetime_block, wiki_toc_block, prefix) 조립.

        Design Ref: agent-memory-injection §6.1 D2/D3 —
        순서: 날짜 → 사용자 → 메모리 → wiki 목차 (→ 본문은 호출자가 붙인다).

        - agent-user-context §4.4.2: include_user_context=False면 사용자 블록 생략
          (system bot 등). auth_ctx=None이면 렌더가 빈 문자열 — graceful.
          rag-auth-filter-fix D5: 같은 게이팅의 사용자 블록을 search 파이프라인에도 전달.
        - Plan FR-02: 메모리 블록은 사용자 블록과 게이팅을 공유한다.
        - runtime-datetime-context §D6/§D7: 날짜는 include_user_context와 무관
          (시스템 봇도 날짜는 받는다). 요청당 1회 렌더 → 자정 경계 불일치 방지.
        - wiki-agentic-navigation D1/D2: wiki_read 워커 + provider + agent_id
          일 때만 목차 조회. 목차는 supervisor prepend + wiki_read 워커 prompt
          이중 주입. subagent-wiki-scope: 하위 에이전트도 자기 id로 받는다.
        """
        user_context_block = (
            render_user_context_block(auth_ctx) if include_user_context else ""
        )
        effective_memory = memory_block if include_user_context else ""
        datetime_block = render_datetime_block(
            self._agent_timezone, logger=self._logger
        )
        wiki_toc_block = ""
        has_wiki_read = any(w.tool_id == "wiki_read" for w in workflow.workers)
        if has_wiki_read and self._wiki_toc_provider is not None and agent_id:
            wiki_toc_block = await self._wiki_toc_provider.render_block(
                agent_id, request_id
            )
        prefix = datetime_block + user_context_block + effective_memory + wiki_toc_block
        return user_context_block, datetime_block, wiki_toc_block, prefix

    async def _drop_missing_sub_agents(
        self,
        workflow: WorkflowDefinition,
        *,
        depth: int,
        visited: set[str],
        request_id: str,
        run_id: RunId | None,
        missing_sink: list | None,
        viewer_user_id: str | None,
        viewer_department_ids: tuple[str, ...],
    ) -> tuple[WorkflowDefinition, dict[str, AgentDefinition], str]:
        """삭제된 하위를 뺀 workflow, 조회한 하위 정의, 지침 안내문.

        Design Ref: sub-agent-reference-integrity §3.3
        """
        if self._agent_repository is None:
            # 저장소 미주입 오류는 기존대로 _compile_sub_agent 가 낸다.
            return workflow, {}, ""
        resolution = await resolve_sub_agents(
            self._agent_repository, workflow.workers,
            depth=depth, visited=visited, request_id=request_id,
            viewer_user_id=viewer_user_id,
            viewer_department_ids=viewer_department_ids,
        )
        if not resolution.missing:
            return workflow, resolution.definitions, ""
        if missing_sink is not None:
            missing_sink.extend(resolution.missing)
        self._logger.warning(
            "sub agents excluded — deleted",
            request_id=request_id, depth=depth,
            run_id=str(run_id) if run_id is not None else None,
            ref_agent_ids=[m.ref_agent_id for m in resolution.missing],
        )
        return (
            dataclasses.replace(workflow, workers=resolution.workers),
            resolution.definitions,
            missing_sub_agents_notice(resolution.missing),
        )

    async def _compile_sub_agent(
        self,
        worker_def: WorkerDefinition,
        llm_model: LlmModel,
        request_id: str,
        temperature: float,
        supervisor_config: SupervisorConfig,
        depth: int,
        visited: set[str],
        *,
        tracker: Optional[RunTracker] = None,
        callback: Optional["UsageCallback"] = None,
        run_id: Optional[RunId] = None,
        auth_ctx: AuthContext | None = None,
        include_user_context: bool = True,
        subject_user_id: str | None = None,
        pii_scope: PiiRunScope | None = None,
        tool_access: "ToolAccessSet | None" = None,
        excluded_sink: list | None = None,
        missing_sink: list | None = None,
        resolved: AgentDefinition | None = None,
        supplemental_grant: SupplementalGrant | None = None,
    ):
        # resolved — sub-agent-reference-integrity §3.3: compile 이 이미 조회한 정의.
        # None 이면(직접 호출) 기존대로 여기서 조회한다.
        if self._agent_repository is None:
            raise ValueError("agent_repository is required for sub_agent compilation")

        ref_id = worker_def.ref_agent_id
        CircularReferencePolicy.validate_no_cycle(ref_id, visited)

        sub_agent = resolved or await self._agent_repository.find_by_id(
            ref_id, request_id
        )
        if is_missing(sub_agent):
            raise ValueError(f"서브 에이전트를 찾을 수 없습니다: {ref_id}")

        sub_llm_model = llm_model
        if self._llm_model_repository and sub_agent.llm_model_id != llm_model.id:
            own_model = await self._llm_model_repository.find_by_id(
                sub_agent.llm_model_id, request_id
            )
            if own_model:
                sub_llm_model = own_model

        new_visited = visited | {ref_id}
        sub_workflow = sub_agent.to_workflow_definition()
        # sub_agent 자체의 include_user_context flag도 존중 (부모 false면 자식도 false).
        sub_include = include_user_context and sub_agent.include_user_context
        sub_graph = await self.compile(
            workflow=sub_workflow,
            llm_model=sub_llm_model,
            request_id=request_id,
            temperature=sub_agent.temperature,
            reasoning_effort=resolve_run_effort(
                None, sub_agent.reasoning_effort, sub_llm_model,
                self._logger, request_id,
            ),
            supervisor_config=supervisor_config,
            depth=depth,
            visited=new_visited,
            tracker=tracker,
            callback=callback,
            run_id=run_id,
            auth_ctx=auth_ctx,
            include_user_context=sub_include,
            subject_user_id=subject_user_id,
            # FR-08: 부모와 같은 vault — 자식 결과의 placeholder도 부모 런에서 원복된다.
            pii_scope=pii_scope,
            tool_access=tool_access,
            excluded_sink=excluded_sink,
            missing_sink=missing_sink,
            supplemental_grant=supplemental_grant,
            # Plan SC: SC-1 — 하위 에이전트 자기 위키 목차 (wiki_read 보유 시)
            agent_id=ref_id,
        )

        # subagent-context-scope FR-09: 연결별 전략 선택 지점 (현재는 항상 기본값).
        strategy = resolve_strategy(worker_def, self._sub_agent_context_strategy)
        return self._wrap_sub_agent(
            worker_def.worker_id, sub_graph, strategy,
            # chat-image-attachment D-03: 서브 모델 비전 여부로 이미지 전달/마커 결정
            supports_vision=bool(getattr(sub_llm_model, "supports_vision", False)),
            provider=str(getattr(sub_llm_model, "provider", "")),
            # agent-token-limit D7: 서브 정의의 토큰 예산 (독립 구조)
            token_limit=sub_agent.token_limit,
            # Design Ref: subagent-wiki-scope §2.1 — 하위 그래프 구간은 자기 위키
            wiki_agent_id=ref_id,
            # sub-agent-handoff-quality §3.3: 하위 결과 요약 로그용
            request_id=request_id,
        )

    @staticmethod
    def _should_gate_worker(
        worker_def, gate_settings, gated_tool_ids: set[str]
    ) -> bool:
        """워커 게이트 판정의 단일 지점 (action-category-compose-node D-03).

        react 워커의 미들웨어 부착과 action 노드의 gated 플래그가 같은 함수를
        써야 판정이 어긋나 무승인 발송이 생기는 경로가 없다.
        """
        return ApprovalPolicy.should_gate(
            tool_requires_approval=worker_def.tool_id in gated_tool_ids,
            gate=gate_settings,
        )

    def _create_action_worker_node(
        self, worker_def, tool, llm, *, request_id: str, gated: bool,
        user_context_block: str, datetime_block: str, worker_context_block: str,
        implicit: bool = False,
    ):
        """action 워커 노드 생성. 본문 키를 정할 수 없으면 None (호출자가 격리).

        Design Ref: action-category-compose-node §2.1 / D-09 — 도구는 compile에서
        이미 로드됐으므로 스키마 검증도 여기서 한다. 첫 실행 때 조용히 실패하는
        것보다 즉시 격리·로그가 낫다.

        implicit: 승인 필요 도구의 암묵 승격(approval-gate-run-termination D-03).
        이 경우 None 은 격리가 아니라 react+게이트 폴백이므로 경고로 남긴다.
        """
        config = ActionToolConfig.from_tool_config(worker_def.tool_config)
        try:
            draft_key = ActionArgumentPolicy.resolve_draft_key(
                config.draft_arg_key, resolve_input_schema(tool)
            )
        except ValueError as e:
            event = (
                "gated worker fallback to react" if implicit
                else "action worker isolated: draft key unresolved"
            )
            log = self._logger.warning if implicit else self._logger.error
            log(
                event, request_id=request_id, worker_id=worker_def.worker_id,
                tool_id=worker_def.tool_id, exception=e,
            )
            return None
        if implicit:
            self._logger.info(
                "gated worker compiled as action", request_id=request_id,
                worker_id=worker_def.worker_id, tool_id=worker_def.tool_id,
                draft_key=draft_key,
            )
        return create_action_node(
            worker_id=worker_def.worker_id, tool=tool, tool_id=worker_def.tool_id,
            llm=llm, pipeline_llm=self._resolve_pipeline_llm(llm),
            draft_key=draft_key, gated=gated, logger=self._logger,
            user_context_block=user_context_block, datetime_block=datetime_block,
            worker_context_block=worker_context_block,
            grounded=self._grounded,
            grounding_max_retries=self._draft_grounding_max_retries,
            request_id=request_id,
        )

    def _effective_gate_settings(
        self, middleware_plan, workers: list, gated_tool_ids: set[str],
        *, agent_id: str | None, request_id: str,
    ):
        """에이전트 축 게이트 해석 + fail-closed 기본 적용 (D-01, Plan FR-08).

        기본 게이트는 승인 측(DecideApprovalUseCase)의 `from_config({})` 와 같은
        도메인 기본값이라 적재·승인 해석이 어긋나지 않는다(approval-gate G4).
        """
        applied = _gate_settings(middleware_plan)
        gated_workers = [w.tool_id for w in workers if w.tool_id in gated_tool_ids]
        effective = ApprovalPolicy.effective_gate(
            applied, has_gated_workers=bool(gated_workers)
        )
        if applied is None and effective is not None:
            self._logger.info(
                "approval gate applied by default", request_id=request_id,
                agent_id=agent_id, tool_ids=sorted(set(gated_workers)),
            )
        return effective

    def _approval_gate_middleware(
        self, *, worker_def, gate_settings, gated_tool_ids: set[str]
    ) -> list:
        """approval-gate Design §2.2 — 워커별 게이트 부착 판정.

        _tool_call_budget_middleware 와 같은 계열(워커별 인스턴스 목록 반환).
        발동 조건은 ApprovalPolicy.should_gate 단일 지점이 판정한다.

        조립 실패를 잡지 않는 이유(fail-closed, Design §6.2): 게이트가 있어야
        하는데 없는 상태로 그래프가 돌면 승인 없이 부작용이 실행된다.
        """
        if not self._should_gate_worker(worker_def, gate_settings, gated_tool_ids):
            return []
        self._logger.info(
            "approval gate attached",
            worker_id=worker_def.worker_id,
            tool_id=worker_def.tool_id,
        )
        # Check G9: Protocol(ApprovalGateInterface)을 경유한다 — B(interrupt)
        # 전환 시 approval_gate 만 교체하면 된다.
        # approval-gate-run-termination D-04: react 워커도 본문 키를 받는다.
        draft_key = (
            ActionToolConfig.from_tool_config(worker_def.tool_config).draft_arg_key
            or None  # 미지정("")은 관례 키 탐색
        )
        return [
            self.approval_gate.build_for_worker(
                tool_id=worker_def.tool_id, worker_id=worker_def.worker_id,
                draft_key=draft_key,
            )
        ]

    async def _load_catalog_metadata(self, request_id: str) -> dict:
        """도구 카탈로그 메타를 compile()당 1회 배치 조회한다 (D-09).

        Design Ref: mcp-tool-category-routing §5 D-08/D-09 —
        워커마다 조회하면 N+1이 된다. 저장소 미주입이거나 조회가 실패하면
        빈 맵으로 낮춰 카탈로그 단계를 건너뛴다(기존 해석으로 graceful).

        키는 워커 저장 형식으로 맞춘다. 카탈로그는 내부 도구를
        `internal:{id}`로 보관하지만 agent_tool은 접두사를 벗긴 `{id}`로
        저장한다(CreateAgentUseCase._normalize_tool_id) — 그대로 두면
        내부 도구가 영원히 조회되지 않는다.
        """
        if self._tool_catalog_repository is None:
            return {}
        try:
            entries = await self._tool_catalog_repository.list_active(request_id)
        except Exception as e:
            self._logger.warning(
                "tool catalog metadata load failed, falling back to registry",
                request_id=request_id, exception=e,
            )
            return {}
        return {self._catalog_key(e.tool_id): e for e in entries}

    @staticmethod
    def _catalog_key(tool_id: str) -> str:
        """카탈로그 tool_id → 워커 저장 형식. MCP는 양쪽이 동일하다."""
        if parse_mcp_tool_id(tool_id) is not None:
            return tool_id
        return tool_id.split(":")[-1] if ":" in tool_id else tool_id

    def _resolve_category(
        self, worker_def: WorkerDefinition, catalog_meta: dict | None = None
    ) -> str | None:
        """카테고리 결정 (FR-04).

        우선순위: agent_tool.category → tool_catalog.category
                  → TOOL_REGISTRY → None(미분류)

        catalog_meta가 없으면(미주입·조회 실패) 카탈로그 단계를 건너뛰어
        이 사이클 이전과 동일하게 동작한다 (FR-14).

        Design Ref: action-category-compose-node §2.1 (Plan FR-01) — 미분류는
        None(react). 이전 폴백 "action"은 사실상 미분류 버킷이었고, action
        전용 노드가 생기면 미분류 워커 전체를 끌고 간다. "action"은 명시
        지정(agent_tool·tool_catalog·TOOL_REGISTRY)으로만 나온다.
        """
        if worker_def.category is not None:
            return worker_def.category
        entry = (catalog_meta or {}).get(worker_def.tool_id)
        if entry is not None and entry.category:
            return entry.category
        try:
            meta = get_tool_meta(worker_def.tool_id)
            return meta.category
        except ValueError:
            return None

    def _tool_call_budget_middleware(
        self, tool_id: str, catalog_meta: dict | None, is_wiki_branch: bool,
    ) -> list:
        """react 워커에 붙일 도구 호출 예산 미들웨어 (FR-10 / D-05).

        Design Ref: §5 D-06 — wiki 분기는 예외다. 폴더 모드는
        지도 → wiki_list → wiki_read로 최소 2회를 호출하는 확립된
        워크플로우이고 기본 상한 2회에 정확히 걸쳐 회귀 위험이 크다.
        사용자 결정에 따라 기존 워크플로우를 그대로 둔다.

        Returns:
            미들웨어 인스턴스 리스트 (wiki 분기면 빈 리스트)
        """
        if is_wiki_branch:
            return []
        entry = (catalog_meta or {}).get(tool_id)
        run_limit = ToolCallBudgetPolicy.resolve(
            entry.max_tool_calls if entry is not None else None
        )
        # D-11: langchain 클래스 참조는 MiddlewareBuilder에 가둔다.
        return [MiddlewareBuilder.build_tool_call_budget(run_limit)]

    def _create_worker_node_for_category(
        self,
        category: str,
        worker_id: str,
        tool_id: str,
        tool,
        llm,
        user_context_block: str = "",
        datetime_block: str = "",
        worker_context_block: str = "",
    ):
        """카테고리별 함수형 워커 노드 생성 (search / collect).

        두 팩토리는 시그니처·반환 계약이 동일하다 (AD-1).
        """
        if category == "collect":
            # Design Ref: §5 D-03 — 수집형은 react 루프 없이 도구를 1회만
            # 부르고 산출을 근거 규약으로 남긴다(분석은 하류 책임).
            return create_collect_node(
                worker_id=worker_id,
                tool=tool,
                pipeline_llm=self._resolve_pipeline_llm(llm),
                policy=CollectPipelinePolicy(self._search_compress_threshold),
                logger=self._logger,
                table_policy=self._table_summary_policy,
                user_context_block=user_context_block,
                datetime_block=datetime_block,
                worker_context_block=worker_context_block,
            )
        return self._create_search_node(
            worker_id=worker_id,
            tool_id=tool_id,
            tool=tool,
            llm=llm,
            user_context_block=user_context_block,
            datetime_block=datetime_block,
            worker_context_block=worker_context_block,
        )

    def _step_wrapper(self, tracker, callback, run_id):
        """노드 함수를 track_step 으로 감싸는 함수를 돌려준다 (AGENT-OBS-003 M3).

        tracker/callback/run_id 중 하나라도 None 이면 원본 fn 을 그대로 쓴다
        (관측성 비활성).
        """
        logger = self._logger

        def wrap_step(
            node_name: str,
            node_type: NodeType,
            fn: Callable[[Any], Awaitable[Any]],
        ) -> Callable[[Any], Awaitable[Any]]:
            if tracker is None or callback is None or run_id is None:
                return fn

            async def wrapped(state: Any) -> Any:
                async with track_step(
                    tracker=tracker, callback=callback, run_id=run_id,
                    node_name=node_name, node_type=node_type,
                    input_summary=_summarize_state_input(state), logger=logger,
                ) as step_ctx:
                    result = await fn(state)
                    forced_summary = (
                        result.pop(STEP_OUTPUT_SUMMARY_KEY, None)
                        if isinstance(result, dict) else None
                    )
                    step_ctx.output_summary = (
                        forced_summary or _summarize_state_output(result)
                    )
                    return result
            return wrapped

        return wrap_step

    def _compile_direct(
        self, llm, system_prompt: str, request_id: str, wrap_step, *, grounding: bool,
    ):
        """START → direct_answer → END (reference-direct-answer §2.1).

        판정은 final_answer 와 같은 근거 루프(_run_grounded)를 1회만 쓴다.
        """

        async def generate(llm_, llm_messages, sources, question):
            return await self._generate_direct_answer(
                llm_, llm_messages, sources, question, request_id,
                grounding=grounding,
            )

        node = create_direct_answer_node(
            llm=llm, system_prompt=system_prompt, generate_answer=generate,
            logger=self._logger,
            corpus_max_chars=(
                self._grounded.corpus_max_chars if self._grounded is not None else None
            ),
        )
        graph = StateGraph(SupervisorState)
        graph.add_node(
            DIRECT_ANSWER_NODE, wrap_step(DIRECT_ANSWER_NODE, NodeType.OTHER, node)
        )
        graph.set_entry_point(DIRECT_ANSWER_NODE)
        graph.add_edge(DIRECT_ANSWER_NODE, END)
        self._logger.info(
            "WorkflowCompiler compile done (direct_answer)", request_id=request_id
        )
        return graph.compile()

    def _create_final_answer_node(
        self, llm, system_prompt: str, worker_descriptions: str = "",
        request_id: str = "",
    ):
        """모든 워커 결과(검색·분석·차트)를 종합하는 필수 최종 답변 노드.

        final-answer-node Design §3-3. 워커가 실행된 런은 route_to_worker_or_final이
        종료 직전 이 노드를 구조적으로 경유시킨다 (depth=0 한정, END 직행).

        FIX-ANSWER-NODE-MULTITURN-CONTEXT 계승:
        워커 산출물 AIMessage(name=<worker_id>)는 system prompt의 컨텍스트 블록과
        중복되므로 messages 본체에서 제외하고, 나머지 대화 맥락은 모두 LLM에 전달.

        charts 비파괴: state["charts"]는 읽기 전용 메타 참조만 하고 반환 dict에
        포함하지 않는다 → 프론트로 가는 차트 페이로드 보존.
        """
        logger = self._logger

        async def final_answer_node(state: SupervisorState) -> dict:
            # reference-direct-answer FR-09: 직전 supervisor purpose 가 남지 않게
            _set_purpose_if_context(RunPurpose.FINAL_ANSWER)
            messages = state["messages"]
            worker_outputs = [m for m in messages if _is_worker_output(m)]
            search_results = [
                message_text(m)
                for m in worker_outputs if _is_search_result(m)
            ]
            # action-category-compose-node FR-17/D-07: 초안 워커 산출은 정책 블록으로
            # 한 번만 싣는다 — [워커 작업 결과]에 중복 게재하지 않는다.
            draft_ctx, draft_related = _draft_context(worker_outputs)
            work_results = [
                f"[{getattr(m, 'name', '')}]\n{message_text(m)}"
                for m in worker_outputs
                if not _is_search_result(m) and id(m) not in draft_related
            ]
            # worker-toolmessage-leak-fix D2: tool 역할 메시지는 선행 tool_calls
            # 짝이 필터로 깨질 수 있어 제외 — OpenAI는 고아 tool에 400을 반환.
            conversation_messages = [
                m for m in messages
                if not _is_worker_output(m) and not _is_tool_message(m)
            ]
            # answer-citation-verification S8: 이 실행에 번호 붙은 검색 청크가 있을 때만
            # 인용 실행. 지난 답변의 [n] 은 이번 번호와 섞이지 않게 지운다(D-10).
            citation_run = self._begin_citation()
            if citation_run is not None:
                conversation_messages = _strip_citation_history(
                    conversation_messages, citation_run
                )
            charts = state.get("charts", [])

            blocks: list[str] = []
            if search_results:
                blocks.append(
                    "[수집된 검색 결과]\n" + "\n\n---\n\n".join(search_results)
                )
            if work_results:
                blocks.append(
                    "[워커 작업 결과]\n" + "\n\n---\n\n".join(work_results)
                )
            if charts:
                blocks.append(
                    f"[생성된 차트]\n"
                    f"아래 {len(charts)}개의 차트가 답변과 함께 화면에 표시됩니다. "
                    f"차트 JSON이나 코드블록을 출력하지 말고, "
                    f"답변에서 차트를 자연스럽게 언급하세요.\n"
                    f"{_summarize_charts(charts)}"
                )
            draft_instruction = ""
            if draft_ctx is not None:
                # FR-18: 모드·블록·지시는 정책 한 곳이 소유 — 교체 지점 1곳.
                # 지시는 system prompt에 싣는다: user tail은 마지막 메시지가
                # assistant일 때만 붙어(ensure_user_tail) 항상 도달하지 않는다.
                blocks.append(FinalAnswerDraftPolicy.render_block(draft_ctx))
                draft_instruction = "\n\n" + FinalAnswerDraftPolicy.instruction()
            # draft-grounding-check D-09: 워커 산출이 없으면 판정 대상 아님.
            grounding_sources = self._answer_grounding_sources(
                system_prompt, worker_outputs, conversation_messages,
            )
            if not blocks:
                logger.warning("final_answer_node: no worker outputs found")
                blocks.append(_no_worker_block(state))

            # agent-recursion-limit D7-① / agent-token-limit D9: 한도 도달 시 사유별
            # 안내 지시 블록. limit_reason 키가 없는 재개 스냅샷은 일반 문구로 폴백.
            limit_notice = ""
            if state.get("limit_reached"):
                limit_notice = _render_limit_notice(state.get("limit_reason", ""))

            # worker-capability-denial-guard §6.2 Q1 (module-6 실런 a217f45e 확정):
            # supervisor 안내 블록은 이 노드에 닿지 않아 워커의 '어떤 도구로도
            # 불가' 주장이 최종 답변에 그대로 종합됐다. 이번 턴 워커 산출을 같은
            # 패턴으로 결정적으로 재판정해 조건부 주의만 싣는다 (LLM 호출 0회 추가).
            denial_notice = _render_denial_notice(
                messages, self._capability_denial_patterns, worker_descriptions,
            )

            answer_prompt = (
                f"{system_prompt}\n\n"
                f"아래 수집된 결과들을 종합하여 사용자의 가장 최근 질문에 "
                f"하나의 완결된 답변을 작성하세요.\n"
                f"수집된 결과에 없는 내용은 추측하지 마세요. "
                f"이전 대화 맥락도 참고하세요.\n\n"
                + "\n\n".join(blocks)
                + limit_notice
                + denial_notice
                + draft_instruction
                + (citation_run.instruction if citation_run is not None else "")
            )

            # fix-anthropic-prefill-error: name 없는 assistant-last 방어.
            llm_messages = [
                {"role": "system", "content": answer_prompt},
                *ensure_user_tail(
                    conversation_messages,
                    instruction=(
                        "수집된 결과를 종합하여 마지막 질문에 대한 "
                        "최종 답변을 작성하세요."
                    ),
                ),
            ]

            logger.info(
                "final_answer_node executing",
                search_result_count=len(search_results),
                work_result_count=len(work_results),
                chart_count=len(charts),
                conversation_message_count=len(conversation_messages),
            )

            response = await self._generate_final_answer(
                llm, llm_messages, grounding_sources,
                latest_user_question(messages), request_id,
                citation_run=citation_run,
            )

            token_delta = len(message_text(response)) // 4

            return {
                "messages": [response],
                "last_worker_id": "final_answer",
                "token_usage": state["token_usage"] + token_delta,
            }

        return final_answer_node

    @staticmethod
    def _answer_grounding_sources(
        system_prompt: str, worker_outputs: list, conversation_messages: list,
    ) -> str:
        """final_answer 판정 코퍼스 — 지침 → 최신 워커 산출 → 대화 (§5.3, D-10).

        워커 산출이 없으면 "" — 차트 블록만 있는 런은 판정하지 않는다(D-09,
        Analysis G-3). 상한 절단은 앞쪽 우선이라 최신 산출을 먼저 싣는다(G-4).
        """
        if not worker_outputs:
            return ""
        evidence = [
            f"[{getattr(m, 'name', '')}]\n{message_text(m)}"
            for m in reversed(worker_outputs)
        ]
        # chat-image-attachment D-04: 근거 판정에는 텍스트만 (이미지 블록 제외)
        conversation = [
            c for c in (message_text(m) for m in conversation_messages)
            if c.strip()
        ]
        return "\n\n".join([system_prompt, *evidence, *conversation])

    def _begin_citation(self):
        """인용 실행 시작 — 서비스 미주입·번호 청크 없음·실패면 None (탈착형)."""
        if self._citation_service is None:
            return None
        try:
            return self._citation_service.begin()
        except Exception as e:  # noqa: BLE001 — 인용 실패는 기존 답변 경로로
            self._logger.warning("citation begin failed", exception=e)
            return None

    async def _generate_with_citations(
        self, llm, llm_messages: list, sources: str, question: str, request_id: str,
        citation_run,
    ):
        """인용 실행 답변 — 같은 판정 호출로 인용 검증 후 최종 본문을 정리한다.

        answer-citation-verification D-05·D-06: 근거 판정이 켜져 있으면 루프의
        마지막 판정을 쓰고, 꺼져 있으면 인용만 1회 판정한다. 판정 실패면 none.
        """
        if self._grounded is not None and self._grounded.active and sources:
            last: dict = {}

            async def generate(feedback: str) -> str:
                messages = llm_messages
                if feedback:
                    head = llm_messages[0]
                    system = {**head, "content": head["content"] + "\n\n" + feedback}
                    messages = [system, *llm_messages[1:]]
                last["response"] = await llm.ainvoke(
                    messages, config={"tags": [INTERNAL_LLM_TAG]}
                )
                return message_text(last["response"])

            result = await self._grounded.run(
                generate=generate, question=question, sources=sources,
                max_retries=self._answer_grounding_max_retries, target="answer",
                request_id=request_id, citations=citation_run.request_for,
            )
            response, text = last["response"], result.text
            verdict, request = result.verdict, result.citation_request
        else:
            # Analysis G-2: 검증 전 번호가 채팅에 흐르지 않게 한다 — 최종본은 ANSWER_COMPLETED.
            response = await llm.ainvoke(
                llm_messages, config={"tags": [INTERNAL_LLM_TAG]}
            )
            text = message_text(response)
            request = citation_run.request_for(text)
            verdict = None
            if self._grounded is not None:
                verdict = await self._grounded.verify_citations(
                    question=question, sources=sources, text=text,
                    request=request, request_id=request_id,
                )
        final = await citation_run.finalize(
            text, verdict, request, request_id=request_id
        )
        return _with_content(response, final)

    async def _generate_direct_answer(
        self, llm, llm_messages: list, sources: str, question: str, request_id: str,
        *, grounding: bool,
    ) -> tuple[Any, GroundingOutcome]:
        """직답 생성 + 판정 결과 (direct-answer-grounding-policy §2.2).

        판정은 1회·재작성 없음 — reference-direct-answer module-3 실측(재작성 시
        토큰 14.5k → 23.0k). 결과는 step 요약에 남겨 판정 효용을 잰다.
        """
        skip = self._direct_grounding_skip(grounding, sources)
        if skip is not None:
            return await llm.ainvoke(llm_messages), skip
        response, result = await self._run_grounded(
            llm, llm_messages, sources, question, request_id,
            DIRECT_ANSWER_GROUNDING_RETRIES,
        )
        return response, _grounding_outcome(result)

    def _direct_grounding_skip(
        self, grounding: bool, sources: str,
    ) -> GroundingOutcome | None:
        if not grounding:
            return GroundingOutcome.skipped("off")
        if self._grounded is None or not self._grounded.active:
            return GroundingOutcome.skipped("disabled")
        # Analysis G2: 판정기(_skip_reason)와 같은 기준 — 공백뿐이면 근거 없음
        if not sources.strip():
            return GroundingOutcome.skipped("no_sources")
        return None

    async def _generate_final_answer(
        self, llm, llm_messages: list, sources: str, question: str, request_id: str,
        citation_run=None,
    ):
        """최종 답변 생성 — 근거 루프 활성이면 판정·재작성 (draft-grounding-check §5.3).

        비활성(미주입·off·근거 없음)이면 기존 1회 호출 그대로 — 태그도 붙이지
        않아 스트리밍 동작이 바뀌지 않는다(D-09). 반환은 AIMessage 1건(계약 유지).
        citation_run 이 있으면 인용 검증 경로(answer-citation-verification S8).
        """
        if citation_run is not None:
            return await self._generate_with_citations(
                llm, llm_messages, sources, question, request_id, citation_run
            )
        if self._grounded is None or not self._grounded.active or not sources:
            return await llm.ainvoke(llm_messages)
        response, _ = await self._run_grounded(
            llm, llm_messages, sources, question, request_id,
            self._answer_grounding_max_retries,
        )
        return response

    async def _run_grounded(
        self, llm, llm_messages: list, sources: str, question: str, request_id: str,
        max_retries: int,
    ) -> tuple[Any, GroundedResult]:
        """근거 루프 1회 실행 → (답 메시지, 판정 결과). final_answer·직답 공용."""
        last: dict = {}

        async def generate(feedback: str) -> str:
            messages = llm_messages
            if feedback:
                system = {**llm_messages[0], "content": llm_messages[0]["content"] + "\n\n" + feedback}
                messages = [system, *llm_messages[1:]]
            last["response"] = await llm.ainvoke(messages, config={"tags": [INTERNAL_LLM_TAG]})
            return message_text(last["response"])

        result = await self._grounded.run(
            generate=generate, question=question, sources=sources,
            max_retries=max_retries, target="answer", request_id=request_id,
        )
        response = last["response"]
        if message_text(response) == result.text:
            return response, result
        # Analysis G-5: 문장 제거로 본문만 바뀐다 — usage·response_metadata 는 보존.
        if isinstance(response, AIMessage):
            return response.model_copy(update={"content": result.text}), result
        return AIMessage(content=result.text), result

    def _normalize_search_mode(self, mode: str | None) -> str:
        """search 파이프라인 모드 정규화 (deep-search-pipeline FR-13).

        미주입(None)은 하위호환 legacy — 경고하지 않는다.
        알 수 없는 값은 여기서 1회 경고하고 legacy로 폴백한다(조용한 폴백 금지).
        """
        if mode is None:
            return LEGACY_SEARCH_MODE
        normalized = mode.strip().lower()
        if normalized in _SEARCH_MODES:
            return normalized
        self._logger.warning(
            "unknown search_pipeline_mode, falling back to legacy",
            search_pipeline_mode=mode, allowed=sorted(_SEARCH_MODES),
        )
        return LEGACY_SEARCH_MODE

    def _resolve_search_mode(self, tool_id: str) -> str:
        """이 도구에 적용할 파이프라인 결정 (D9).

        AD-3을 코드가 강제한다 — deep은 웹검색 도구에만 적용되며, 내부 문서검색은
        플래그와 무관하게 legacy를 탄다.
        """
        if self._search_pipeline_mode == DEEP_SEARCH_MODE and tool_id == DEEP_SEARCH_TOOL_ID:
            return DEEP_SEARCH_MODE
        return LEGACY_SEARCH_MODE

    def _deep_search_policy(self) -> DeepSearchBudgetPolicy:
        """deep 파이프라인 예산 정책 — 상수는 도메인에 있다."""
        return DeepSearchBudgetPolicy()

    def _local_today(self, now: datetime | None = None) -> date | None:
        """에이전트 시간대의 오늘. 없거나 잘못되면 None (web-search-freshness D-10)."""
        if not self._agent_timezone:
            return None
        try:
            return to_local(now or datetime.now(UTC), self._agent_timezone).date()
        except (ZoneInfoNotFoundError, ValueError) as e:
            self._logger.warning("agent timezone invalid, using UTC date", exception=e)
            return None

    def _create_search_node(
        self,
        worker_id: str,
        tool_id: str,
        tool,
        llm,
        user_context_block: str = "",
        datetime_block: str = "",
        worker_context_block: str = "",
    ):
        """search 워커 노드 생성. 두 팩토리는 시그니처·반환 계약이 동일하다 (AD-1)."""
        pipeline_llm = self._resolve_pipeline_llm(llm)
        if self._resolve_search_mode(tool_id) == DEEP_SEARCH_MODE:
            return create_deep_search_node(
                worker_id=worker_id,
                tool=tool,
                pipeline_llm=pipeline_llm,
                policy=self._deep_search_policy(),
                logger=self._logger,
                user_context_block=user_context_block,
                datetime_block=datetime_block,
                worker_context_block=worker_context_block,
                today=self._local_today(),
            )
        # search-node-query-pipeline: rewrite → search → validate → compress
        return create_search_pipeline_node(
            worker_id=worker_id,
            tool=tool,
            pipeline_llm=pipeline_llm,
            policy=SearchPipelinePolicy(self._search_compress_threshold),
            logger=self._logger,
            user_context_block=user_context_block,
            datetime_block=datetime_block,
            worker_context_block=worker_context_block,
        )

    def _guard_llm(self, llm, pii_scope: PiiRunScope | None):
        """pii-masking-integration §4.4 — 직접 호출 노드용 프록시. 해제면 원본."""
        if self._pii_masker is None:
            return llm
        return GuardedLlm(llm, self._pii_masker, pii_scope)

    def _guard_like(self, llm, run_llm):
        """캐시된 pipeline LLM은 런을 모른다 — run_llm 의 scope로 감싼다."""
        if isinstance(run_llm, GuardedLlm):
            return GuardedLlm(llm, self._pii_masker, run_llm.scope)
        return llm

    def _table_summary_middleware(self) -> list:
        """agent-stream-noise-fix §4.3 — 워커 체인 맨 끝(도구에 가장 가까운 자리).

        승인 게이트 뒤에 둬서 도구 원문을 받고, 바깥 미들웨어·워커 LLM은 요약본을
        본다. 정책 미주입이면 빈 목록(기존 체인 그대로). 워커마다 새 인스턴스.
        """
        if self._table_summary_policy is None:
            return []
        return [
            LargeTableSummaryMiddleware(
                policy=self._table_summary_policy, logger=self._logger,
            )
        ]

    def _pii_middleware(self, pii_scope: PiiRunScope | None) -> list:
        """FR-03 — create_agent 체인 맨 앞에 붙일 PII 미들웨어(해제면 빈 목록)."""
        if self._pii_masker is None or pii_scope is None:
            return []
        return [
            MiddlewareBuilder.build_pii_masking(
                masker=self._pii_masker, scope=pii_scope,
            )
        ]

    def _resolve_pipeline_llm(self, run_llm):
        """search 파이프라인용 경량 LLM 해석 (search-node-query-pipeline D3).

        - pipeline_llm_model 미주입(None) → per-run LLM 그대로 (하위호환)
        - 생성 성공 시 인스턴스 캐시 (compile 재귀·반복 호출 간 재사용)
        - 생성 실패(API 키 부재 등) → warning 로그 + per-run LLM fallback
        """
        if self._pipeline_llm_model is None:
            return run_llm
        if self._pipeline_llm_cache is not None:
            return self._guard_like(self._pipeline_llm_cache, run_llm)
        try:
            self._pipeline_llm_cache = self._llm_factory.create(
                self._pipeline_llm_model, 0.0,
            )
            return self._guard_like(self._pipeline_llm_cache, run_llm)
        except Exception as e:
            self._logger.warning(
                "search pipeline llm creation failed, falling back to run llm",
                provider=self._pipeline_llm_model.provider,
                model_name=self._pipeline_llm_model.model_name,
                error=str(e),
            )
            return run_llm

    def _create_document_extractor_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        worker_context_block: str = "",
    ):
        """문서추출기 전용 합성 노드 (document-template-extractor Design §4-2).

        지정 템플릿 로드 → 누적 컨텍스트(근거+대화) → Composer(합성 LLM 1회 +
        순수 토큰 치환 + MCP html→pdf/doc) → 다운로드 참조 AIMessage 반환.
        가드 실패(미배선/템플릿 부재)는 안내 노옵 — 그래프 비중단 (§4-4 하위호환).
        """
        logger = self._logger
        repo = self._document_template_repository
        composer = self._document_composer
        worker_id = worker_def.worker_id
        tool_config = worker_def.tool_config or {}
        owner_user_id = str(auth_ctx.user_id) if auth_ctx is not None else ""

        def _reply(state: SupervisorState, content: str) -> dict:
            from langchain_core.messages import AIMessage

            return {
                "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + len(content) // 4,
            }

        async def document_extractor_node(state: SupervisorState) -> dict:
            from src.domain.document_extractor.exceptions import (
                ComposeError,
                McpConversionError,
            )
            from src.domain.document_extractor.tool_config import (
                DocumentExtractorToolConfig,
            )

            if repo is None or composer is None:
                return _reply(state, (
                    "문서추출기가 아직 구성되지 않았습니다 "
                    "(document_template_repository/composer 미배선)."
                ))
            template_id = tool_config.get("template_id", "")
            if not template_id:
                return _reply(state, (
                    "등록된 문서 템플릿이 없습니다. "
                    "에이전트 편집에서 양식을 업로드해 등록해주세요."
                ))
            template = await repo.find_by_id(template_id, request_id)
            if template is None or template.status != "active":
                return _reply(state, (
                    "문서 템플릿을 찾을 수 없습니다(삭제되었을 수 있음). "
                    "에이전트 편집에서 양식을 다시 등록해주세요."
                ))

            evidence_block, conversation_block = self._split_fill_context(
                state["messages"]
            )
            try:
                config = DocumentExtractorToolConfig(**tool_config)
                result = await composer.compose(
                    llm=llm,
                    template=template,
                    tool_config=config,
                    evidence_block=evidence_block,
                    conversation_block=conversation_block,
                    owner_user_id=owner_user_id,
                    request_id=request_id,
                    # worker-context-injection §4.1 (GAP-01)
                    worker_context_block=worker_context_block,
                )
            except (ComposeError, McpConversionError, ValueError) as e:
                logger.error(
                    "document_extractor_node compose failed",
                    exception=e,
                    request_id=request_id,
                    template_id=template_id,
                )
                return _reply(state, f"문서 생성 실패: {e}")

            logger.info(
                "document_extractor_node done",
                request_id=request_id,
                template_id=template_id,
                file_id=result.file_id,
                unfilled_count=len(result.unfilled_labels),
            )
            return _reply(state, self._render_compose_summary(template, result))

        return document_extractor_node

    def _create_document_generator_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        worker_context_block: str = "",
    ):
        """문서생성기 전용 생성 노드 (doc-generator Design §4-4, 추출기 동형).

        지정 문서 유형 로드 → 누적 컨텍스트(모든 워커 산출물+대화, D1) →
        DocumentGenerator(작성 LLM 1회+커버리지 재시도 + MCP html→pdf/doc) →
        다운로드 참조 AIMessage 반환. 가드 실패는 안내 노옵 — 그래프 비중단 (D9).
        """
        logger = self._logger
        repo = self._document_generation_type_repository
        generator = self._document_generator
        worker_id = worker_def.worker_id
        tool_config = worker_def.tool_config or {}
        owner_user_id = str(auth_ctx.user_id) if auth_ctx is not None else ""

        def _reply(state: SupervisorState, content: str) -> dict:
            from langchain_core.messages import AIMessage

            return {
                "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + len(content) // 4,
            }

        async def document_generator_node(state: SupervisorState) -> dict:
            from src.domain.document_extractor.exceptions import (
                McpConversionError,
                McpToolNotConfiguredError,
            )
            from src.domain.document_generator.exceptions import GenerateError
            from src.domain.document_generator.tool_config import (
                DocumentGeneratorToolConfig,
            )

            if repo is None or generator is None:
                return _reply(state, (
                    "문서생성기가 아직 구성되지 않았습니다 "
                    "(document_generation_type_repository/generator 미배선)."
                ))
            type_id = tool_config.get("type_id", "")
            if not type_id:
                return _reply(state, (
                    "등록된 문서 유형이 없습니다. "
                    "에이전트 편집에서 문서 유형을 등록해주세요."
                ))
            gen_type = await repo.find_by_id(type_id, request_id)
            if gen_type is None or gen_type.status != "active":
                return _reply(state, (
                    "문서 유형을 찾을 수 없습니다(삭제되었을 수 있음). "
                    "에이전트 편집에서 문서 유형을 다시 등록해주세요."
                ))

            evidence_block, conversation_block = self._split_budgeted_context(
                state["messages"], request_id
            )
            theme = await self._load_generation_theme(gen_type, request_id)
            try:
                config = DocumentGeneratorToolConfig(**tool_config)
                result = await generator.generate(
                    llm=llm,
                    gen_type=gen_type,
                    tool_config=config,
                    evidence_block=evidence_block,
                    conversation_block=conversation_block,
                    owner_user_id=owner_user_id,
                    request_id=request_id,
                    # worker-context-injection §4.1 (GAP-01)
                    worker_context_block=worker_context_block,
                    # document-theme §2.2: 연결 테마 (None = 기본 모양)
                    theme=theme,
                )
            except (
                GenerateError,
                McpConversionError,
                McpToolNotConfiguredError,
                ValueError,
            ) as e:
                logger.error(
                    "document_generator_node generate failed",
                    exception=e,
                    request_id=request_id,
                    type_id=type_id,
                )
                return _reply(state, f"문서 생성 실패: {e}")

            logger.info(
                "document_generator_node done",
                request_id=request_id,
                type_id=type_id,
                file_id=result.file_id,
                missing_count=len(result.missing_sections),
            )
            return _reply(state, self._render_generate_summary(gen_type, result))

        return document_generator_node

    async def _load_generation_theme(self, gen_type, request_id: str):
        """document-theme D7·D12: 연결 테마 조회. 권한은 연결 시점에 이미 검사했으므로
        여기서는 active 여부만 본다. 없음·삭제·조회 오류는 테마 없이 생성(fail-open)."""
        theme_id = getattr(gen_type, "theme_id", None)
        if not theme_id or self._document_theme_reader is None:
            return None
        try:
            theme = await self._document_theme_reader.find_by_id(theme_id, request_id)
        except Exception as e:
            self._logger.warning(
                "document theme lookup failed, fallback to default look",
                request_id=request_id, theme_id=theme_id, reason=str(e),
            )
            return None
        if theme is None or not theme.is_active:
            self._logger.warning(
                "document theme unavailable, fallback to default look",
                request_id=request_id, theme_id=theme_id,
            )
            return None
        return theme

    @staticmethod
    def _render_generate_summary(gen_type, result) -> str:
        """생성 결과 AIMessage 본문 (D8) — 근거 사용 여부·누락 섹션 안내."""
        lines = [
            f"문서 「{gen_type.name}」 생성 완료 ({result.filename})",
            (
                f"다운로드: [{result.filename}]"
                f"(/api/v1/document-extractor/files/{result.file_id})"
            ),
        ]
        if not result.used_evidence:
            lines.append("(외부 근거 없이 대화 문맥 기반으로 작성됨)")
        if result.missing_sections:
            lines.append(
                "[누락 섹션(재시도 후에도 미포함 — 직접 확인 필요)] "
                + ", ".join(result.missing_sections)
            )
        return "\n".join(lines)

    # ── image-generation-tool Design §4.3: 이미지 생성 전용 노드 ──────────────

    def _effective_image_cap(self, state: SupervisorState) -> int:
        cap = state.get("image_generation_max_per_turn")
        return int(cap) if cap else int(getattr(self, "_image_generation_max_per_turn", 4))

    def _create_image_generate_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        worker_context_block: str = "", subject_user_id: str | None = None,
    ):
        """이미지 생성 전용 노드 (문서생성기 D9 동형 — 실패는 안내 노옵).

        상한 확인 → 워커 LLM 구조화 출력(프롬프트·크기·모드) → GenerateImageUseCase →
        AIMessage(name) 1건 + generated_images 채널 + 건수 증가.
        """
        logger = self._logger
        use_case = getattr(self, "_image_generation_use_case", None)
        worker_id = worker_def.worker_id
        tool_config = worker_def.tool_config or {}
        owner_user_id = (
            str(auth_ctx.user_id) if auth_ctx is not None else str(subject_user_id or "")
        )

        def _reply(state: SupervisorState, content: str) -> dict:
            from langchain_core.messages import AIMessage

            return {
                "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + len(content) // 4,
            }

        async def image_generate_node(state: SupervisorState) -> dict:
            if use_case is None:
                return _reply(state, "이미지 생성기가 아직 구성되지 않았습니다 (image_generation_use_case 미배선).")
            try:
                config = ImageGenerationToolConfig(**tool_config)
            except (TypeError, ValueError):
                return _reply(state, (
                    "이미지 모델이 설정되지 않았습니다. "
                    "에이전트 편집에서 이미지 생성 모델을 선택해 주세요."
                ))
            count = int(state.get("generated_image_count", 0) or 0)
            try:
                ImageGenerationPolicy.check_turn_cap(
                    count, max_per_turn=self._effective_image_cap(state)
                )
            except ImageGenerationError as e:
                return _reply(state, e.user_message)

            attachments = [
                a for a in (state.get("attachments") or []) if a.get("type") == "image"
            ]
            try:
                draft = await self._draft_image_request(
                    llm, state, config, attachments, worker_context_block
                )
            except Exception as e:
                logger.error(
                    "image_generate_node draft failed", exception=e, request_id=request_id,
                )
                return _reply(state, "이미지 생성 실패: 요청을 해석하지 못했습니다. 다시 시도해 주세요.")

            cmd = _build_image_command(draft, attachments, owner_user_id, request_id)
            try:
                result = await use_case.run(
                    cmd, llm_model_id=config.llm_model_id, run_ctx=get_current_run_context(),
                )
            except ImageGenerationError as e:
                logger.warning(
                    "image_generate_node rejected", request_id=request_id,
                    reason=e.__class__.__name__, detail=str(e)[:300],
                )
                return _reply(state, _rejection_notice(e))
            except Exception as e:
                logger.error(
                    "image_generate_node failed", exception=e, request_id=request_id,
                )
                return _reply(state, "이미지 생성 실패: 잠시 후 다시 시도해 주세요.")

            logger.info(
                "image_generate_node done", request_id=request_id,
                file_id=result.file_id, mode=result.mode.value, elapsed_ms=result.elapsed_ms,
            )
            out = _reply(state, render_image_summary(result))
            out["generated_images"] = [
                *(state.get("generated_images") or []), result.to_state_dict(),
            ]
            out["generated_image_count"] = count + 1
            return out

        return image_generate_node

    async def _draft_image_request(
        self, llm, state: SupervisorState, config: ImageGenerationToolConfig,
        attachments: list[dict], worker_context_block: str,
    ) -> ImageRequestDraft:
        """워커 LLM 구조화 출력 — 사용자 원문·대화 문맥·첨부 목록 → ImageRequestDraft."""
        evidence_block, conversation_block = self._split_fill_context(state["messages"])
        names = [a.get("file_name") or "image" for a in attachments]
        system = "\n\n".join(filter(None, [
            worker_context_block,
            "[이미지 생성 요청 해석 규칙]\n"
            "- 사용자 요청과 대화 문맥에서 생성할 이미지의 프롬프트를 구체적으로 작성한다.\n"
            f"- 기본 크기 {config.default_size}, 기본 품질 {config.quality}. 사용자가 비율·품질을 "
            "말했으면 그에 맞춘다.\n"
            "- 첨부 이미지가 있고 사용자가 그 이미지를 바꾸거나 바탕으로 삼기를 원하면 mode=edit 과 "
            "source_image_index 를 지정한다. 첨부가 없으면 반드시 mode=generate.\n"
            f"- 첨부 이미지 목록(순번: 이름): {', '.join(f'{i}: {n}' for i, n in enumerate(names)) or '없음'}",
        ]))
        human = "\n\n".join(filter(None, [
            f"[사용자 요청]\n{_last_human_text(state['messages'])}",
            f"[현재 작업]\n{state.get('worker_task') or ''}".strip(),
            f"[참고 자료]\n{evidence_block[:4000]}" if evidence_block else "",
            f"[대화 문맥]\n{conversation_block[-2000:]}" if conversation_block else "",
        ]))
        structured = llm.with_structured_output(ImageRequestDraft)
        return await structured.ainvoke([
            {"role": "system", "content": system},
            {"role": "user", "content": human},
        ], config={"tags": [INTERNAL_LLM_TAG]})

    def _create_excel_generator_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        worker_context_block: str = "",
    ):
        """엑셀 생성 전용 노드 (excel-generator-node §2.1, 문서생성기 D9 동형).

        소스 수집(analysis_source·첨부·누적 컨텍스트) → ExcelGenerator
        (시트 계획 LLM 1회 + raw 무손실 복사/llm 상한 절단 + 저장) →
        다운로드 링크 AIMessage. 실패는 안내 노옵 — 그래프 비중단 (§6.1).
        """
        logger = self._logger
        generator = self._excel_generator
        worker_id = worker_def.worker_id
        owner_user_id = str(auth_ctx.user_id) if auth_ctx is not None else ""

        def _reply(state: SupervisorState, content: str) -> dict:
            from langchain_core.messages import AIMessage

            return {
                "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + len(content) // 4,
            }

        async def excel_generator_node(state: SupervisorState) -> dict:
            from src.domain.excel_generator.exceptions import (
                ExcelGenerateError,
                NoExcelDataError,
            )

            if generator is None:
                return _reply(state, (
                    "엑셀 생성기가 아직 구성되지 않았습니다 "
                    "(excel_generator 미배선)."
                ))

            evidence_block, conversation_block = self._split_budgeted_context(
                state["messages"], request_id
            )
            logger.info(
                "excel_generator_node start",
                request_id=request_id,
                worker_id=worker_id,
                analysis_source_count=len(state.get("analysis_source", [])),
                attachment_count=len(state.get("attachments", [])),
            )
            try:
                result = await generator.generate(
                    llm=llm,
                    analysis_source=state.get("analysis_source", []),
                    attachments=state.get("attachments", []),
                    evidence_block=evidence_block,
                    conversation_block=conversation_block,
                    owner_user_id=owner_user_id,
                    request_id=request_id,
                    # worker-context-injection §4.1 (GAP-01)
                    worker_context_block=worker_context_block,
                )
            except NoExcelDataError:
                return _reply(state, (
                    "엑셀로 정리할 데이터를 찾지 못했습니다. "
                    "먼저 데이터를 수집하거나 첨부해주세요."
                ))
            except (ExcelGenerateError, ValueError) as e:
                logger.error(
                    "excel_generator_node generate failed",
                    exception=e,
                    request_id=request_id,
                    worker_id=worker_id,
                )
                return _reply(state, f"엑셀 생성 실패: {e}")

            logger.info(
                "excel_generator_node done",
                request_id=request_id,
                worker_id=worker_id,
                file_id=result.file_id,
                sheet_count=result.sheet_count,
                total_rows=result.total_rows,
                truncated=result.truncated,
            )
            return _reply(state, self._render_excel_summary(result))

        return excel_generator_node

    def _create_table_compute_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        worker_context_block: str = "",
    ):
        """파일 없는 표 계산 노드 (table-compute-worker §3.3 C-2).

        엑셀 노드와 같은 입력으로 ExcelGenerator.compute 를 부르고 결과 값을 글자로
        돌려준다. 저장·링크 없음. 실패는 안내 노옵 — 그래프 비중단.
        """
        generator = self._excel_generator
        worker_id = worker_def.worker_id
        owner_user_id = str(auth_ctx.user_id) if auth_ctx is not None else ""

        async def table_compute_node(state: SupervisorState) -> dict:
            evidence_block, conversation_block = self._split_budgeted_context(
                state["messages"], request_id
            )
            content = await self._run_table_compute(
                generator, llm, state, evidence_block, conversation_block,
                owner_user_id, request_id, worker_context_block,
            )
            return _function_node_reply(state, worker_id, content)

        return table_compute_node

    async def _run_table_compute(
        self, generator, llm, state, evidence_block, conversation_block,
        owner_user_id, request_id, worker_context_block,
    ) -> str:
        from src.domain.excel_generator.exceptions import (
            ExcelGenerateError,
            NoExcelDataError,
        )

        if generator is None:
            return "표 계산기가 아직 구성되지 않았습니다 (excel_generator 미배선)."
        try:
            result = await generator.compute(
                llm=llm,
                analysis_source=state.get("analysis_source", []),
                attachments=state.get("attachments", []),
                evidence_block=evidence_block,
                conversation_block=conversation_block,
                request_id=request_id,
                max_rows=self._table_compute_max_rows,
                max_cols=self._table_compute_max_cols,
                owner_user_id=owner_user_id,
                worker_context_block=worker_context_block,
            )
        except NoExcelDataError:
            return "계산할 표를 찾지 못했습니다. 먼저 데이터를 수집해 주세요."
        except (ExcelGenerateError, ValueError) as e:
            self._logger.error(
                "table_compute_node failed", exception=e, request_id=request_id,
            )
            return f"표 계산 실패: {e}"
        self._logger.info(
            "table_compute_node done", request_id=request_id,
            sheet_count=len(result.sheets), cut_count=len(result.cut_sheets),
        )
        return _render_table_compute(result)

    @staticmethod
    def _render_excel_summary(result) -> str:
        """엑셀 생성 결과 AIMessage 본문 (excel-generator-node §4.3)."""
        from src.domain.excel_generator.policies import MAX_LLM_STRUCTURED_ROWS

        lines = [
            (
                f"엑셀 「{result.filename}」 생성 완료 "
                f"(시트 {result.sheet_count}개, {result.total_rows}행)"
            ),
            (
                f"다운로드: [{result.filename}]"
                f"(/api/v1/document-extractor/files/{result.file_id})"
            ),
        ]
        if result.truncated:
            lines.append(
                f"⚠️ 일부 데이터가 행 상한({MAX_LLM_STRUCTURED_ROWS}행)으로 "
                "축약되었습니다."
            )
        # claude-agent-e2e-fixes §5.6 (SC-7): 빈 컬럼을 final_answer에 알려
        # "서식 적용됨"처럼 사실과 다른 답변을 막는다
        empty = getattr(result, "empty_columns", ())
        if empty:
            lines.append(
                "⚠️ 다음 컬럼은 원천 값으로 계산할 수 없어 비어 있습니다: "
                + ", ".join(empty)
            )
        # followup-reinjection-trim Act-1 (Check G-1): 작은 결과 시트의 계산된 값을
        # 답변 단계에 전달 — 값 질문을 엑셀로 계산했을 때 숫자를 답할 수 있게 한다.
        # excel-multi-source-join Design §3.7: 제외 파일·join 짝 없음 등 — 답변이 감추지 않게
        lines.extend(_warn_lines(getattr(result, "notes", ())))
        lines.extend(_render_small_sheets(getattr(result, "small_sheets", ())))
        return "\n".join(lines)

    def _create_presentation_generator_node(
        self, llm, worker_def: WorkerDefinition, *, auth_ctx, request_id: str,
        callback=None, worker_context_block: str = "",
    ):
        """발표자료 생성 노드 (golden-sample-blueprint §2.2, 문서생성기 D9 동형).

        blueprint 로드(inactive → 안내) → 누적 컨텍스트(근거/대화) →
        PresentationGenerationUseCase(계획·작성·렌더·저장·PDF) → 다운로드 참조 AIMessage.
        가드 실패는 안내 노옵 — 그래프 비중단.
        """
        logger = self._logger
        repo = self._blueprint_repository
        generator = self._presentation_generator
        worker_id = worker_def.worker_id
        tool_config = worker_def.tool_config or {}
        owner_user_id = str(auth_ctx.user_id) if auth_ctx is not None else ""

        def _reply(state: SupervisorState, content: str) -> dict:
            from langchain_core.messages import AIMessage

            return {
                "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + len(content) // 4,
            }

        async def presentation_generator_node(state: SupervisorState) -> dict:
            from src.domain.blueprint.errors import PresentationGenerateError
            from src.domain.blueprint.tool_config import (
                PresentationGeneratorToolConfig,
            )

            if repo is None or generator is None:
                return _reply(state, (
                    "발표자료생성기가 아직 구성되지 않았습니다 "
                    "(blueprint_repository/presentation_generator 미배선)."
                ))
            blueprint_id = tool_config.get("blueprint_id", "")
            if not blueprint_id:
                return _reply(state, (
                    "선택된 양식(blueprint)이 없습니다. "
                    "에이전트 편집에서 발표자료 양식을 선택해주세요."
                ))
            blueprint = await repo.find_by_id(blueprint_id)
            if blueprint is None or blueprint.status != "active":
                return _reply(state, (
                    "양식(blueprint)을 찾을 수 없거나 비활성 상태입니다. "
                    "에이전트 편집에서 양식을 다시 선택해주세요."
                ))
            evidence_block, conversation_block = self._split_budgeted_context(
                state["messages"], request_id
            )
            try:
                result = await generator.generate(
                    llm=llm,
                    blueprint=blueprint,
                    assets=await repo.load_assets(blueprint_id),
                    tool_config=PresentationGeneratorToolConfig(**tool_config),
                    evidence_block=evidence_block,
                    conversation_block=conversation_block,
                    user_instruction=_last_human_text(state["messages"]),
                    owner_user_id=owner_user_id,
                    request_id=request_id,
                    # worker-context-injection §4.1 (GAP-01)
                    worker_context_block=worker_context_block,
                    # Plan FR-17: UsageCallback 전달 → ai_llm_call 사용량 영속(관측 활성 시)
                    callbacks=[callback] if callback is not None else None,
                )
            except (PresentationGenerateError, ValueError) as e:
                logger.error(
                    "presentation_generator_node generate failed",
                    exception=e,
                    request_id=request_id,
                    blueprint_id=blueprint_id,
                )
                return _reply(state, f"발표자료 생성 실패: {e}")
            logger.info(
                "presentation_generator_node done",
                request_id=request_id,
                blueprint_id=blueprint_id,
                file_id=result.file_id,
                slide_count=result.slide_count,
                warnings=len(result.warnings),
            )
            return _reply(state, _render_presentation_summary(blueprint, result))

        return presentation_generator_node

    def _render_wiki_guidance_block(
        self, workers: list[WorkerDefinition], wiki_toc_block: str
    ) -> str:
        """위키 지침 우선 판단 기준 블록 (wiki-guided-routing D3 — 강제 아님).

        주입 조건: 목차 블록이 렌더됐고, wiki_read 워커가 있으며, 그 외 tool 워커가
        1개 이상. 위키 미등록 에이전트의 결정 프롬프트는 바이트 동일하게 유지된다.
        목록 프레이밍 금지([[supervisor-graph-contracts]] §2): "관련 항목이 보이면"
        조건부로만 적고, 없으면 적용하지 않는다고 명시한다.
        Plan SC: FR-04.
        """
        wiki_worker = _wiki_worker_id(workers)
        if not wiki_toc_block or not wiki_worker:
            return ""
        others = [
            w for w in workers
            if w.worker_type == "tool" and w.worker_id != wiki_worker
        ]
        if not others:
            return ""
        return "\n".join([
            "\n\n[위키 지침 처리 기준]",
            (
                "- 시스템 프롬프트의 [에이전트 지식 위키 목차]에 이번 요청과 관련된 "
                "항목(주제·출처·절차)이 보이면, 외부에서 자료를 수집하는 워커를 부르기 "
                f"전에 먼저 {wiki_worker}로 그 문서를 열람하세요."
            ),
            (
                "- 열람한 지침에 URL·경로·절차가 적혀 있으면, 다음 워커의 task에 그 값을 "
                "그대로 적으세요. 지침이 있는데 다른 URL을 추측해 쓰지 마세요."
            ),
            "- 목차에 관련 항목이 없으면 이 기준은 적용하지 않습니다.",
        ])

    def _render_docgen_guidance_block(
        self, workers: list[WorkerDefinition], catalog_meta: dict | None = None
    ) -> str:
        """문서 생성 라우팅 판단 기준 블록 (D6 — 순서 강제 아님).

        주입 조건: generator 워커 존재 and 그 외 워커 1개 이상.
        """
        generator_ids = [
            w.worker_id for w in workers
            if w.worker_type == "tool"
            and w.tool_id in ("document_generator", "presentation_generator")
        ]
        others = [w for w in workers if w.worker_id not in generator_ids]
        if not generator_ids or not others:
            return ""
        search_ids = [
            w.worker_id for w in others
            if w.worker_type == "tool"
            and self._resolve_category(w, catalog_meta) == "search"
        ]
        analysis_ids = [
            w.worker_id for w in others
            if w.worker_type == "tool"
            and self._resolve_category(w, catalog_meta) == "analysis"
        ]
        gen_list = ", ".join(generator_ids)
        lines = [
            "\n\n[문서 생성 처리 기준]",
            (
                f"문서 생성 요청 시: 문서 아웃라인을 채우는 데 필요한 정보가 "
                f"대화와 보유 데이터에 충분하면 다른 워커를 거치지 말고 바로 "
                f"문서생성 워커({gen_list})로 위임하세요"
                f"(예: 날짜·사유가 대화에 명시된 신청서류)."
            ),
        ]
        if search_ids:
            lines.append(
                f"외부/내부 근거 조사가 필요하면 검색 워커"
                f"({', '.join(search_ids)})를 먼저 호출해 수집한 뒤 위임하세요."
            )
        if analysis_ids:
            lines.append(
                f"데이터 분석이 필요하면 분석 워커"
                f"({', '.join(analysis_ids)})를 먼저 호출한 뒤 위임하세요."
            )
        lines.append(
            "문서생성 워커는 이전 워커들의 산출물 전체를 근거로 사용합니다."
        )
        return "\n".join(lines)

    @staticmethod
    def _split_fill_context(messages: list) -> tuple[str, str]:
        """누적 state.messages → (근거 블록, 대화 블록) 분리 (GB2).

        근거 = 상류 워커 산출물(AIMessage name=<worker_id> 규약), 대화 = 나머지.
        """
        worker_outputs = [m for m in messages if _is_worker_output(m)]
        evidence_block = "\n\n---\n\n".join(
            f"[{getattr(m, 'name', '')}]\n{message_text(m)}"
            for m in worker_outputs
        )
        return evidence_block, _conversation_block(messages)

    def _split_budgeted_context(
        self, messages: list, request_id: str = "",
    ) -> tuple[str, str]:
        """생성기용 (근거 블록, 대화 블록) — 워커별 균등 할당 근거.

        Design Ref: document-generator-evidence-budget §4.1. 문서생성기·엑셀 생성·
        표 계산·발표자료 노드 전용. 문서추출기·이미지 생성은 `_split_fill_context`
        를 그대로 쓴다(범위 밖, 계약 테스트 C-1).
        """
        items = [
            EvidenceItem(name=getattr(m, "name", "") or "", body=message_text(m))
            for m in messages if _is_worker_output(m)
        ]
        result = self._evidence_budget.render(items)
        self._log_evidence_budget(result, request_id)
        return result.text, _conversation_block(messages)

    def _log_evidence_budget(
        self, result: EvidenceBudgetResult, request_id: str,
    ) -> None:
        """FR-08 — 워커별 글자 수만 남긴다(근거 본문은 로그 금지)."""
        if not result.stats:
            return
        self._logger.info(
            "evidence_budget_applied",
            request_id=request_id,
            worker_count=len(result.stats),
            # Act-1 G-6: 본문 단위 3종(압축 전·후·반영) + 블록 전체 길이
            original_chars=result.original_chars,
            compacted_chars=result.compacted_chars,
            kept_body_chars=result.kept_body_chars,
            kept_chars=len(result.text),
            truncated=result.truncated,
            items=[
                {
                    "name": s.name,
                    "original": s.original_chars,
                    "compacted": s.compacted_chars,
                    "kept": s.kept_chars,
                    "truncated": s.truncated,
                }
                for s in result.stats
            ],
        )

    @staticmethod
    def _render_compose_summary(template, result) -> str:
        """합성 결과 AIMessage 본문 (Design §4-2) — 채운 값 병기(R3) + 공란 안내(GB6)."""
        lines = [
            f"문서 「{template.name}」 생성 완료 ({result.filename})",
            (
                f"다운로드: [{result.filename}]"
                f"(/api/v1/document-extractor/files/{result.file_id})"
            ),
        ]
        if result.filled_slots:
            filled = " · ".join(
                f"{label}={value}" for label, value in result.filled_slots.items()
            )
            lines.append(f"[채운 항목] {filled}")
        if result.unfilled_labels:
            lines.append(
                "[공란(근거 없음 — 직접 확인 필요)] "
                + ", ".join(result.unfilled_labels)
            )
        return "\n".join(lines)

    def _create_analysis_node(self, llm, worker_id: str, system_prompt: str):
        """분석 전용 노드.

        - attachments에 엑셀이 있고 getter가 주입돼 있으면 ExcelAnalysisWorkflow 래핑 호출.
        - 그 외에는 직전 검색결과(있으면)/전체 대화 문맥(없으면)을 질문 기준으로 LLM 분석.
        분석 결과만 AIMessage(name=<worker_id>)로 반환하고 supervisor로 복귀(quality_gate 경유).
        """
        logger = self._logger
        get_excel_wf = self._excel_analysis_workflow_getter

        async def analysis_node(state: SupervisorState) -> dict:
            from langchain_core.messages import AIMessage

            messages = state["messages"]
            question = latest_user_question(messages)
            attachments = state.get("attachments", [])
            # excel-multi-source-join Design §3.2: 엑셀 첨부 전부를 넘긴다
            excels = [a for a in attachments if a.get("type") == "excel"]
            excel = excels[0] if excels else None

            wf = get_excel_wf() if (excel and get_excel_wf is not None) else None
            source_items: list[dict] = []
            if wf is not None:
                branch = "excel"
                analysis_text, raw = await self._run_excel_analysis(
                    wf, question, excel, logger, excels=excels,
                )
                # analysis-source-preservation: 파싱 원천을 상태 채널로 노출.
                if raw is not None:
                    source_items = [
                        {"origin": worker_id, "kind": "raw_source", "excel": raw}
                    ]
            else:
                branch = "context"
                analysis_text = await self._analyze_context(
                    llm, system_prompt, question, messages,
                )

            logger.info(
                "analysis_node executing",
                worker_id=worker_id,
                branch=branch,
                question_length=len(question),
            )

            token_delta = len(analysis_text) // 4
            result = {
                "messages": [AIMessage(content=analysis_text, name=clamp_llm_name(worker_id))],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + token_delta,
            }
            # context 분기는 키 미포함 → SupervisorState.analysis_source 빈 배열 유지.
            if source_items:
                result["analysis_source"] = source_items
            return result

        return analysis_node

    async def _run_excel_analysis(
        self, wf, question: str, excel: dict, logger,
        excels: list[dict] | None = None,
    ) -> tuple[str, dict | None]:
        """기존 ExcelAnalysisWorkflow 래핑 호출.

        Returns:
            (analysis_text, raw_excel_dict|None) — 원천은 파싱 성공분(sheets 키)만.
            예외 시 (에러 메시지, None) 반환(그래프 비중단).
        """
        initial = {
            "request_id": "",
            "user_query": question,
            "excel_data": _excel_input(excel, excels or []),
            "current_attempt": 0,
            "max_attempts": 3,
            "analysis_text": "",
            "confidence_score": 0.0,
            "hallucination_score": 0.0,
            "needs_web_search": False,
            "web_search_results": "",
            "attempts_history": [],
            "is_complete": False,
            "final_status": "pending",
            "error_message": "",
            "viz_decision": "",
            "charts": [],
            # analyze-user-context: ContextVar(run_agent_use_case에서 세팅됨) 기반 사용자 블록.
            "user_context_block": render_user_context_block(
                get_current_auth_context()
            ),
        }
        try:
            final = await wf.run(initial)
        except Exception as e:
            logger.error("analysis_node excel workflow failed", exception=e)
            return (f"엑셀 분석 실패: {e}", None)
        text = final.get("analysis_text", "") or "(엑셀 분석 결과 없음)"
        raw = final.get("excel_data")
        # 파싱 성공분만 원천으로 인정 (sheets = to_dict 결과). 미파싱 {file_path}는 제외.
        raw = raw if isinstance(raw, dict) and "sheets" in raw else None
        return (_with_skipped_notes(text, raw), raw)

    async def _analyze_context(
        self, llm, system_prompt: str, question: str, messages: list
    ) -> str:
        """검색결과(있으면)/전체 대화 문맥(없으면)을 데이터로 질문에 대한 분석 수행."""
        search_results = [
            message_text(m) for m in messages if _is_search_result(m)
        ]
        if search_results:
            context = "\n\n---\n\n".join(search_results)
            source_hint = "아래 검색 결과를 데이터로 삼아"
        else:
            context = "(별도 검색 결과 없음 — 전체 대화 문맥을 분석 대상으로 함)"
            source_hint = "아래 전체 대화 문맥을 데이터로 삼아"

        # fix-anthropic-prefill-error: 비검색 워커 출력이 마지막이면 user로 교정.
        conversation = ensure_user_tail(
            [m for m in messages if not _is_search_result(m)],
            instruction="위 데이터를 바탕으로 분석을 수행하세요.",
        )
        # analyze-user-context: ContextVar 기반 사용자 블록을 system prompt 앞에 prepend.
        # 미인증이면 ""라 기존 동작과 동일.
        user_block = render_user_context_block(get_current_auth_context())
        # Design Ref: runtime-datetime-context §D6 — 별도 호출 시점이라 재렌더.
        datetime_block = render_datetime_block(
            self._agent_timezone, logger=self._logger
        )
        # 분석 노드는 자연어 텍스트만 생성. 차트 생성은 chart_builder가 전담하므로
        # 공용 가이드로 출력 형식/범위를 못박는다(excel 분석 노드와 일원화).
        analysis_prompt = (
            f"{datetime_block}{user_block}{system_prompt}\n\n"
            f"당신은 데이터 분석가입니다. {source_hint} 사용자의 질문에 답합니다.\n\n"
            f"{ANALYSIS_OUTPUT_GUIDE}\n\n{DATA_GAP_GUIDE}\n\n"
            f"[분석 대상 데이터]\n{context}\n\n[질문]\n{question}"
        )
        response = await llm.ainvoke(
            [{"role": "system", "content": analysis_prompt}, *conversation]
        )
        content = message_text(response)
        # 새어 나온 코드블록/JSON 제거 → chart_router/품질검증이 깨끗한 텍스트 수신.
        return ANALYSIS_OUTPUT_SANITIZER.strip(content)

    def _wrap_worker(
        self, worker_id: str, worker_agent, tool_call_limit: int | None = None
    ):
        """react 워커 노드 래퍼.

        Args:
            worker_id: 워커 id
            worker_agent: create_agent 산출물
            tool_call_limit: 이 워커에 적용된 도구 호출 상한 (Gap-01 관측용).
                None이면 상한 표기 없이 횟수만 남긴다 — 기존 호출부 호환.
        """
        logger = self._logger

        async def wrapped(state: SupervisorState) -> dict:
            result = await worker_agent.ainvoke(
                {"messages": _build_worker_input(state)}
            )
            result_messages = result.get("messages", [])

            # worker-toolmessage-leak-fix D1: 워커 규약은 최종 AIMessage(name) 1건.
            # react agent 내부 트레이스(tool_calls·ToolMessage)를 state로 유출하면
            # final_answer_node 필터가 짝을 깨 고아 tool 메시지가 됨 (OpenAI 400).
            answer_content = ""
            if result_messages:
                last = result_messages[-1]
                answer_content = (
                    message_text(last)
                )

            answer_msg = AIMessage(content=answer_content, name=clamp_llm_name(worker_id))
            token_delta = (
                len(answer_content) // 4 if isinstance(answer_content, str) else 0
            )

            out: dict = {
                "messages": [answer_msg],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + token_delta,
            }
            # Design Ref: worker-context-injection §6.3 (FR-09) — 도구 차단은
            # react agent 내부 트레이스에만 남아 실행 이력에서 보이지 않는다.
            # 내부 트레이스가 state로 유출되기 전에 여기서 요약만 건져 올린다.
            blocked_summary = _blocked_step_summary(result_messages)
            # Design Ref: wiki-guided-routing D4 — 도구 오류도 트레이스에만 남는다.
            # 결정적 신호(오류 status·접두어)만 state로 올리고 판단은 supervisor LLM에.
            # Plan SC: FR-05
            out["last_worker_error"] = ToolErrorPolicy.summarize(result_messages)
            # Design Ref: Analysis Gap-01 (FR-12) — 상한 도달은 langchain
            # 내부에서 처리돼 이력에 남지 않는다. 횟수를 함께 실어 이번
            # 사이클의 지표(호출 몇 회로 줄었는가)를 측정 가능하게 한다.
            # approval-gate Design §2.1 ②: 게이트가 차단한 도구 호출의 신호를
            # 내부 트레이스가 사라지기 전에 건져 올린다. 비어 있으면 {} 이므로
            # 게이트 미적용 워커는 기존과 동일한 출력이다.
            out["approval_pending"] = _extract_approval_pending(
                result_messages, worker_id
            )
            call_summary = _tool_call_step_summary(result_messages, tool_call_limit)
            if call_summary:
                logger.info(
                    "worker tool calls",
                    worker_id=worker_id,
                    summary=call_summary,
                    limit=tool_call_limit,
                )
            summary = " / ".join(s for s in (call_summary, blocked_summary) if s)
            if summary:
                out[STEP_OUTPUT_SUMMARY_KEY] = summary
            # excel-report-pivot-sources Design §3.7: ToolMessage가 state로 유출되기 전
            # 표만 raw 원천으로 건져 올린다 (messages 규약은 그대로 AIMessage 1건).
            table_sources = table_sources_from_messages(
                result_messages, origin=worker_id, logger=logger
            )
            if table_sources:
                out["analysis_source"] = table_sources
            return out

        return wrapped

    def _build_sub_agent_input(
        self,
        state: SupervisorState,
        worker_id: str,
        strategy: SubAgentContextStrategy,
    ) -> SubAgentInput:
        """Design Ref: subagent-context-scope §6 — 조립 실패는 현행 입력으로 (D-08).

        관측·문맥 보강 기능 때문에 서브에이전트 위임 자체를 막지 않는다.
        """
        try:
            built = strategy.build(state, worker_id)
        except Exception as e:
            self._logger.error(
                "sub_agent input build failed, falling back to last message",
                exception=e, worker_id=worker_id,
            )
            return legacy_input(state.get("messages", []))
        self._logger.info(
            "sub_agent input built",
            worker_id=worker_id, blocks=len(built.messages), summary=built.summary,
        )
        return built

    def _forward_turn_images(
        self, messages: list[dict], state: SupervisorState,
        supports_vision: bool, provider: str,
    ) -> list[dict]:
        """서브에이전트 입력의 마지막 user 블록에 이미지(또는 마커)를 덧붙인다 (D-03)."""
        if not messages or not _turn_has_images(state):
            return messages
        images = [a for a in state.get("attachments", []) or [] if a.get("type") == "image"]
        names = [a.get("file_name") or "image" for a in images]
        last = messages[-1]
        builder = getattr(self, "_image_block_builder", None)
        blocks = self._rebuild_image_blocks(images, provider) if (
            supports_vision and builder is not None
        ) else []
        if blocks:
            content = [{"type": "text", "text": message_text(last)}, *blocks]
            return [*messages[:-1], {**last, "content": content}]
        marker = ImageAttachmentPolicy.unsupported_marker(names)
        return [*messages[:-1], {**last, "content": f"{message_text(last)}\n{marker}"}]

    def _rebuild_image_blocks(self, images: list[dict], provider: str) -> list[dict]:
        """저장된 첨부 파일로 서브 provider 포맷 블록 생성. 실패하면 빈 목록(→ 마커)."""
        builder = getattr(self, "_image_block_builder", None)
        detail = getattr(self, "_image_detail", "high")
        try:
            return [
                builder.build_from_path(
                    provider, mime=a["mime"], path=a["file_path"], detail=detail,
                )
                for a in images
            ]
        except Exception as e:
            self._logger.warning(
                "sub_agent image forward failed, falling back to marker",
                exception=e, provider=provider, count=len(images),
            )
            return []

    async def _condense_sub_agent_answer(
        self, messages: list, worker_id: str, request_id: str
    ) -> str:
        """하위 결과 → 부모에 실을 본문.

        Design Ref: sub-agent-handoff-quality §3.3 (Plan SC-2~SC-4) — 요약기가
        없으면 기존처럼 담당별 산출을 그대로 이어 붙인다.
        """
        answer = collect_sub_agent_answer(messages)
        # getattr: __init__ 을 거치지 않은 인스턴스(테스트)도 동작 (D-07 관례)
        condenser = getattr(self, "_sub_agent_answer_condenser", None)
        if condenser is None:
            return answer
        parts = collect_sub_agent_parts(messages)
        condensed = await condenser.condense(answer, parts, worker_id, request_id)
        return condensed.text

    def _wrap_sub_agent(
        self,
        worker_id: str,
        sub_graph,
        strategy: SubAgentContextStrategy | None = None,
        *,
        supports_vision: bool = False,
        provider: str = "",
        token_limit: int = TokenLimitPolicy.DEFAULT,
        wiki_agent_id: str | None = None,
        request_id: str = "",
    ):
        # D-07: 인자로 받는다 — __init__을 거치지 않은 인스턴스(테스트)도 동작.
        strategy = strategy or TaskWithOriginStrategy()

        async def wrapped(state: SupervisorState) -> dict:
            # Plan SC: SC-1/SC-2 — [원 질문]+[참고 자료]+[현재 작업(+재시도 사유)].
            sub_input = self._build_sub_agent_input(state, worker_id, strategy)
            # chat-image-attachment FR-07: 이번 턴 이미지를 서브 모델이 볼 수 있으면
            # provider 포맷으로 재생성해 덧붙이고, 아니면 마커 문장만 덧붙인다.
            sub_messages_in = self._forward_turn_images(
                sub_input.messages, state, supports_vision, provider,
            )

            # agent-recursion-limit D8: 반복 한도는 부모의 절반(정책 상수, 하한 보장).
            # 기존 state(키 부재) 하위호환을 위해 get + 정책 기본값.
            sub_limit = IterationLimitPolicy.sub_agent_limit(
                state.get("max_iterations", IterationLimitPolicy.DEFAULT)
            )
            # agent-token-limit D7 (Plan SC: SC-4): 토큰 예산은 서브 에이전트 자기
            # 정의의 값 — 부모 절반 상속(state["token_limit"] // 2)은 폐기했다.
            # 부모의 token_usage 합산(아래 out)은 유지한다.
            sub_initial = build_initial_state(
                messages=sub_messages_in,
                config=SupervisorConfig(
                    max_iterations=sub_limit,
                    token_limit=token_limit,
                ),
                available_workers=[],
                # image-generation-tool D-09: 서브 그래프 이미지 상한 = 부모의 절반
                image_generation_max_per_turn=ImageGenerationPolicy.sub_agent_cap(
                    self._effective_image_cap(state)
                ),
            )

            # 서브 그래프도 config 미전달 시 기본 recursion_limit(25 스텝)에
            # 걸리는 동일 결함이 있어 파생값을 함께 전달한다 (D8).
            # subagent-wiki-scope §2.2 (Plan SC-2·SC-3): 하위 그래프 구간만 위키 조회
            # 기준을 하위 에이전트로 — 종료·예외·취소 시 복원. RunContext 는 그대로.
            with wiki_agent_scope(wiki_agent_id):
                result = await sub_graph.ainvoke(
                    sub_initial,
                    config={
                        "recursion_limit": IterationLimitPolicy.derive_recursion_limit(
                            sub_limit
                        ),
                    },
                )
            # wizard-role-subagents SC-3: 마지막 메시지가 아니라 워커 산출 전부.
            answer_content = await self._condense_sub_agent_answer(
                result.get("messages", []), worker_id, request_id
            )

            from langchain_core.messages import AIMessage
            # web-search-freshness §3.4: 하위 검색의 기준일을 상위 답변까지 전달한다.
            basis_notes = collect_basis_notes(result.get("messages"))
            answer_msg = AIMessage(
                content=answer_content, name=clamp_llm_name(worker_id),
                additional_kwargs=(
                    {FRESHNESS_NOTES_KEY: basis_notes} if basis_notes else {}
                ),
            )
            sub_token_usage = result.get("token_usage", 0)

            out = {
                "messages": [answer_msg],
                "last_worker_id": worker_id,
                "token_usage": state["token_usage"] + sub_token_usage,
                # FR-07: 입력 요약(길이·개수만) — 실행 이력 step output_summary.
                STEP_OUTPUT_SUMMARY_KEY: sub_input.summary,
            }
            # image-generation-tool D-09: 서브 그래프 생성 이미지·건수를 부모에 합산
            sub_images = result.get("generated_images") or []
            if sub_images:
                out["generated_images"] = [
                    *(state.get("generated_images") or []), *sub_images,
                ]
                out["generated_image_count"] = (
                    state.get("generated_image_count", 0)
                    + int(result.get("generated_image_count") or len(sub_images))
                )
            # approval-gate-run-termination Analysis G3: 서브 그래프의 승인 대기 신호를
            # 부모로 올려 부모 런도 종료시킨다. 재개는 부모 그래프 워커에 결과를
            # 주입하므로 worker_id 를 이 래퍼(부모 워커)로 바꾼다.
            pending = result.get("approval_pending") or {}
            if pending:
                out["approval_pending"] = {**pending, "worker_id": worker_id}
            return out

        return wrapped


def _build_image_command(
    draft: ImageRequestDraft, attachments: list[dict], owner_user_id: str, request_id: str,
) -> GenerateImageCommand:
    """ImageRequestDraft + 이번 턴 첨부 → GenerateImageCommand (D-08 폴백 포함)."""
    requested = GenerationMode(draft.mode)
    idx = draft.source_image_index if draft.source_image_index is not None else 0
    source = None
    if requested == GenerationMode.EDIT and attachments:
        chosen = attachments[idx] if 0 <= idx < len(attachments) else attachments[0]
        source = SourceImage(
            file_path=str(chosen.get("file_path", "")),
            mime=str(chosen.get("mime") or "image/png"),
            file_name=str(chosen.get("file_name") or "image"),
        )
    mode, fell_back = ImageGenerationPolicy.resolve_mode(
        requested, has_attachment=source is not None,
    )
    return GenerateImageCommand(
        prompt=draft.prompt, size=ImageSize(draft.size), quality=ImageQuality(draft.quality),
        mode=mode, source_image=source if mode == GenerationMode.EDIT else None,
        owner_user_id=owner_user_id, request_id=request_id, fell_back_to_generate=fell_back,
    )


_NO_RETRY_HINT = (
    "(같은 요청을 다시 시도해도 결과가 같습니다. 재시도하지 말고 이 사유를 "
    "사용자에게 그대로 안내한 뒤 마무리하세요.)"
)


def _rejection_notice(e: ImageGenerationError) -> str:
    """거부 안내 본문. 재시도 무의미(retryable=False)면 supervisor 재시도 루프를 끊는 힌트를 붙인다.

    2026-11 실런: 모델 미접근 400 에 supervisor 가 같은 워커를 8회 재호출했다.
    """
    if getattr(e, "retryable", True) is False:
        return f"{e.user_message}\n{_NO_RETRY_HINT}"
    return e.user_message


def _turn_has_images(state: SupervisorState) -> bool:
    """이번 턴 사용자 메시지에 이미지 블록이 있는가 (마지막 human 기준)."""
    for m in reversed(state.get("messages", []) or []):
        role = m.get("role") if isinstance(m, dict) else getattr(m, "type", "")
        if role in ("human", "user"):
            return is_multimodal(m) and bool(image_blocks(m))
    return False


def _last_human_text(messages: list) -> str:
    """사용자 지시 = 마지막 HumanMessage 본문 (없으면 빈 문자열)."""
    for m in reversed(messages):
        if getattr(m, "type", "") == "human":
            return message_text(m)
    return ""


def _function_node_reply(state, worker_id: str, content: str) -> dict:
    """전용 함수 노드 응답 — 워커 이름 AIMessage + 토큰 근사 누적."""
    from langchain_core.messages import AIMessage

    return {
        "messages": [AIMessage(content=content, name=clamp_llm_name(worker_id))],
        "last_worker_id": worker_id,
        "token_usage": state["token_usage"] + len(content) // 4,
    }


def _render_table_compute(result) -> str:
    """표 계산 결과 → `[표 계산 결과]` 글자 (table-compute-worker §3.3 C-3)."""
    cut = set(result.cut_sheets)
    lines = [TABLE_COMPUTE_MARKER]
    for sheet in result.sheets:
        lines.append(f"시트 「{sheet.name}」")
        lines.append(" | ".join(sheet.columns))
        lines.extend(" | ".join(row) for row in sheet.rows)
        if sheet.name in cut:
            total = result.total_rows.get(sheet.name, len(sheet.rows))
            lines.append(
                f"(전체 {total}행 중 앞 {len(sheet.rows)}행 — 전체가 필요하면 "
                "엑셀 생성 워커로 파일을 만드세요)"
            )
    # excel-join-reject-surface §3.6: 메모는 빈 줄 뒤 — 계산 블록(머리말~빈 줄)의
    # 숫자로 세지 않게 한다 (grounding-computed-values 의 블록 규칙)
    notes = _warn_lines(getattr(result, "notes", ()))
    if notes:
        lines.extend(["", *notes])
    return "\n".join(lines)


def _warn_lines(notes) -> list[str]:
    """결과 메모 → 경고 줄 (표시는 한 번만)."""
    return [n if n.startswith(_WARN_MARK) else f"{_WARN_MARK} {n}" for n in notes]


def _render_small_sheets(small_sheets) -> list[str]:
    """작은 결과 시트 값 → `[결과 시트 값]` 줄들 (followup-reinjection-trim Act-1)."""
    if not small_sheets:
        return []
    lines = [RESULT_SHEET_MARKER]
    for sheet in small_sheets:
        lines.append(f"시트 「{sheet.name}」")
        lines.append(" | ".join(sheet.columns))
        lines.extend(" | ".join(row) for row in sheet.rows)
    return lines


def _render_presentation_summary(blueprint, result) -> str:
    """발표자료 생성 결과 AIMessage 본문 — 다운로드 링크 + 경고."""
    lines = [
        f"발표자료 「{blueprint.name}」 생성 완료 ({result.filename}, "
        f"{result.slide_count}장, 차트 {result.chart_count}개)",
        (
            f"다운로드: [{result.filename}]"
            f"(/api/v1/document-extractor/files/{result.file_id})"
        ),
    ]
    if result.pdf_file_id:
        lines.append(
            f"PDF: [{blueprint.name}.pdf]"
            f"(/api/v1/document-extractor/files/{result.pdf_file_id})"
        )
    if result.warnings:
        lines.append("[주의] " + " / ".join(result.warnings[:5]))
    return "\n".join(lines)


# ── answer-citation-verification S8 헬퍼 ─────────────────────────────


def _strip_citation_history(messages: list, citation_run) -> list:
    """지난 assistant 답변의 인용 표시 [n] 제거 (D-10). 문자열 본문만 바꾼다."""
    out = []
    for m in messages:
        is_assistant = isinstance(m, AIMessage) or (
            isinstance(m, dict) and m.get("role") == "assistant"
        )
        text = message_text(m) if is_assistant else ""
        stripped = citation_run.strip_history(text) if text else text
        if stripped != text:  # 인용 표시가 있던 답변만 바꾼다
            m = (
                m.model_copy(update={"content": stripped})
                if isinstance(m, AIMessage) else {**m, "content": stripped}
            )
        out.append(m)
    return out


def _with_content(response, text: str):
    """정리된 본문으로 교체 — usage·response_metadata 는 보존(Analysis G-5 선례)."""
    if message_text(response) == text:
        return response
    if isinstance(response, AIMessage):
        return response.model_copy(update={"content": text})
    return AIMessage(content=text)


_WARN_MARK = "⚠️"


def _excel_input(excel: dict, excels: list[dict]) -> dict:
    """분석 워크플로 초기 excel_data — 2개 이상이면 files 로 전부 (Design §3.2).

    1개면 기존 모양 그대로(FR-13).
    """
    data = {
        "file_path": excel.get("file_path", ""),
        "user_id": excel.get("user_id", ""),
    }
    if len(excels) > 1:
        data["files"] = [
            {
                "file_path": e.get("file_path", ""),
                "user_id": e.get("user_id", ""),
                "file_name": e.get("file_name", ""),
            }
            for e in excels
        ]
    return data


def _with_skipped_notes(text: str, raw: dict | None) -> str:
    """분석 단계에서 읽지 못한 파일을 답변 끝에 알린다 (Design §3.7)."""
    lines = skipped_notes(raw)
    return "\n\n".join([text, "\n".join(lines)]) if lines else text
