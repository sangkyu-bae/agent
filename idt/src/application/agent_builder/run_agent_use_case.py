"""RunAgentUseCase: DB에서 워크플로우 로드 → LangGraph 동적 컴파일 → 실행.

AGENT-OBS-001 §5-1 통합:
- RunTracker 주입으로 ai_run 라이프사이클 관리
- UsageCallback 등록으로 모든 LLM 호출 자동 수집
- ContextVar로 RAG/Summarizer에 RunContext 전파
- user_message 저장은 graph 실행 전으로 이동 (user_message_id를 ai_run에 연결)

agent-run-streaming-sse Design §5.2 (2026-05-24):
- stream(): transport-독립 AsyncIterator[AgentRunEvent] 반환
- execute(): stream()을 내부 소비해 기존 RunAgentResponse 반환 (호환성 유지)
- LangGraph graph.ainvoke → graph.astream_events(version="v2") 전환
"""
import asyncio
import json
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Callable, Optional

from langchain_core.messages import AIMessage
from langgraph.errors import GraphRecursionError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.agent_builder.schemas import RunAgentRequest, RunAgentResponse
from src.application.agent_builder.sub_agent_references import missing_names
from src.application.agent_builder.supervisor_state import merge_analysis_sources
from src.application.agent_builder.search_pipeline import (
    format_draft_output,
    format_search_result,
    is_search_result,
    is_worker_output,
    split_draft_output,
)
from src.application.agent_builder.reference_context import attach_reference_context
from src.application.agent_builder.supervisor_nodes import build_initial_state
from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.application.agent_run.auth_context import (
    reset_current_auth_context,
    set_current_auth_context,
)
from src.application.agent_run.context import (
    RunContext,
    reset_run_context,
    set_current_run_context,
)
from src.application.agent_builder.reasoning_effort import resolve_run_effort
from src.application.agent_builder.message_content import (
    message_text,
    redact_messages,
)
from src.application.agent_builder.message_normalization import ends_on_user_message
from src.application.agent_builder.answer_basis_notes import (
    append_basis_notes,
    collect_basis_notes,
)
from src.application.agent_builder.answer_file_links import (
    append_missing_file_links,
    missing_file_links,
    turn_file_links,
)
from src.application.image_generation.answer_links import append_generated_images
from src.domain.agent_attachment.exceptions import VisionNotSupportedError
from src.domain.agent_attachment.interfaces import ImageBlockBuilderPort
from src.domain.agent_attachment.policies import (
    ExcelAttachmentPolicy,
    ImageAttachmentPolicy,
)
from src.domain.llm_model.entity import LlmModel
from src.domain.agent_run.auth_context import AuthContext
from src.domain.extension_hooks import SupplementalGrant
from src.application.agent_run.step_tracking import (
    _INPUT_SUMMARY_MAX_CHARS,
    track_step,
)
from src.application.agent_run.tracker import RunTracker
from src.application.conversation.interfaces import ConversationSummarizerInterface
from src.application.repositories.conversation_repository import (
    ConversationMessageRepository,
)
from src.application.repositories.conversation_summary_repository import (
    ConversationSummaryRepository,
)
from src.domain.approval.entity import (
    ApprovalRequest,
    GateSettings,
    ResumeSnapshot,
)
from src.domain.approval.notice_policy import ApprovalPendingNoticePolicy
from src.domain.hallucination.grounding import INTERNAL_LLM_TAG
from src.application.agent_builder.chat_stream_scope import is_chat_answer_stream
from src.domain.approval.policies import ApprovalPolicy
from src.infrastructure.approval.snapshot import SnapshotSerializer
from src.domain.agent_builder.interfaces import AgentDefinitionRepositoryInterface
from src.domain.agent_builder.rag_tool_config import clamp_llm_name
from src.domain.agent_builder.policies import (
    AccessCheckInput,
    IterationLimitPolicy,
    VisibilityPolicy,
)
from src.domain.agent_skill.interfaces import AgentSkillRepositoryInterface
from src.domain.agent_skill.policies import InjectableSkill, SkillInjectionPolicy
from src.domain.agent_builder.schemas import (
    AgentDefinition,
    SupervisorConfig,
    WorkflowDefinition,
)
from src.domain.agent_run.interfaces import (
    RunSourcesReaderPort,
    RunToolTraceReaderPort,
)
from src.domain.agent_run.value_objects import (
    AgentRunEvent,
    AgentRunEventType,
    NodeType,
    RunId,
)
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy
from src.domain.conversation.entities import ConversationMessage, ConversationSummary
from src.domain.conversation.policies import SummarizationPolicy
from src.domain.conversation.value_objects import (
    AgentId,
    MessageRole,
    SessionId,
    TurnIndex,
    UserId,
)
from src.domain.llm_model.interfaces import LlmModelRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.application.pii_masking.message_masker import PiiMessageMasker
from src.domain.memory.run_extraction_policy import AgentRunMemoryExtractionPolicy
from src.domain.pii_masking.policies import PiiRunSummaryPolicy
from src.domain.pii_masking.schemas import PiiRunScope
from src.domain.tool_access.value_objects import ToolAccessSet
from src.application.tool_access.validation import excluded_info
from src.domain.prompt_guard.interfaces import PromptGuardPort
from src.domain.prompt_guard.policies import BLOCK_NOTICE_KO, BlockedTurnPolicy
from src.domain.prompt_guard.schemas import GuardDecision, GuardTier, InputSource
from src.infrastructure.langsmith.langsmith import make_agent_run_tracer
from src.infrastructure.langsmith.trace_extractor import TraceExtractor
from src.infrastructure.llm.usage_callback import UsageCallback
from src.infrastructure.persistence.repositories.conversation_repository import (
    SQLAlchemyConversationMessageRepository,
)


_PREVIEW_MAX = _INPUT_SUMMARY_MAX_CHARS  # 1024 chars (Design §7.4)
_RUN_FAILED_CODE_GRAPH = "GRAPH_EXEC_FAILED"
_STEP_NAME_SUPERVISOR = "supervisor"  # agent-chat-reasoning-display §10.1


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _SeqCounter:
    """AgentRunEvent.seq 단조 증가 카운터 (1부터)."""

    def __init__(self) -> None:
        self._n = 0

    def next(self) -> int:
        self._n += 1
        return self._n


@dataclass
class _StreamState:
    """stream() 실행 중 변경 가능한 누적 상태."""

    node_start_ts: dict[str, datetime] = field(default_factory=dict)
    tool_start_ts: dict[str, datetime] = field(default_factory=dict)
    final_messages: list = field(default_factory=list)
    # agent-recursion-limit D7: supervisor 가드의 limit_reached 캡처 → payload 플래그.
    limit_reached: bool = False
    # agent-token-limit D10: 도달 사유 latch (최초값 유지). 빈 값이면 payload 키 생략.
    limit_reason: str = ""
    # supervisor-chart-builder-node: chart_builder 노드가 생성한 Chart.js config.
    charts: list = field(default_factory=list)
    # analysis-source-preservation: analysis_node가 방출한 원천 데이터 채널.
    analysis_source: list = field(default_factory=list)
    # image-generation-tool D-03: 이번 턴 생성 이미지 메타 (답변 본문 후처리용).
    generated_images: list = field(default_factory=list)
    # approval-gate Design §2.1 ④: 게이트가 차단한 도구 호출 신호 (limit_reached 동형).
    approval_pending: dict = field(default_factory=dict)
    # approval-gate Design §3.1(v0.2): 재개용 최종 SupervisorState 스냅샷.
    # 최상위 chain_end 출력이 전체 상태다 — 워커 진입 후크가 없어 최종 상태를 쓴다.
    final_state: dict = field(default_factory=dict)
    # pii-masking-integration §4.5 (FR-09): 토큰 원복기와 LLM 호출별 노드명.
    pii_restorer: Any = None
    pii_token_nodes: dict = field(default_factory=dict)
    # FR-13 (Check G-2): 실패·한도 초과 경로에서도 요약을 남기려고 상태에 둔다.
    pii_scope: Any = None
    # tool-access-control FR-11: 권한으로 뺀 워커(서브에이전트 포함). 정상·강등 답변이 함께 쓴다.
    excluded_workers: list = field(default_factory=list)
    # sub-agent-reference-integrity §3.4: 삭제되어 뺀 하위 에이전트(중첩 포함).
    missing_sub_agents: list = field(default_factory=list)


def _redact_state_images(state: dict) -> dict:
    """그래프 상태 복사본 — messages 의 이미지 블록을 마커로 (G-C1)."""
    if not state.get("messages"):
        return state
    return {**state, "messages": redact_messages(state["messages"])}


def _image_attachments(attachments: list[dict] | None) -> list[dict]:
    """첨부 dict 중 이미지만 (chat-image-attachment Design §3.2)."""
    return [a for a in attachments or [] if a.get("type") == "image"]


def _saved_message_id(saved: Any) -> int | None:
    """저장 결과에서 정수 id 만 꺼낸다 (agent-run-feedback-wiring §6.1).

    id 미발급·테스트 대역(MagicMock)이면 None — payload 에 키를 싣지 않는다.
    """
    message_id = getattr(getattr(saved, "id", None), "value", None)
    return message_id if isinstance(message_id, int) else None


def _persisted_query(request: RunAgentRequest) -> str:
    """대화 기록에 저장할 본문 — 질문 + 이미지 마커 (FR-09).

    이미지가 없으면 질문 그대로.
    """
    names = [
        a.get("file_name") or "image" for a in _image_attachments(request.attachments)
    ]
    marker = ImageAttachmentPolicy.marker(names)
    return f"{request.query}\n{marker}" if marker else request.query


def _effective_model_id(agent: Any, request: RunAgentRequest) -> str:
    """요청 오버라이드가 있으면 그것을, 없으면 에이전트 설정을 쓴다 (D1).

    _prepare_graph(컴파일)와 _begin_observability(기록)가 같은 답을 내야
    ai_run.llm_model_id가 실제 호출된 모델을 가리킨다 (Plan FR-02).
    """
    return request.llm_model_id_override or agent.llm_model_id


def _effective_temperature(agent: Any, request: RunAgentRequest) -> float:
    """temperature 오버라이드 해석 (D9).

    0.0은 falsy이므로 `or`를 쓰면 에이전트 값으로 새어나가 재현성이 깨진다.
    """
    if request.temperature_override is not None:
        return request.temperature_override
    return agent.temperature


def _node_type_for(name: str) -> NodeType:
    if name == "supervisor":
        return NodeType.SUPERVISOR
    if name == "quality_gate":
        return NodeType.GATE
    if name == "final_answer":
        return NodeType.OTHER
    return NodeType.WORKER


def _truncate_json(obj: Any, max_chars: int = _PREVIEW_MAX) -> str:
    try:
        text = json.dumps(obj, ensure_ascii=False, default=str)
    except Exception:
        text = str(obj)
    return text[:max_chars] if len(text) > max_chars else text


def _collect_node_names(workflow: WorkflowDefinition) -> set[str]:
    """WorkflowCompiler가 graph.add_node로 등록할 노드 이름 집합."""
    names = {"supervisor", "quality_gate", "final_answer"}
    for w in workflow.workers:
        names.add(w.worker_id)
    return names


def _has_excel_attachment(attachments: list[dict] | None) -> bool:
    """analysis-data-continuity §3.3: 엑셀 첨부 턴 판정 (excel 항목 수집 조건)."""
    return any(a.get("type") == "excel" for a in attachments or [])


def _replace_worker_draft(messages: list, worker_id: str, draft: str) -> list:
    """worker_id 의 마지막 초안 메시지를 수정본으로 바꾼 사본.

    초안 메시지의 집행결과 칸(승인 대기 문구)은 그대로 둔다 — 재개 시
    주입되는 outcome 이 D-07 규칙으로 그 칸을 이긴다.
    """
    result = list(messages)
    for index in range(len(result) - 1, -1, -1):
        parsed = split_draft_output(result[index])
        if parsed is None or parsed[0] != worker_id:
            continue
        result[index] = AIMessage(
            content=format_draft_output(worker_id, draft, parsed[2]),
            name=result[index].name,
        )
        break
    return result


class RunAgentUseCase:
    # pii-masking-integration: 클래스 기본값 — __new__ 픽스처가 깨지지 않도록.
    _pii_masker: Optional[PiiMessageMasker] = None

    def __init__(
        self,
        repository: AgentDefinitionRepositoryInterface,
        llm_model_repository: LlmModelRepositoryInterface,
        compiler: WorkflowCompiler,
        logger: LoggerInterface,
        message_repo: ConversationMessageRepository,
        summary_repo: ConversationSummaryRepository,
        summarizer: ConversationSummarizerInterface,
        policy: SummarizationPolicy,
        tracker: Optional[RunTracker] = None,
        session_factory: Optional[async_sessionmaker[AsyncSession]] = None,
        agent_skill_repo: Optional[AgentSkillRepositoryInterface] = None,
        snapshot_policy: Optional[AnalysisSnapshotPolicy] = None,
        # approval-gate Design §2.1 ④: session -> ApprovalRepository 팩토리.
        # 미주입이면 적재를 건너뛴다 (기존 호출자 무회귀).
        approval_repo_factory=None,
        approval_gate_config: Optional[dict] = None,
        # Check G4: (session, agent_id, request_id) -> 게이트 config
        approval_gate_config_resolver=None,
        # prompt-guard Design §4.5: 채팅 입력 인젹션 가드. None 이면 비활성 —
        # 가드가 없던 상태와 동일하게 동작한다 (FR-10, 탈착형 이음매).
        prompt_guard: Optional[PromptGuardPort] = None,
        # agent-memory-injection Design §6.2 D6: 사용자 메모리 블록 조립기
        # (MemoryContextAssembler 동형, build_block 덕타입). None 이면 주입 비활성 —
        # 메모리가 없던 상태와 동일하게 동작한다 (Plan FR-06, 탈착형 이음매).
        memory_assembler=None,
        # chat-image-attachment Design §4.3 / D-05: 이미지 블록 빌더(provider 별 포맷).
        # None 이면 이미지 첨부를 받지 않는다 (precheck 가 VisionNotSupportedError).
        image_block_builder: Optional[ImageBlockBuilderPort] = None,
        image_max_count: int = 5,
        image_detail: str = "high",
        # excel-multi-source-join Design §3.1: 한 번에 받는 엑셀 첨부 개수 상한
        excel_max_count: int = 5,
        # pii-masking-integration §2.1 / D-03: 외부 LLM 경계 PII 마스킹. None 이면
        # 해제 — compile 에 scope 를 넘기지 않고 토큰도 그대로 흘린다(무회귀).
        pii_masker: Optional[PiiMessageMasker] = None,
        # agent-run-source-citations §2.3: 답변 근거 조회. None 이면 sources 없음.
        run_sources: Optional[RunSourcesReaderPort] = None,
        # agent-run-tool-trace §2.2: 답변별 도구 실행 내역 조회. None 이면 tool_trace 없음.
        run_tool_trace: Optional[RunToolTraceReaderPort] = None,
        # tool-access-control §2.1 (FR-09·10): 실행자 기준 도구 권한. None 이면 필터
        # 없음(기존 동작). 프로덕션 주입은 배선 계약 테스트가 고정한다.
        tool_access_resolver=None,
        # agent-run-memory-extraction §4.2: 메모리 후보 추출(MemoryExtractionService
        # 덕타입, kickoff). None 이면 추출 안 함 — 일반 채팅과 같은 서비스를 공유한다.
        memory_extractor=None,
    ) -> None:
        self._pii_masker = pii_masker
        self._memory_extractor = memory_extractor
        self._repository = repository
        self._tool_access_resolver = tool_access_resolver
        self._run_sources = run_sources
        self._run_tool_trace = run_tool_trace
        self._image_block_builder = image_block_builder
        self._image_max_count = image_max_count
        self._excel_max_count = excel_max_count
        self._image_detail = image_detail
        self._prompt_guard = prompt_guard
        self._memory_assembler = memory_assembler
        self._approval_repo_factory = approval_repo_factory
        self._approval_gate_config = approval_gate_config
        self._approval_gate_config_resolver = approval_gate_config_resolver
        self._llm_model_repository = llm_model_repository
        self._compiler = compiler
        self._logger = logger
        self._message_repo = message_repo
        self._summary_repo = summary_repo
        self._summarizer = summarizer
        self._policy = policy
        self._tracker = tracker  # None이면 관측성 비활성 (개발/테스트)
        # skill-agent-integration Phase A: 부착 Skill instruction 주입용 저장소.
        # None이면 주입 비활성 → 기존 동작 100% 유지.
        self._agent_skill_repo = agent_skill_repo
        # AGENT-OBS-001 fix: user_message는 별도 세션에서 즉시 commit해야
        # Tracker의 별도 세션 ai_run INSERT가 FK 락 대기에 빠지지 않는다.
        self._session_factory = session_factory
        # analysis-data-continuity: 분석 데이터 스냅샷 영속·재주입 정책.
        # None이면 기능 비활성 → 기존 동작 100% 유지 (하위호환).
        self._snapshot_policy = snapshot_policy

    # ── Public API ─────────────────────────────────────────────────────

    async def stream(
        self,
        agent_id: str,
        request: RunAgentRequest,
        request_id: str,
        viewer_user_id: str | None = None,
        viewer_department_ids: list[str] | None = None,
        *,
        auth_ctx: AuthContext | None = None,
        inject_memory: bool = False,
        include_sources: bool = False,
        include_tool_trace: bool = False,
        supplemental_grant: SupplementalGrant | None = None,
    ) -> AsyncIterator[AgentRunEvent]:
        """transport-독립 SSE/WS용 이벤트 스트림 (Design §5.2.2).

        supplemental_grant — graph-rag-foundation FR-20: 보조 검색(그래프) 실행 허용값.
        inject_memory 와 같은 이유로 **대화 라우트만** 만든다. 기본 None(닫힘) —
        웹훅·백그라운드·스케줄·RAGAS 는 넘기지 않는다(tests/contracts 고정).

        inject_memory — agent-memory-injection Act-1 (Analysis G1): 사용자 메모리
        주입은 **대화 라우트(WS·REST·SSE)만 True 로 opt-in** 한다. 웹훅·백그라운드
        잡도 auth_ctx 를 넘기므로 auth_ctx 유무로는 대화 여부를 구분할 수 없다 —
        기본 False(fail-closed)로 소유자 메모리가 외부 발송 결과에 섞이지 않게 한다.

        include_sources — agent-run-source-citations FR-12: 근거 칩을 그리는 WS
        경로만 True. 웹훅·백그라운드·RAGAS 에 조회 쿼리를 더하지 않는다.

        include_tool_trace — agent-run-tool-trace §4.3: 답변별 도구 실행 내역을 그리는
        WS 경로만 True. include_sources 와 같은 이유로 기본 False.

        이벤트 시퀀스:
            RUN_STARTED → (NODE_STARTED|NODE_COMPLETED|TOOL_*|TOKEN)*
            → ANSWER_COMPLETED → RUN_COMPLETED
            (예외 시 ANSWER 대신 RUN_FAILED, generator는 정상 종료)
        """
        seq = _SeqCounter()
        # pipeline-langsmith-tracing FR-07: 전역 `langsmith()` 제거.
        # `_build_graph_config` 의 per-run tracer(make_agent_run_tracer)가 이미
        # 프로젝트를 지정하므로 기능 손실이 없고, 전역을 켜면 이후 다른 경로의
        # run 까지 'agent-run' 으로 흘러간다.
        self._logger.info(
            "RunAgentUseCase.stream start",
            request_id=request_id, agent_id=agent_id,
        )

        agent = await self._authorize_and_load(
            agent_id, request_id, viewer_user_id, viewer_department_ids,
        )
        session_id = request.session_id or str(uuid.uuid4())
        # chat-image-attachment FR-09: DB 에는 질문 + 이미지 마커만 (바이트 없음)
        user_message_id = await self._save_user_message(
            _persisted_query(request), request.user_id, session_id, agent_id,
            persist=request.persist_conversation,
        )

        # Design Ref: agent-reasoning-effort §2.2 — 기록(ai_run)과 실행(compile)이
        # 같은 값을 쓰도록 관측 시작 전에 한 번만 해석한다.
        reasoning_effort = await self._resolve_reasoning_effort(
            agent, request, request_id
        )
        run_id, callback, ctx_token = await self._begin_observability(
            agent=agent, request=request, session_id=session_id,
            user_message_id=user_message_id, agent_id=agent_id,
            request_id=request_id, reasoning_effort=reasoning_effort,
        )

        # agent-user-context Design §4.4.1: AuthContext ContextVar 세팅
        # — graph 외부 호출(Tool, Repository)에서 fallback 조회 가능하게 함.
        auth_token = (
            set_current_auth_context(auth_ctx) if auth_ctx is not None else None
        )

        yield self._build_event(
            seq, AgentRunEventType.RUN_STARTED, run_id,
            {
                "run_id": run_id.value if run_id is not None else None,
                "session_id": session_id,
                "agent_id": agent_id,
            },
        )

        state = _StreamState()
        try:
            # prompt-guard Design §4.5 (D5): 그래프를 만들기 전에 입력을 검사한다.
            # Plan SC: 차단 시 LLM 호출 0 — 안내문은 결정적 템플릿이다 (FR-07/08).
            if self._prompt_guard is not None:
                decision = await self._inspect_with_step(
                    request, agent_id, session_id, run_id, callback, request_id,
                )
                if decision.enforced:
                    async for ev in self._guard_blocked_events(
                        seq=seq, run_id=run_id, request=request,
                        session_id=session_id, agent_id=agent_id,
                    ):
                        yield ev
                    return
            # pii-masking-integration §3.1 (FR-08): 런 1개의 vault.
            # 서브에이전트까지 같은 vault를 공유한다.
            pii_scope = self._start_pii_scope(state)
            # tool-access-control FR-11: 권한으로 뺀 워커(서브에이전트 포함) 수집
            graph, initial_state, graph_config = await self._prepare_graph(
                agent=agent, request=request, session_id=session_id,
                callback=callback, run_id=run_id, request_id=request_id,
                auth_ctx=auth_ctx, inject_memory=inject_memory,
                pii_scope=pii_scope,
                excluded_sink=state.excluded_workers,
                missing_sink=state.missing_sub_agents,
                supplemental_grant=supplemental_grant,
                reasoning_effort=reasoning_effort,
            )
            node_names = _collect_node_names(agent.to_workflow_definition())

            async for raw_ev in graph.astream_events(
                initial_state, config=graph_config, version="v2",
            ):
                mapped = self._map_event(raw_ev, seq, run_id, node_names, state)
                if mapped is not None:
                    yield mapped
                # agent-chat-reasoning-display §4.1: NODE_COMPLETED(supervisor) 직후
                extra = self._maybe_supervisor_reasoning(raw_ev, seq, run_id)
                if extra is not None:
                    yield extra

            await self._record_pii_step(pii_scope, run_id, callback, request_id)
            answer, tools_used = self._resolve_answer(state)
            # analysis-data-continuity D3: 턴의 분석 원천 데이터 스냅샷 수집.
            # analysis-source-preservation: 엑셀 원천(state.analysis_source) 병합.
            snapshot = self._collect_snapshot(
                request, state.final_messages, state.analysis_source,
            )
            # chat-chart-persistence D5: 차트 페이로드를 메시지와 함께 영속화.
            # 빈 리스트는 None으로 저장 (D2) — 재진입 시 이력 API가 복원.
            message_id = await self._save_assistant_message(
                answer, request.user_id, session_id, agent_id,
                charts=state.charts or None,
                analysis_data=snapshot,
                persist=request.persist_conversation,
            )
            # approval-gate Design §2.1 ④: 게이트가 걸렸으면 승인 요청을 영속한다.
            # 답변 이벤트보다 먼저 — 사용자가 "승인 대기" 문구를 본 시점에는
            # 이미 대기함에 건이 있어야 한다.
            approval_id = await self._persist_approval_if_pending(
                agent=agent, state=state, run_id=run_id,
                request=request, request_id=request_id,
                session_id=session_id,
            )
            # Design Ref: agent-run-memory-extraction §4.3 — 저장·승인 영속 뒤,
            # 답변 송출 전(클라이언트가 답변 직후 끊으면 이후 코드가 돌지 않는다).
            self._maybe_extract_memory(
                agent=agent, request=request, answer=answer, state=state,
                run_id=run_id, inject_memory=inject_memory, request_id=request_id,
            )
            # Design Ref: agent-run-feedback-wiring §4.3 — payload 는 _answer_payload 가
            # 만든다. agent-recursion-limit D7 / charts 선례: 플래그는 truthy 일 때만.
            answer_payload = self._answer_payload(
                answer, tools_used, message_id,
                approval_pending=bool(approval_id), approval_id=approval_id,
                limit_reached=state.limit_reached, charts=state.charts,
                # agent-token-limit D10: 빈 문자열이면 _answer_payload가 키를 생략
                limit_reason=state.limit_reason,
                # tool-access-control FR-11 (additive): 비어 있으면 키 생략
                excluded_tools=self._excluded_payload(state),
                # sub-agent-reference-integrity FR-05 (additive): 비어 있으면 키 생략
                missing_sub_agents=missing_names(state.missing_sub_agents),
            )
            await self._attach_sources(
                answer_payload, run_id, request_id, include_sources,
            )
            await self._attach_tool_trace(
                answer_payload, run_id, request_id, include_tool_trace,
            )
            yield self._build_event(
                seq, AgentRunEventType.ANSWER_COMPLETED, run_id, answer_payload,
            )

            run_url: Optional[str] = None
            if self._tracker is not None and run_id is not None:
                trace_id, run_url = TraceExtractor.extract()
                await self._tracker.complete_run(
                    run_id,
                    langsmith_trace_id=trace_id,
                    langsmith_run_url=run_url,
                )

            yield self._build_event(
                seq, AgentRunEventType.RUN_COMPLETED, run_id,
                {
                    "run_id": run_id.value if run_id is not None else None,
                    "langsmith_run_url": run_url,
                },
            )
        except asyncio.CancelledError as ce:
            self._logger.warning(
                "RunAgentUseCase.stream cancelled",
                request_id=request_id,
            )
            if self._tracker is not None and run_id is not None:
                await self._tracker.fail_run(run_id, ce)
            raise
        except GraphRecursionError as gre:
            # agent-recursion-limit D9: 파생 recursion_limit(D3)으로 도달 확률은
            # 낮지만, 발동 시에도 축적 메시지로 강등 답변을 시도한다 (오류 대신 답변).
            async for ev in self._degraded_completion_events(
                gre, seq=seq, run_id=run_id, state=state,
                request=request, session_id=session_id,
                agent_id=agent_id, request_id=request_id,
                include_sources=include_sources,
                include_tool_trace=include_tool_trace,
            ):
                yield ev
        except Exception as e:
            self._logger.error(
                "RunAgentUseCase.stream failed",
                exception=e, request_id=request_id,
            )
            if self._tracker is not None and run_id is not None:
                await self._tracker.fail_run(run_id, e)
            yield self._build_event(
                seq, AgentRunEventType.RUN_FAILED, run_id,
                {"code": _RUN_FAILED_CODE_GRAPH, "message": str(e)[:512]},
            )
        finally:
            self._log_pii_summary(state.pii_scope, request_id)
            if ctx_token is not None:
                reset_run_context(ctx_token)
            if auth_token is not None:
                reset_current_auth_context(auth_token)

    async def execute(
        self,
        agent_id: str,
        request: RunAgentRequest,
        request_id: str,
        viewer_user_id: str | None = None,
        viewer_department_ids: list[str] | None = None,
        *,
        auth_ctx: AuthContext | None = None,
        inject_memory: bool = False,
        supplemental_grant: SupplementalGrant | None = None,
    ) -> RunAgentResponse:
        """기존 시그니처. stream()을 내부 소비하여 RunAgentResponse 조립.

        Breaking change 0: 호출자(테스트, 라우터, 외부)는 코드 변경 불필요.
        auth_ctx는 키워드 전용으로 추가 — 기존 호출자는 영향 없음.
        inject_memory 는 stream() 과 같은 opt-in (기본 False) — 웹훅·백그라운드·
        스케줄·RAGAS 호출자는 그대로 두면 메모리가 주입되지 않는다.
        """
        final_answer = ""
        tools_used: list[str] = []
        run_id_str: Optional[str] = None
        session_id: str = request.session_id or ""
        failure_message: Optional[str] = None
        # agent-run-feedback-wiring G-M1: ANSWER 없이 끝나는 분기가 생겨도 미정의 금지
        assistant_message_id: int | None = None
        excluded_tools: list = []
        missing_sub_agents: list[str] = []

        async for ev in self.stream(
            agent_id, request, request_id,
            viewer_user_id, viewer_department_ids,
            auth_ctx=auth_ctx, inject_memory=inject_memory,
            supplemental_grant=supplemental_grant,
        ):
            if ev.event_type == AgentRunEventType.RUN_STARTED:
                run_id_str = ev.payload.get("run_id")
                session_id = ev.payload.get("session_id", session_id)
            elif ev.event_type == AgentRunEventType.ANSWER_COMPLETED:
                final_answer = ev.payload["answer"]
                tools_used = list(ev.payload["tools_used"])
                # agent-run-feedback-wiring D-05: 저장했을 때만 키가 있다.
                assistant_message_id = ev.payload.get("assistant_message_id")
                excluded_tools = list(ev.payload.get("excluded_tools") or [])
                missing_sub_agents = list(ev.payload.get("missing_sub_agents") or [])
            elif ev.event_type == AgentRunEventType.RUN_FAILED:
                failure_message = ev.payload.get("message", "unknown failure")

        if failure_message is not None:
            raise RuntimeError(failure_message)

        return RunAgentResponse(
            agent_id=agent_id,
            query=request.query,
            answer=final_answer,
            tools_used=tools_used,
            request_id=request_id,
            session_id=session_id,
            run_id=run_id_str,
            assistant_message_id=assistant_message_id,
            excluded_tools=excluded_tools,
            missing_sub_agents=missing_sub_agents,
        )

    # ── pii-masking-integration (Design §3.1, §4.5, FR-13) ───────────────

    def _start_pii_scope(self, state: _StreamState) -> Optional[PiiRunScope]:
        """런 scope 와 토큰 원복기를 만든다. 해제면 None."""
        if self._pii_masker is None:
            return None
        scope = self._pii_masker.new_scope()
        state.pii_restorer = self._pii_masker.new_stream_restorer(scope)
        state.pii_scope = scope
        return scope

    def _log_pii_summary(
        self, scope: Optional[PiiRunScope], request_id: str
    ) -> None:
        """FR-13 (Check G-2) — 런이 어떻게 끝나든 남기는 요약. shadow 집계의 원천."""
        if scope is None:
            return
        self._logger.info(
            "PII masking summary", request_id=request_id,
            summary=PiiRunSummaryPolicy.render(scope),
        )

    async def _record_pii_step(
        self, scope: Optional[PiiRunScope], run_id: Optional[RunId],
        callback: Optional[UsageCallback], request_id: str,
    ) -> None:
        """FR-13 — 정상 종료 런의 ai_run 스텝. 모드와 타입별 고유 건수만 남긴다."""
        if scope is None or self._tracker is None or run_id is None or callback is None:
            return
        summary = PiiRunSummaryPolicy.render(scope)
        async with track_step(
            tracker=self._tracker, callback=callback, run_id=run_id,
            node_name="pii_masking", node_type=NodeType.OTHER,
            logger=self._logger,
        ) as step:
            step.output_summary = summary

    # ── prompt-guard (Design §4.5) ──────────────────────────────────────

    async def _inspect_with_step(
        self,
        request: RunAgentRequest,
        agent_id: str,
        session_id: str,
        run_id: Optional[RunId],
        callback: Optional[UsageCallback],
        request_id: str,
    ) -> GuardDecision:
        """가드 검사 + ai_run 스텝 1건 (FR-13). 가드 자체 예외는 PASS 로 흡수한다.

        스텝은 tracker·run_id·callback 이 모두 있을 때만 남긴다 (관측은 degraded 허용).
        스텝 요약은 tier·규칙 id·판정만 — 원문 없음 (Design OQ5).
        """
        if self._tracker is None or run_id is None or callback is None:
            return await self._inspect_safe(request, agent_id, session_id, request_id)
        async with track_step(
            tracker=self._tracker, callback=callback, run_id=run_id,
            node_name="prompt_guard", node_type=NodeType.OTHER,
            input_summary=f"source={InputSource.USER_CHAT.value}",
            logger=self._logger,
        ) as step:
            decision = await self._inspect_safe(
                request, agent_id, session_id, request_id,
            )
            step.output_summary = decision.summary
        return decision

    async def _inspect_safe(
        self,
        request: RunAgentRequest,
        agent_id: str,
        session_id: str,
        request_id: str,
    ) -> GuardDecision:
        """가드가 채팅을 죽이면 안 된다 — 예외는 PASS + warning (Design §6)."""
        try:
            return await self._prompt_guard.inspect(
                request.query, source=InputSource.USER_CHAT, request_id=request_id,
                user_id=request.user_id, agent_id=agent_id, session_id=session_id,
            )
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "prompt_guard inspect failed — treating as PASS",
                exception=e, request_id=request_id, agent_id=agent_id,
            )
            return GuardDecision(
                tier=GuardTier.PASS, enforced=False, rule_ids=(), judge=None,
                judge_error="inspect_exception", input_len=len(request.query),
                input_hash12="", source=InputSource.USER_CHAT,
            )

    async def _guard_blocked_events(
        self,
        *,
        seq: _SeqCounter,
        run_id: Optional[RunId],
        request: RunAgentRequest,
        session_id: str,
        agent_id: str,
    ) -> AsyncIterator[AgentRunEvent]:
        """차단 턴 마감 — _degraded_completion_events 와 동형 (Design §4.5, FR-07).

        안내문 저장 → ANSWER_COMPLETED(guard_blocked=True, D2) → complete_run
        → RUN_COMPLETED.
        """
        message_id = await self._save_assistant_message(
            BLOCK_NOTICE_KO, request.user_id, session_id, agent_id,
            persist=request.persist_conversation,
        )
        # Design Ref: agent-run-feedback-wiring §4.3 (D-04) — 차단 턴도 평가 대상.
        yield self._build_event(
            seq, AgentRunEventType.ANSWER_COMPLETED, run_id,
            self._answer_payload(BLOCK_NOTICE_KO, [], message_id, guard_blocked=True),
        )
        if self._tracker is not None and run_id is not None:
            await self._tracker.complete_run(
                run_id, langsmith_trace_id=None, langsmith_run_url=None,
            )
        yield self._build_event(
            seq, AgentRunEventType.RUN_COMPLETED, run_id,
            {
                "run_id": run_id.value if run_id is not None else None,
                "langsmith_run_url": None,
            },
        )

    async def _attach_sources(
        self,
        payload: dict,
        run_id: Optional[RunId],
        request_id: str,
        include_sources: bool,
    ) -> None:
        """답변 payload 에 근거를 더한다. 있을 때만 키를 싣는다 (charts 선례).

        Design Ref: agent-run-source-citations §4.2. 조회 실패는 리더가 빈 목록으로
        흡수하므로 답변을 막지 않는다 (Plan FR-11).
        """
        if not include_sources or self._run_sources is None or run_id is None:
            return
        items = await self._run_sources.load_for_run(run_id, request_id)
        if items:
            payload["sources"] = [item.to_payload() for item in items]

    async def _attach_tool_trace(
        self,
        payload: dict,
        run_id: Optional[RunId],
        request_id: str,
        include_tool_trace: bool,
    ) -> None:
        """답변 payload 에 도구 실행 내역을 더한다. 있을 때만 키를 싣는다.

        Design Ref: agent-run-tool-trace §4.3 — 세션 API 와 같은 서비스를 지나 재진입
        화면과 같은 내역이 된다 (Plan R4). 조회 실패는 리더가 None 으로 흡수한다.
        플래그를 먼저 보므로 __new__ 로 만든 테스트 픽스처도 속성 없이 동작한다.
        """
        if not include_tool_trace or self._run_tool_trace is None or run_id is None:
            return
        trace = await self._run_tool_trace.load_for_run(run_id, request_id)
        if trace is not None and trace.items:
            payload["tool_trace"] = trace.to_payload()

    async def _degraded_completion_events(
        self,
        error: GraphRecursionError,
        *,
        seq: _SeqCounter,
        run_id: Optional[RunId],
        state: _StreamState,
        request: RunAgentRequest,
        session_id: str,
        agent_id: str,
        request_id: str,
        include_sources: bool = False,
        include_tool_trace: bool = False,
    ) -> AsyncIterator[AgentRunEvent]:
        """GraphRecursionError 안전망 (agent-recursion-limit D9).

        축적 메시지(state.final_messages)로 답변을 구성할 수 있으면 정상 완료
        시퀀스(ANSWER_COMPLETED[limit_reached]→RUN_COMPLETED)로 강등 처리하고,
        불가능할 때만 기존 RUN_FAILED 경로를 따른다.
        """
        self._logger.warning(
            "RunAgentUseCase.stream recursion limit hit — degraded completion",
            request_id=request_id, error=str(error)[:256],
        )
        answer, tools_used = self._parse_result({"messages": state.final_messages})
        if not answer:
            if self._tracker is not None and run_id is not None:
                await self._tracker.fail_run(run_id, error)
            yield self._build_event(
                seq, AgentRunEventType.RUN_FAILED, run_id,
                {"code": _RUN_FAILED_CODE_GRAPH, "message": str(error)[:512]},
            )
            return
        # answer-download-link-guard §3.2 C-4: 강등 답변에도 이번 턴 파일 링크 보존
        answer = self._append_turn_file_links(answer, state.final_messages)
        answer = self._append_basis_notes(answer, state.final_messages)

        snapshot = self._collect_snapshot(
            request, state.final_messages, state.analysis_source,
        )
        message_id = await self._save_assistant_message(
            answer, request.user_id, session_id, agent_id,
            charts=state.charts or None,
            analysis_data=snapshot,
            persist=request.persist_conversation,
        )
        # Design Ref: agent-run-feedback-wiring §4.3 (D-04) — 강등 답변도 평가 대상.
        answer_payload = self._answer_payload(
            answer, tools_used, message_id, limit_reached=True,
            # agent-token-limit D10: GraphRecursionError 강등은 반복 한도 계열
            limit_reason="iteration",
            # tool-access-control Check G-03: 강등 답변도 제외 도구를 알린다
            excluded_tools=self._excluded_payload(state),
            missing_sub_agents=missing_names(state.missing_sub_agents),
        )
        await self._attach_sources(answer_payload, run_id, request_id, include_sources)
        await self._attach_tool_trace(
            answer_payload, run_id, request_id, include_tool_trace,
        )
        yield self._build_event(
            seq, AgentRunEventType.ANSWER_COMPLETED, run_id, answer_payload,
        )
        run_url: Optional[str] = None
        if self._tracker is not None and run_id is not None:
            trace_id, run_url = TraceExtractor.extract()
            await self._tracker.complete_run(
                run_id, langsmith_trace_id=trace_id, langsmith_run_url=run_url,
            )
        yield self._build_event(
            seq, AgentRunEventType.RUN_COMPLETED, run_id,
            {
                "run_id": run_id.value if run_id is not None else None,
                "langsmith_run_url": run_url,
            },
        )

    # ── Stream helpers ─────────────────────────────────────────────────

    async def precheck_attachments(
        self,
        *,
        agent_id: str,
        attachments: list[dict] | None,
        request_id: str,
        viewer_user_id: str | None,
        viewer_department_ids: list[str] | None,
        llm_model_id_override: str | None = None,
    ) -> None:
        """첨부 사전 검사 — chat-image-attachment Design §4.3 / D-05.

        실행(RUN_STARTED) 전에 호출자가 부른다. 엑셀 개수(excel-multi-source-join
        Design §3.1)를 먼저 보고, 이미지가 없으면 그 뒤 검사 없이 반환.
        Raises:
            TooManyExcelsError: 엑셀 개수 상한 초과
            TooManyImagesError: 장수 상한 초과
            VisionNotSupportedError: 실효 모델 비전 미지원 / provider 미지원 / 빌더 미주입
        """
        images = self._validate_attachment_counts(attachments)
        if not images:
            return
        agent = await self._authorize_and_load(
            agent_id, request_id, viewer_user_id, viewer_department_ids,
        )
        # Analysis G-I3: 실행(_prepare_graph)과 같은 실효 모델로 판정한다.
        model_id = llm_model_id_override or agent.llm_model_id
        llm_model = await self._llm_model_repository.find_by_id(model_id, request_id)
        if llm_model is None:
            raise ValueError(
                f"에이전트에 연결된 LLM 모델을 찾을 수 없습니다: {model_id}"
            )
        builder = self._image_block_builder
        if (
            not llm_model.supports_vision
            or builder is None
            or not builder.supports(llm_model.provider)
        ):
            raise VisionNotSupportedError(llm_model.display_name)

    def _validate_attachment_counts(self, attachments: list[dict] | None) -> list[dict]:
        """엑셀·이미지 개수 상한 검사 후 이미지 첨부만 돌려준다 (Design §3.1)."""
        ExcelAttachmentPolicy.validate_count(
            ExcelAttachmentPolicy.count(attachments or []),
            max_count=self._excel_max_count,
        )
        images = _image_attachments(attachments)
        if images:
            ImageAttachmentPolicy.validate_count(
                len(images), max_count=self._image_max_count
            )
        return images

    def _attach_turn_images(
        self, messages: list, request: RunAgentRequest, llm_model: LlmModel,
    ) -> list:
        """이번 턴 user 메시지를 [text, image×N] 다중 콘텐츠로 (Design §3.3 / D-01).

        이미지가 없으면 messages 를 그대로 돌려준다 — 기존 턴은 str 유지.
        """
        images = _image_attachments(request.attachments)
        if not images or self._image_block_builder is None:
            return messages
        blocks = [
            self._image_block_builder.build_from_path(
                llm_model.provider,
                mime=img["mime"],
                path=img["file_path"],
                detail=self._image_detail,
            )
            for img in images
        ]
        self._logger.info(
            "chat image attachments composed",
            provider=llm_model.provider,
            count=len(blocks),
            names=[img.get("file_name") for img in images],
        )
        last = messages[-1]
        content = [{"type": "text", "text": request.query}, *blocks]
        composed = {**last, "content": content}
        return [*messages[:-1], composed]

    async def _authorize_and_load(
        self,
        agent_id: str,
        request_id: str,
        viewer_user_id: str | None,
        viewer_department_ids: list[str] | None,
    ) -> AgentDefinition:
        agent = await self._repository.find_by_id(agent_id, request_id)
        if agent is None:
            raise ValueError(f"에이전트를 찾을 수 없습니다: {agent_id}")

        if viewer_user_id is not None:
            ac = AccessCheckInput(
                agent_owner_id=agent.user_id,
                agent_visibility=agent.visibility,
                agent_department_id=agent.department_id,
                viewer_user_id=viewer_user_id,
                viewer_department_ids=viewer_department_ids or [],
                viewer_role="user",
            )
            if not VisibilityPolicy.can_access(ac):
                raise PermissionError("이 에이전트에 대한 실행 권한이 없습니다")
        return agent

    async def _resolve_reasoning_effort(
        self, agent: AgentDefinition, request: RunAgentRequest, request_id: str,
    ) -> str | None:
        """agent-reasoning-effort §2.2: 실행 모델 기준 최종 effort.

        덮어쓰기·저장값이 모두 없으면 모델을 조회하지 않는다(기존 경로 무변경).
        모델을 못 찾으면 None — 실패는 _prepare_graph 가 기존 메시지로 낸다.
        """
        override = request.reasoning_effort_override
        if override is None and agent.reasoning_effort is None:
            return None
        llm_model = await self._llm_model_repository.find_by_id(
            _effective_model_id(agent, request), request_id
        )
        if llm_model is None:
            return None
        return resolve_run_effort(
            override, agent.reasoning_effort, llm_model, self._logger, request_id,
        )

    async def _begin_observability(
        self,
        *,
        agent: AgentDefinition,
        request: RunAgentRequest,
        session_id: str,
        user_message_id: int | None,
        agent_id: str,
        request_id: str,
        reasoning_effort: str | None = None,
    ) -> tuple[Optional[RunId], Optional[UsageCallback], Any]:
        """RunTracker.start_run + UsageCallback 생성 + RunContext 설정."""
        if self._tracker is None:
            return None, None, None

        run_id = RunId(str(uuid.uuid4()))
        try:
            await self._tracker.start_run(
                run_id=run_id,
                conversation_id=session_id,
                user_id=request.user_id,
                agent_id=agent_id,
                # Plan FR-02: 실효 모델을 기록해야 토큰·비용이 실제로 호출된
                # 모델에 귀속된다. 원본 모델로 찍으면 스윕 집계가 통째로 틀어진다.
                agent_llm_model_id=_effective_model_id(agent, request),
                user_message_id=user_message_id,
                langgraph_thread_id=session_id,
                reasoning_effort=reasoning_effort,
            )
        except RuntimeError as e:
            # 관측성 시작 실패는 본 흐름을 막지 않는다 (degraded mode).
            self._logger.warning(
                "Observability degraded — start_run failed, continuing",
                exception=e,
                request_id=request_id,
            )
            return None, None, None

        callback = UsageCallback(
            tracker=self._tracker,
            run_id=run_id,
            user_id=request.user_id,
            agent_id=agent_id,
            logger=self._logger,
        )
        ctx_token = set_current_run_context(
            RunContext(
                run_id=run_id,
                user_id=request.user_id,
                agent_id=agent_id,
                callback=callback,
            )
        )
        return run_id, callback, ctx_token

    async def _prepare_graph(
        self,
        *,
        agent: AgentDefinition,
        request: RunAgentRequest,
        session_id: str,
        callback: Optional[UsageCallback],
        run_id: Optional[RunId],
        request_id: str,
        auth_ctx: AuthContext | None = None,
        inject_memory: bool = False,
        pii_scope: Optional[PiiRunScope] = None,
        excluded_sink: list | None = None,
        missing_sink: list | None = None,
        supplemental_grant: SupplementalGrant | None = None,
        reasoning_effort: str | None = None,
    ) -> tuple[Any, dict, dict]:
        """llm_model 로드 + messages 빌드 + compile + initial_state + graph_config.

        reasoning_effort — 호출자(stream)가 이미 실행 모델 기준으로 해석한 값.
        """
        # agent-model-benchmark D1: 모델·temperature 오버라이드 해석 단일 지점.
        # 하위 컴포넌트(컴파일러·워커·툴)는 오버라이드의 존재를 알지 못한다.
        # chat-image-attachment D-06: provider 별 이미지 블록 생성에 모델이 필요해
        # 메시지 조립보다 먼저 해석한다.
        model_id = _effective_model_id(agent, request)
        llm_model = await self._llm_model_repository.find_by_id(model_id, request_id)
        if llm_model is None:
            raise ValueError(
                f"에이전트에 연결된 LLM 모델을 찾을 수 없습니다: {model_id}"
            )

        messages, carried, carried_omitted = await self._build_turn_context(
            request.query,
            request.user_id,
            session_id,
            request.session_id is not None,
        )
        messages = self._attach_turn_images(messages, request, llm_model)
        # stock-analysis-agents DD5: 내부 호출자 opt-in 참고 자료 (None 이면 그대로)
        messages = attach_reference_context(
            messages, getattr(request, "reference_context", None)
        )

        workflow = agent.to_workflow_definition()
        workflow = await self._inject_attached_skills(workflow, agent, request_id)
        # agent-recursion-limit D1: 에이전트별 반복 한도를 단일 소스로 주입.
        # agent-token-limit D6: 토큰 예산도 같은 단일 소스에서 주입.
        sv_config = SupervisorConfig(
            max_iterations=agent.max_iterations,
            token_limit=agent.token_limit,
        )
        # agent-memory-injection §6.2 D8: 대화 실행 경로에서만, compile 직전 1회.
        # Act-1 (Analysis G1): 대화 여부는 호출자의 inject_memory opt-in 으로만
        # 판정한다 — 웹훅·백그라운드 잡도 auth_ctx 를 넘기므로 auth_ctx 유무는
        # 기준이 못 된다. _resume_graph(승인 재개)·스케줄은 이 메서드를 안 탄다.
        memory_block = await self._build_memory_block(
            agent, request, auth_ctx, request_id, inject_memory=inject_memory,
        )
        graph = await self._compiler.compile(
            workflow=workflow,
            llm_model=llm_model,
            temperature=_effective_temperature(agent, request),
            reasoning_effort=reasoning_effort,
            request_id=request_id,
            supervisor_config=sv_config,
            depth=0,
            visited={agent.id},
            tracker=self._tracker,
            callback=callback,
            run_id=run_id,
            auth_ctx=auth_ctx,
            include_user_context=agent.include_user_context,
            # wiki-agentic-navigation D2: wiki_read 목차 활성 조건 (최상위만)
            agent_id=agent.id,
            # mcp-identity-header §2.1: 대화·스케줄·웹훅(소유자 대리)·백그라운드
            # 모두 RunAgentRequest.user_id 를 채운다 — 스케줄엔 auth_ctx 가 없다.
            subject_user_id=request.user_id,
            memory_block=memory_block,
            # 해제 시에는 인자 자체를 넘기지 않는다 — 기존 compile 호출 형태 보존.
            **({"pii_scope": pii_scope} if pii_scope is not None else {}),
            # graph-rag-foundation FR-20: grant 도 같은 방식(None 이면 미전달).
            **(
                {"supplemental_grant": supplemental_grant}
                if supplemental_grant is not None else {}
            ),
            # reference-direct-answer §4.2: 내부 호출자 opt-in. False 면 미전달.
            **(
                {"direct_answer": True}
                if getattr(request, "direct_answer", False) is True else {}
            ),
            # direct-answer-grounding-policy §4.2: 판정을 끈 직답만 인자를 넘긴다.
            **(
                {"direct_answer_grounding": False}
                if getattr(request, "direct_answer", False) is True
                and getattr(request, "direct_answer_grounding", True) is False
                else {}
            ),
            # tool-access-control §0 F1: auth_ctx 있으면 그것으로, 없으면(스케줄·RAGAS)
            # request.user_id 로 판정. 조회 실패는 도구 없이 실행(Fail-Closed).
            tool_access=await self._resolve_tool_access(
                auth_ctx, request.user_id, request_id
            ),
            excluded_sink=excluded_sink,
            # sub-agent-reference-integrity §3.4: None 이면 미전달(기존 호출 형태 보존).
            **({"missing_sink": missing_sink} if missing_sink is not None else {}),
        )

        excluded_ids = {w.worker_id for w in (excluded_sink or [])}
        # 중첩 단계의 같은 worker_id 가 상위의 정상 담당을 빼지 않도록 최상위만 본다.
        excluded_ids |= {m.worker_id for m in (missing_sink or []) if m.depth == 0}
        initial_state = build_initial_state(
            messages=messages,
            config=sv_config,
            available_workers=[
                w.worker_id for w in workflow.workers if w.worker_id not in excluded_ids
            ],
            attachments=getattr(request, "attachments", None),
            # analysis-source-carryover §4 C-6: 이전 턴 원천 복원
            analysis_source=carried,
            carried_sources_omitted=carried_omitted,
        )

        graph_config = self._build_graph_config(
            agent=agent, session_id=session_id, run_id=run_id,
            user_id=request.user_id, callback=callback,
        )
        return graph, initial_state, graph_config

    async def _resolve_tool_access(
        self,
        auth_ctx: AuthContext | None,
        user_id: str | None,
        request_id: str,
    ) -> ToolAccessSet | None:
        """tool-access-control §2.2·§6.2 — 실행자 허용 도구 집합.

        - Resolver 미주입: None(필터 없음 — 기존 동작, 단위 테스트 무회귀)
        - auth_ctx 있음(채팅·웹훅·잡): for_auth_ctx — 쿼리 1회
        - auth_ctx 없음(스케줄·승인 재개·RAGAS): for_user_id
        - 조회 실패: deny_all — 권한 미확인 상태로 도구를 쓰지 않는다(Fail-Closed).
          에이전트는 도구 없이 대화형으로 계속 실행된다.
        """
        if self._tool_access_resolver is None:
            return None
        try:
            if auth_ctx is not None:
                return await self._tool_access_resolver.for_auth_ctx(
                    auth_ctx, request_id
                )
            return await self._tool_access_resolver.for_user_id(user_id, request_id)
        except Exception as e:
            self._logger.error(
                "tool access resolve failed — running without tools",
                exception=e, request_id=request_id,
            )
            return ToolAccessSet.deny_all()

    async def _build_memory_block(
        self,
        agent: AgentDefinition,
        request: RunAgentRequest,
        auth_ctx: AuthContext | None,
        request_id: str,
        *,
        inject_memory: bool = False,
    ) -> str:
        """사용자 메모리 블록 조립 — 대화 실행 경로 전용.

        Design Ref: agent-memory-injection §6.2 D7 / Act-1 (Analysis G1).
        - Plan FR-04: 호출자가 inject_memory=True 로 opt-in 한 대화 런에서만
          조립한다. 웹훅·백그라운드·스케줄·RAGAS 는 기본 False 라 조회 0회
          (fail-closed — 소유자 메모리가 외부 발송 결과에 섞이지 않는다).
        - Plan FR-09: auth_ctx 없음 또는 include_user_context=False 면
          조회 자체를 건너뛴다 (노출 범위 최소).
        - Plan FR-05: 개인∪부서 병합 — dept_ids 는 서버 조립 권한 컨텍스트에서만.
        - Plan FR-07: 조립기 밖 예외(DI·속성 오류)도 런을 죽이지 않는다 — "" 격리.
        """
        if not inject_memory or self._memory_assembler is None or auth_ctx is None:
            return ""
        if not agent.include_user_context:
            return ""
        try:
            return await self._memory_assembler.build_block(
                request.user_id, request_id,
                dept_ids=list(auth_ctx.department_ids),
            )
        except Exception as e:
            self._logger.warning(
                "memory block build failed — run continues without",
                request_id=request_id, agent_id=agent.id, exception=e,
            )
            return ""

    async def _inject_attached_skills(
        self,
        workflow: WorkflowDefinition,
        agent: AgentDefinition,
        request_id: str,
    ) -> WorkflowDefinition:
        """부착 Skill instruction을 supervisor_prompt에 병합 (Design §2.3/D3).

        agent_skill_repo 미주입(None)이거나 부착 0개면 workflow를 그대로 반환한다.
        compile 내부의 user_context_block prepend는 병합 결과 위에 최외곽으로 적용된다.
        """
        if self._agent_skill_repo is None:
            return workflow
        skills = await self._agent_skill_repo.list_attached_skills(
            agent.id, request_id
        )
        if not skills:
            return workflow
        injectables = [
            InjectableSkill(name=s.name, instruction=s.instruction, sort_order=i)
            for i, s in enumerate(skills)
        ]
        merged = SkillInjectionPolicy.merge(workflow.supervisor_prompt, injectables)
        self._logger.info(
            "skill injection applied",
            request_id=request_id, agent_id=agent.id, attached=len(skills),
        )
        return replace(workflow, supervisor_prompt=merged)

    @staticmethod
    def _build_graph_config(
        *,
        agent: AgentDefinition,
        session_id: str,
        run_id: Optional[RunId],
        user_id: str,
        callback: Optional[UsageCallback],
    ) -> dict:
        """LangGraph 실행 config — 에이전트별 LangSmith 프로젝트/네이밍.

        agent-run-langsmith-per-agent-project Design §3.2.2:
        - run_name=에이전트명, tags·metadata에 agent_name (항상 설정)
        - per-run LangChainTracer를 callbacks 선두에 주입 → 전역 os.environ 변경
          없이 run별 프로젝트 지정(동시성 race 없음). 명시적 tracer가 있으면
          langchain_core가 전역 auto-tracer를 추가하지 않아 중복도 없다.
        """
        tags = ["agent-platform", agent.id, agent.name]
        tracer = make_agent_run_tracer(agent.name, tags=tags)

        callbacks: list = []
        if tracer is not None:
            callbacks.append(tracer)
        if callback is not None:
            callbacks.append(callback)

        metadata: dict = {
            "agent_id": agent.id,
            "agent_name": agent.name,
            "conversation_id": session_id,
            "user_id": user_id,
        }
        if run_id is not None:
            metadata["run_id"] = run_id.value

        config: dict = {
            "configurable": {"thread_id": session_id},
            "run_name": agent.name,
            "tags": tags,
            "metadata": metadata,
            # agent-recursion-limit D3: 시스템 recursion_limit(기본 25 스텝)이
            # state 가드보다 먼저 터지지 않도록 반복 한도에서 파생 설정.
            "recursion_limit": IterationLimitPolicy.derive_recursion_limit(
                agent.max_iterations
            ),
        }
        if callbacks:
            config["callbacks"] = callbacks
        return config

    def _build_event(
        self,
        seq: _SeqCounter,
        event_type: AgentRunEventType,
        run_id: Optional[RunId],
        payload: dict,
    ) -> AgentRunEvent:
        return AgentRunEvent(
            seq=seq.next(),
            event_type=event_type,
            run_id=run_id.value if run_id is not None else None,
            payload=payload,
            timestamp=_utcnow(),
        )

    def _map_event(
        self,
        raw: dict,
        seq: _SeqCounter,
        run_id: Optional[RunId],
        node_names: set[str],
        state: _StreamState,
    ) -> Optional[AgentRunEvent]:
        """LangGraph astream_events(v2) dict → AgentRunEvent (또는 None=skip)."""
        ev_type = raw.get("event", "")
        name = raw.get("name", "")
        data = raw.get("data", {}) or {}

        if ev_type == "on_chain_start":
            return self._map_chain_start(name, node_names, seq, run_id, state)
        if ev_type == "on_chain_end":
            # agent-token-limit Act-1 (Analysis G-2): 서브 에이전트 그래프의 노드
            # 이벤트도 부모 스트림에 올라온다 (실측: 최상위 노드 parent_ids 1,
            # 최상위 그래프 0, 중첩 노드 3). 한도 신호는 최상위에서만 latch한다.
            nested = len(raw.get("parent_ids") or []) > 1
            return self._map_chain_end(
                name, data, node_names, seq, run_id, state, nested=nested,
            )
        if ev_type == "on_tool_start":
            return self._map_tool_start(name, raw, data, seq, run_id, state)
        if ev_type == "on_tool_end":
            return self._map_tool_end(name, raw, data, seq, run_id, state)
        if ev_type == "on_chat_model_stream":
            return self._map_chat_stream(raw, data, seq, run_id, state)
        if ev_type == "on_chat_model_end":
            return self._flush_pii_tokens(raw, seq, run_id, state)
        return None

    def _map_chain_start(
        self, name: str, node_names: set[str],
        seq: _SeqCounter, run_id: Optional[RunId], state: _StreamState,
    ) -> Optional[AgentRunEvent]:
        if name not in node_names:
            return None
        state.node_start_ts[name] = _utcnow()
        return self._build_event(
            seq, AgentRunEventType.NODE_STARTED, run_id,
            {"node_name": name, "node_type": _node_type_for(name).value},
        )

    async def resume_from_snapshot(
        self, approval, *, outcome: str, request_id: str
    ) -> str:
        """approval-gate Design §2.1 — 승인/거절 결과를 주입해 런을 이어 돌린다.

        RunResumerInterface 구현. 재개 실행이 여기 있는 이유는 compile 이
        관측성(tracker/run_id)·스킬 주입·모델 오버라이드까지 아우르기
        때문이다 — 별도 UseCase 가 복제하면 재개 런에서만 조용히 빠진다.

        재개 불가 사유(정의 변경·스키마 불일치·깨진 스냅샷)는 예외로 올리지
        않는다: 집행은 이미 끝났으므로 재개 실패가 집행을 무효로 만들면 안 된다.
        """
        agent = await self._repository.find_by_id(approval.agent_id, request_id)
        if agent is None:
            self._logger.warning(
                "resume skipped — agent not found",
                request_id=request_id, approval_id=approval.id,
            )
            return ""
        if not self._can_resume(agent, approval, request_id):
            return ""
        try:
            state = self._restore_state(approval, outcome)
        except Exception as e:
            self._logger.error(
                "resume snapshot restore failed",
                request_id=request_id, approval_id=approval.id, exception=e,
            )
            return ""
        # mcp-identity-header §7: 승인자가 아니라 원래 실행을 요청한 사용자.
        answer = await self._resume_graph(
            state, agent, request_id, subject_user_id=approval.requested_by,
            origin_run_id=approval.run_id,
        )
        await self._save_resumed_answer(approval, answer, request_id)
        self._logger.info(
            "run resumed", request_id=request_id, approval_id=approval.id,
        )
        return answer

    async def _save_resumed_answer(
        self, approval, answer: str, request_id: str
    ) -> None:
        """재개 답변을 원래 대화 세션에 저장한다.

        Check G1: 이전에는 session_id 를 "" 로 넘겨 SessionId 가 ValueError 를
        던졌고, 호출측이 그 예외를 삼켜 최종 답변이 조용히 유실됐다.
        세션·요청자 신원이 없으면(구버전 행, 웹훅 런) 저장만 건너뛰고
        답변은 반환한다 — 답변 자체를 잃는 것보다 낫다.
        """
        if not approval.session_id or not approval.requested_by:
            self._logger.warning(
                "resumed answer not persisted — missing session or requester",
                request_id=request_id, approval_id=approval.id,
                has_session=bool(approval.session_id),
                has_requester=bool(approval.requested_by),
            )
            return
        await self._save_assistant_message(
            answer, approval.requested_by, approval.session_id,
            approval.agent_id, charts=None, analysis_data=None, persist=True,
        )

    def _can_resume(self, agent, approval, request_id: str) -> bool:
        """스키마 버전 + 에이전트 정의 대조 (FR-14).

        승인 시점에도 검사하지만, 예약 집행은 그 사이에 며칠이 흐른다 —
        집행 직전에 다시 본다.
        """
        if not SnapshotSerializer.is_supported(approval.snapshot.schema_version):
            self._logger.warning(
                "resume skipped — snapshot schema mismatch",
                request_id=request_id, approval_id=approval.id,
                version=approval.snapshot.schema_version,
            )
            return False
        if getattr(agent, "updated_at", None) != approval.snapshot.agent_updated_at:
            self._logger.warning(
                "resume skipped — agent definition changed",
                request_id=request_id, approval_id=approval.id,
            )
            return False
        return True

    @staticmethod
    def _restore_state(approval, outcome: str) -> dict:
        """스냅샷 복원 + 결과 주입 + 종결 신호 초기화.

        approval_pending·next_worker 를 비우지 않으면 재진입 즉시 라우팅이
        다시 __end__ 로 빠져 런이 한 발도 못 나간다.
        """
        state = SnapshotSerializer.loads(approval.snapshot.state_json)
        messages = list(state.get("messages") or [])
        if getattr(approval, "is_edited", False):
            # approval-edit-before-approve Check G1: final_answer 는 초안을 원문
            # 그대로 싣는다 — 원본을 수정본으로 바꿔 두어야 사용자에게 원본이
            # 나가지 않는다.
            messages = _replace_worker_draft(
                messages, approval.worker_id, approval.draft
            )
        state["messages"] = messages + [
            AIMessage(
                content=outcome,
                name=clamp_llm_name(approval.worker_id or "approval"),
            )
        ]
        state["approval_pending"] = {}
        state["next_worker"] = ""
        state["finish_challenge_pending"] = False
        return state

    async def _resume_graph(
        self,
        state: dict,
        agent,
        request_id: str,
        *,
        subject_user_id: str | None = None,
        origin_run_id: str | None = None,
    ) -> str:
        """복원 상태로 그래프를 1회 실행하고 최종 답변을 돌려준다."""
        missing: list = []
        llm_model = await self._llm_model_repository.find_by_id(
            agent.llm_model_id, request_id
        )
        if llm_model is None:
            raise ValueError(f"LLM 모델 없음: {agent.llm_model_id}")
        workflow = agent.to_workflow_definition()
        workflow = await self._inject_attached_skills(workflow, agent, request_id)
        # agent-reasoning-effort §2.2: 재개는 덮어쓰기가 없다 — 저장값을 재판정
        reasoning_effort = resolve_run_effort(
            None, agent.reasoning_effort, llm_model, self._logger, request_id,
        )
        # FR-08: 재개는 새 런 scope. 스냅샷이 원본이라 재마스킹으로 충분하다.
        pii_scope = self._pii_masker.new_scope() if self._pii_masker else None
        graph = await self._compiler.compile(
            workflow=workflow,
            llm_model=llm_model,
            temperature=agent.temperature,
            reasoning_effort=reasoning_effort,
            request_id=request_id,
            # agent-token-limit D6 (Plan FR-04): 승인 재개도 같은 값.
            supervisor_config=SupervisorConfig(
                max_iterations=agent.max_iterations,
                token_limit=agent.token_limit,
            ),
            depth=0,
            visited={agent.id},
            tracker=self._tracker,
            include_user_context=agent.include_user_context,
            agent_id=agent.id,
            subject_user_id=subject_user_id,
            **({"pii_scope": pii_scope} if pii_scope is not None else {}),
            # tool-access-control §0 F1: 재개 런엔 auth_ctx 가 없다 — 원래 요청자 기준.
            tool_access=await self._resolve_tool_access(
                None, subject_user_id, request_id
            ),
            missing_sink=missing,
        )
        if missing:
            # sub-agent-reference-integrity FR-07: 재개는 compile 에 run_id 를 넘기지
            # 않는다(추적 기록이 새로 생긴다). 원래 실행 ID 는 여기서 남긴다.
            self._logger.warning(
                "sub agents excluded — resumed run",
                request_id=request_id, run_id=origin_run_id,
                ref_agent_ids=[m.ref_agent_id for m in missing],
            )
        try:
            result = await graph.ainvoke(state)
        finally:
            self._log_pii_summary(pii_scope, request_id)
        answer, _ = self._parse_result(result)
        # image-generation-tool D-03: 재개 답변에도 생성 이미지 링크 보존
        answer = append_generated_images(answer, result.get("generated_images"))
        # answer-download-link-guard §3.2 C-3: 재개 답변에도 이번 턴 파일 링크 보존
        messages = result.get("messages") or []
        answer = self._append_turn_file_links(answer, messages)
        return self._append_basis_notes(answer, messages)

    async def _persist_approval_if_pending(
        self, *, agent, state, run_id, request, request_id: str,
        session_id: str | None = None,
    ) -> str | None:
        """approval-gate Design §2.1 ④ — 게이트 신호를 ApprovalRequest 로 영속.

        신호가 없으면 아무것도 하지 않는다(게이트 미적용 런은 완전 무회귀).
        리포지토리 팩토리가 미주입이면 경고 후 건너뛴다 — 기존 호출자
        (테스트·구버전 배선)가 깨지지 않게 하는 additive 계약.

        영속 실패를 삼키지 않는 이유: 게이트는 이미 도구를 차단했으므로,
        여기서 실패하면 사용자는 "승인 대기" 를 보는데 대기함에는 아무것도
        없는 상태가 된다. 조용한 유실보다 런 실패가 낫다.
        """
        pending = state.approval_pending
        if not pending:
            return None
        if self._approval_repo_factory is None:
            self._logger.warning(
                "approval pending but repository not wired — skipped",
                request_id=request_id, agent_id=agent.id,
            )
            return None

        # chat-image-attachment Analysis G-C1 / Plan FR-09: 재개 스냅샷에는 이미지
        # 바이트를 남기지 않는다 — 재개 시 이미지가 다시 전달되지도 않는다(해당 턴만).
        payload, truncated = SnapshotSerializer.dumps_with_limit(
            _redact_state_images(
                state.final_state or {"messages": state.final_messages}
            )
        )
        if truncated:
            self._logger.warning(
                "resume snapshot truncated", request_id=request_id,
                agent_id=agent.id,
            )
        # Check G4: 게이트 설정 해석과 적재를 같은 세션·트랜잭션에서 한다
        # (한 UseCase 안에서 저장소마다 다른 세션을 쓰지 않는다 — CLAUDE.md).
        async with self._session_factory() as session:
            async with session.begin():
                gate_config = await self._resolve_gate_config(
                    session, agent.id, request_id
                )
                approval = self._build_approval(
                    agent=agent, pending=pending, snapshot_json=payload,
                    run_id=run_id, request=request, request_id=request_id,
                    gate_config=gate_config,
                )
                # Check G1: 재개 답변을 원래 대화로 되돌려 놓기 위해 세션 보존.
                approval.session_id = session_id
                repo = self._approval_repo_factory(session)
                await repo.create(approval, request_id)
        self._logger.info(
            "approval request persisted", request_id=request_id,
            approval_id=approval.id, tool_id=approval.tool_id,
        )
        return approval.id

    async def _resolve_gate_config(
        self, session, agent_id: str, request_id: str
    ) -> dict:
        """Check G4 — 해당 에이전트의 게이트 설정(카탈로그 default ∪ 에이전트 override).

        이전에는 생성자 상수를 읽었고 main.py 가 넘기지 않아 만료가 항상
        168h 였다. 리졸버는 승인 쪽 _GateConfigReader 와 같은 해석 함수를
        공유한다(MergePolicy 단일 출처). 미주입이면 생성자 값 → 도메인 기본.
        """
        resolver = getattr(self, "_approval_gate_config_resolver", None)
        if resolver is not None:
            return await resolver(session, agent_id, request_id) or {}
        return getattr(self, "_approval_gate_config", None) or {}

    def _build_approval(
        self, *, agent, pending: dict, snapshot_json: str, run_id, request,
        request_id: str, gate_config: dict | None = None,
    ):
        now = _utcnow()
        worker_id = pending.get("worker_id", "")
        gate = GateSettings.from_config(gate_config or {}, is_enforced=False)
        return ApprovalRequest(
            id=str(uuid.uuid4()),
            run_id=run_id.value if run_id is not None else "",
            agent_id=agent.id,
            requested_by=request.user_id,
            worker_id=worker_id,
            tool_id=pending.get("tool_id", ""),
            tool_args=pending.get("tool_args") or {},
            draft=pending.get("draft", ""),
            status="pending",
            idempotency_key=ApprovalPolicy.build_idempotency_key(
                run_id=run_id.value if run_id is not None else request_id,
                worker_id=worker_id or "unknown",
                tool_call_id=pending.get("tool_call_id") or request_id,
            ),
            snapshot=ResumeSnapshot(
                schema_version=SnapshotSerializer.SCHEMA_VERSION,
                agent_updated_at=agent.updated_at,
                worker_id=worker_id,
                state_json=snapshot_json,
            ),
            expires_at=ApprovalPolicy.resolve_expires_at(now, gate.expires_hours),
            request_id=request_id,
            created_at=now,
            updated_at=now,
        )

    def _map_chain_end(
        self, name: str, data: dict, node_names: set[str],
        seq: _SeqCounter, run_id: Optional[RunId], state: _StreamState,
        *, nested: bool = False,
    ) -> Optional[AgentRunEvent]:
        # 어떤 chain_end이든 messages가 있으면 final_messages 갱신 (top-level이 마지막)
        output = data.get("output")
        if isinstance(output, dict) and "messages" in output:
            state.final_messages = list(output["messages"])
        # agent-recursion-limit D7: supervisor 가드의 limit_reached 캡처 (latch).
        # agent-token-limit Act-1 (G-2): 중첩(서브 에이전트) 이벤트는 제외 — 서브
        # 한도 도달이 부모 payload에 새면 부모 답변(안내 없음)과 배지가 어긋난다.
        if not nested and isinstance(output, dict) and output.get("limit_reached"):
            state.limit_reached = True
            # agent-token-limit D10: 사유도 latch — 최초값 유지
            if not state.limit_reason:
                state.limit_reason = str(output.get("limit_reason") or "")
        # supervisor-chart-builder-node: chart_builder 노드 output의 charts 캡처.
        # truthy일 때만 갱신 → 빈 배열이 유효 charts를 덮어쓰지 않음.
        if isinstance(output, dict) and output.get("charts"):
            state.charts = list(output["charts"])
        # analysis-source-preservation: analysis_node output의 원천 데이터 캡처.
        # excel-report-pivot-sources Design §3.8: 그래프 reducer와 같은 규칙으로 병합 —
        # 노드 델타(워커별)와 top-level 최종 상태 어느 쪽이 와도 결과가 같다.
        if isinstance(output, dict) and output.get("analysis_source"):
            state.analysis_source = merge_analysis_sources(
                state.analysis_source, output["analysis_source"]
            )
        # image-generation-tool D-03: 생성 이미지 채널 캡처 (charts 동형, truthy 만).
        if isinstance(output, dict) and output.get("generated_images"):
            state.generated_images = list(output["generated_images"])
        # approval-gate Design §2.1 ④: 게이트 신호 + 재개 스냅샷 캡처.
        # truthy일 때만 갱신 — 뒤따르는 빈 델타가 유효 신호를 덮지 않는다
        # (charts 캡처와 동형). 스냅샷은 messages를 가진 최신 출력을 쓴다.
        if isinstance(output, dict) and output.get("approval_pending"):
            state.approval_pending = dict(output["approval_pending"])
        if isinstance(output, dict) and "messages" in output:
            state.final_state = dict(output)

        if name not in node_names:
            return None
        start = state.node_start_ts.pop(name, None)
        duration_ms = (
            int((_utcnow() - start).total_seconds() * 1000) if start else 0
        )
        return self._build_event(
            seq, AgentRunEventType.NODE_COMPLETED, run_id,
            {"node_name": name, "duration_ms": duration_ms},
        )

    def _map_tool_start(
        self, name: str, raw: dict, data: dict,
        seq: _SeqCounter, run_id: Optional[RunId], state: _StreamState,
    ) -> AgentRunEvent:
        tool_call_id = raw.get("run_id", "")
        state.tool_start_ts[tool_call_id] = _utcnow()
        return self._build_event(
            seq, AgentRunEventType.TOOL_STARTED, run_id,
            {
                "tool_name": name,
                "tool_call_id": tool_call_id,
                "input_preview": _truncate_json(data.get("input")),
            },
        )

    def _map_tool_end(
        self, name: str, raw: dict, data: dict,
        seq: _SeqCounter, run_id: Optional[RunId], state: _StreamState,
    ) -> AgentRunEvent:
        tool_call_id = raw.get("run_id", "")
        start = state.tool_start_ts.pop(tool_call_id, None)
        duration_ms = (
            int((_utcnow() - start).total_seconds() * 1000) if start else 0
        )
        return self._build_event(
            seq, AgentRunEventType.TOOL_COMPLETED, run_id,
            {
                "tool_name": name,
                "tool_call_id": tool_call_id,
                "output_preview": _truncate_json(data.get("output")),
                "duration_ms": duration_ms,
            },
        )

    def _maybe_supervisor_reasoning(
        self,
        raw: dict,
        seq: _SeqCounter,
        run_id: Optional[RunId],
    ) -> Optional[AgentRunEvent]:
        """supervisor on_chain_end output에 _step_output_summary가 있으면 STEP_REASONING 발행.

        agent-chat-reasoning-display Design §4.1.
        """
        if raw.get("event") != "on_chain_end":
            return None
        if raw.get("name") != _STEP_NAME_SUPERVISOR:
            return None
        output = (raw.get("data", {}) or {}).get("output")
        if not isinstance(output, dict):
            return None
        summary = output.get("_step_output_summary")
        if not summary:
            return None
        return self._build_event(
            seq, AgentRunEventType.STEP_REASONING, run_id,
            {
                "step_name": _STEP_NAME_SUPERVISOR,
                "reasoning": summary,
                "next_worker": output.get("next_worker", ""),
            },
        )

    def _map_chat_stream(
        self, raw: dict, data: dict,
        seq: _SeqCounter, run_id: Optional[RunId], state: _StreamState,
    ) -> Optional[AgentRunEvent]:
        # draft-grounding-check D-04: 근거 루프 안의 호출(판정 JSON·재작성 중간본)은
        # 채팅에 흘리지 않는다 — 최종본은 ANSWER_COMPLETED 로 표시된다.
        if INTERNAL_LLM_TAG in (raw.get("tags") or []):
            return None
        # Design Ref: run-stream-subagent-noise §2.2 — 워커·하위 에이전트 출력(도구 결과
        # JSON 등)은 본문에 흘리지 않는다. PII 보류 버퍼도 만들지 않는다(T-9).
        if not is_chat_answer_stream(raw):
            return None
        chunk_obj = data.get("chunk")
        # content가 content block 리스트로 내려올 수 있어 평탄화 문자열로 정규화.
        # (정규화하지 않으면 WS payload에 list가 실려 프론트에서 [object Object]로 표시됨)
        chunk_text = message_text(chunk_obj)
        if not chunk_text:
            return None
        metadata = raw.get("metadata", {}) or {}
        node_name = metadata.get("langgraph_node", "") or "unknown"
        if state.pii_restorer is not None:
            # pii-masking-integration §4.5: placeholder 접두는 보류했다가 원복한다.
            # 병렬 워커 토큰이 섞이므로 LLM 호출(run_id) 단위로 나눈다.
            key = str(raw.get("run_id", ""))
            state.pii_token_nodes[key] = node_name
            chunk_text = state.pii_restorer.feed(key, chunk_text)
            if not chunk_text:
                return None
        return self._token_event(chunk_text, node_name, seq, run_id)

    def _token_event(
        self, chunk_text: str, node_name: str,
        seq: _SeqCounter, run_id: Optional[RunId],
    ) -> AgentRunEvent:
        return self._build_event(
            seq, AgentRunEventType.TOKEN, run_id,
            {"chunk": chunk_text, "node_name": node_name},
        )

    def _flush_pii_tokens(
        self, raw: dict, seq: _SeqCounter,
        run_id: Optional[RunId], state: _StreamState,
    ) -> Optional[AgentRunEvent]:
        """LLM 호출이 끝나면 보류 중인 꼬리를 TOKEN 1건으로 내보낸다 (FR-09)."""
        if state.pii_restorer is None:
            return None
        key = str(raw.get("run_id", ""))
        tail = state.pii_restorer.flush(key)
        node_name = state.pii_token_nodes.pop(key, "unknown")
        if not tail:
            return None
        return self._token_event(tail, node_name, seq, run_id)

    # ── analysis-data-continuity (스냅샷 수집·재주입) ────────────────────

    def _collect_snapshot(
        self, request: RunAgentRequest, final_messages: list,
        analysis_source: list | None = None,
    ) -> Optional[dict]:
        """턴의 분석 원천 데이터 수집 → 스냅샷 (Design §3.3).

        analysis-source-preservation: 엑셀 파싱 원천(analysis_source)을
        raw_source 항목으로 병합 (직렬화·샘플링은 policy가 전담).
        미주입/수집 실패 시 None — 본 답변 흐름을 막지 않는다 (graceful).
        """
        if self._snapshot_policy is None:
            return None
        try:
            items = self._snapshot_items(request, final_messages)
            for src in analysis_source or []:
                body = self._snapshot_policy.render_raw_source(
                    src.get("excel") or {}
                )
                if body:
                    items.append({
                        "origin": src.get("origin", ""),
                        "kind": "raw_source",
                        "content": body,
                    })
            snapshot = self._snapshot_policy.build_snapshot(request.query, items)
            # analysis-source-carryover §4 C-4: 다음 턴 복원용 구조 원천
            return self._attach_carried_sources(snapshot, list(analysis_source or []))
        except Exception as e:
            self._logger.error("analysis snapshot collect failed", exception=e)
            return None

    def _snapshot_items(
        self, request: RunAgentRequest, final_messages: list,
    ) -> list[dict]:
        """search: 검색결과 전부(재주입분 제외) / excel: 엑셀 첨부 턴의 워커 산출."""
        policy = self._snapshot_policy
        items = [
            {"origin": getattr(m, "name", ""), "kind": "search",
             "content": message_text(m)}
            for m in final_messages
            if is_search_result(m)
            and not policy.is_reinjected(message_text(m))
        ]
        if _has_excel_attachment(getattr(request, "attachments", None)):
            items += [
                {"origin": getattr(m, "name", ""), "kind": "excel",
                 "content": message_text(m)}
                for m in final_messages
                if is_worker_output(m) and not is_search_result(m)
            ]
        return items

    def _inject_snapshot_messages(
        self, existing: list[ConversationMessage], messages: list,
        carried: list[dict] | None = None,
    ) -> list:
        """최신 스냅샷을 검색결과 규약 AIMessage로 새 user 직전에 삽입 (Design §3.4).

        - 세션 전체 히스토리 스캔(select_recent) — 요약 발동과 무관 (compact 공존)
        - 재주입 메시지는 저장하지 않음 (컨텍스트 빌드 산출물)
        """
        if self._snapshot_policy is None:
            return messages
        carried_map = {src.get("origin", ""): src for src in carried or []}
        snaps = self._snapshot_policy.select_recent(existing)
        injected = []
        for pos, snap in enumerate(snaps):
            for item in snap.get("items", []):
                body = self._reinjection_item_body(
                    snap, item, carried_map, latest=pos == len(snaps) - 1,
                )
                if body is None:
                    continue
                injected.append(AIMessage(
                    # 저장된 origin 은 상한 도입 전 65자 worker_id 일 수 있다.
                    name=clamp_llm_name(item.get("origin", "")),
                    content=format_search_result(item.get("origin", ""), body),
                ))
        if not injected:
            return messages
        return [*messages[:-1], *injected, messages[-1]]

    def _reinjection_item_body(
        self, snap: dict, item: dict, carried_map: dict, *, latest: bool,
    ) -> str | None:
        """재주입 본문 — 구조로 복원된 origin 의 원천 표는 짧은 미리보기로.

        followup-reinjection-trim §3.2 C-3: 같은 origin 은 최신 스냅샷 1개만 남기고,
        미리보기 렌더가 실패하면 기존 본문을 그대로 쓴다(§6 E-1). None = 건너뜀.
        """
        policy = self._snapshot_policy
        source = carried_map.get(item.get("origin", ""))
        if item.get("kind") != policy.RAW_SOURCE_KIND or source is None:
            return policy.render_reinjection_body(snap, item)
        # Act-2 (Check G-1): 사본이 잘리지 않는 작은 원천은 그대로 — 값 질문 보존
        if not policy.carried_preview_needed(source):
            return policy.render_reinjection_body(snap, item)
        if not latest:
            return None
        preview = policy.render_carried_preview(source)
        if preview is None:
            return policy.render_reinjection_body(snap, item)
        self._logger.info(
            "reinjection trimmed", origin=item.get("origin", ""),
            original_chars=len(message_text(item)), trimmed_chars=len(preview),
        )
        return policy.render_reinjection_body(snap, {**item, "content": preview})

    # ── Conversation helpers (기존 그대로) ──────────────────────────────

    async def _build_messages(
        self,
        query: str,
        user_id: str,
        session_id: str,
        has_session: bool,
    ) -> list:
        messages, _, _ = await self._build_turn_context(
            query, user_id, session_id, has_session,
        )
        return messages

    async def _build_turn_context(
        self, query: str, user_id: str, session_id: str, has_session: bool,
    ) -> tuple[list, list[dict], dict | None]:
        """(LLM 메시지, 이전 턴 구조 원천, 원천 미보관 정보).

        analysis-source-carryover §4 C-5: 같은 세션 조회 결과로 원천도 꺼낸다.
        """
        if not has_session:
            return [{"role": "user", "content": query}], [], None
        existing = await self._message_repo.find_by_session(
            UserId(user_id), SessionId(session_id)
        )
        # prompt-guard Design §4.5 (OQ2): 차단 턴(공격문 + 안내문)은 LLM 컨텍스트에
        # 재주입하지 않는다. 저장·turn_index 는 _save_*_message 가 원본 조회로 계산한다.
        existing = BlockedTurnPolicy.exclude_blocked_turns(existing)
        # followup-reinjection-trim §3.2 C-1: 원천을 먼저 꺼내 재주입 축소에 쓴다
        sources, omitted = self._carried_sources(existing)
        messages = await self._conversation_messages(
            existing, query, user_id, session_id, carried=sources,
        )
        return messages, sources, omitted

    def _carried_sources(
        self, existing: list[ConversationMessage],
    ) -> tuple[list[dict], dict | None]:
        """최근 스냅샷의 구조 원천 (정책 미주입·실패 시 없음, §6 E-2·E-3)."""
        if self._snapshot_policy is None or not existing:
            return [], None
        try:
            sources, omitted = self._snapshot_policy.latest_sources(existing)
            raw = (self._snapshot_policy.latest_snapshot(existing) or {}).get("sources")
            dropped = len(raw) - len(sources) if isinstance(raw, list) else 0
            if dropped > 0:
                # Act-1 G-2 (§6 E-2): 손상 항목 수만 남긴다(원천 값 금지)
                self._logger.warning(
                    "carried sources dropped", dropped=dropped, restored=len(sources),
                )
            return sources, omitted
        except Exception as e:
            self._logger.warning("carried sources restore failed", exception=e)
            return [], None

    def _attach_carried_sources(
        self, snapshot: dict | None, sources: list,
    ) -> dict | None:
        """구조 원천을 스냅샷에 붙이고, 상한 초과면 셀 수를 로그로 남긴다."""
        attached = self._snapshot_policy.attach_sources(snapshot, sources)
        omitted = (attached or {}).get("sources_omitted")
        if omitted:
            # Act-1 G-1 (§6 E-1): 다음 턴에 원천을 이어받지 못한 이유를 남긴다
            self._logger.info("analysis sources omitted", cells=omitted.get("cells"))
        return attached

    async def _conversation_messages(
        self, existing: list[ConversationMessage], query: str,
        user_id: str, session_id: str, carried: list[dict] | None = None,
    ) -> list:
        if not existing:
            return [{"role": "user", "content": query}]

        if self._policy.needs_summarization(existing):
            messages = await self._build_summarized_context(
                existing, query, user_id, session_id
            )
        else:
            messages = [
                {"role": msg.role.value, "content": message_text(msg)}
                for msg in sorted(existing, key=lambda m: m.turn_index.value)
            ]
            messages.append({"role": "user", "content": query})
        return self._inject_snapshot_messages(existing, messages, carried)

    async def _build_summarized_context(
        self,
        existing: list[ConversationMessage],
        query: str,
        user_id: str,
        session_id: str,
    ) -> list[dict]:
        to_summarize = self._policy.get_turns_to_summarize(existing)
        start_turn, end_turn = self._policy.get_summary_range(existing)

        summary_text = await self._summarizer.summarize(to_summarize, session_id)

        summary = ConversationSummary(
            id=None,
            user_id=UserId(user_id),
            session_id=SessionId(session_id),
            agent_id=existing[0].agent_id,
            summary_content=summary_text,
            start_turn=start_turn,
            end_turn=end_turn,
            created_at=datetime.now(timezone.utc),
        )
        await self._summary_repo.save(summary)

        recent = self._policy.get_recent_turns(existing)
        messages: list[dict] = [
            {"role": "system", "content": f"[이전 대화 요약]\n{summary_text}"}
        ]
        for msg in sorted(recent, key=lambda m: m.turn_index.value):
            messages.append({"role": msg.role.value, "content": message_text(msg)})
        messages.append({"role": "user", "content": query})
        return messages

    async def _save_user_message(
        self,
        query: str,
        user_id: str,
        session_id: str,
        agent_id: str,
        *,
        persist: bool = True,
    ) -> int | None:
        """user message 저장 후 message_id 반환 (Design §5-2).

        agent-model-benchmark D2: persist=False면 저장을 건너뛰고 None을 돌려준다.
        ai_run.user_message_id는 nullable(V021)이라 관측은 그대로 이어진다.

        AGENT-OBS-001 fix: session_factory가 주입되었으면 별도 세션에서 즉시 commit한다.
        - Tracker가 ai_run INSERT 시 FK 체크하는 conversation_message.id row 락이 즉시 풀려야
          Lock wait timeout (Error 1205)을 피할 수 있다.
        - 의미적으로도 user 질문은 어시스턴트 실패와 무관하게 영속화되는 것이 자연스럽다.
        - session_factory가 없으면(테스트/기존 호출 경로) 메인 세션 사용 (legacy fallback).
        """
        if not persist:
            return None

        def _build(turn: int) -> ConversationMessage:
            return ConversationMessage(
                id=None,
                user_id=UserId(user_id),
                session_id=SessionId(session_id),
                agent_id=AgentId(agent_id),
                role=MessageRole.USER,
                content=query,
                turn_index=TurnIndex(turn),
                created_at=datetime.now(timezone.utc),
            )

        # Design Ref: agent-run-turn-index-fix §6.1 D2 — 저장·turn 계산은 공용 헬퍼.
        saved = await self._persist_message(user_id, session_id, _build)
        return saved.id.value if saved is not None and saved.id is not None else None

    async def _persist_message(
        self,
        user_id: str,
        session_id: str,
        build: Callable[[int], ConversationMessage],
    ) -> ConversationMessage | None:
        """대화 메시지 저장 — turn_index 계산과 세션 경로를 한 곳에.

        Design Ref: agent-run-turn-index-fix §6.1 D1.
        - Plan FR-01/FR-02: session_factory 주입 시 별도 세션에서 **최신 commit 기준**
          len+1 을 계산하고 즉시 commit 한다. user 저장(AGENT-OBS-001)만 이 경로를
          타고 assistant 는 요청 세션(REPEATABLE READ 스냅샷)으로 계산하던 결함 —
          방금 commit 된 user 행이 안 보여 같은 turn 이 저장됐다 — 를 양쪽이 같은
          헬퍼를 타게 해 제거한다. 불변식: user turn=N → assistant turn=N+1
          (일반 채팅 _persist_messages 와 같은 규칙).
        - Plan FR-04: session_factory 미주입은 테스트 전용 legacy 경로 — 요청
          세션(self._message_repo) 으로 같은 계산. 운영 DI(main.py)는 항상 주입한다.
        - Plan FR-08: 저장 실패는 그대로 전파한다 (session.begin() 롤백).
        """
        uid, sid = UserId(user_id), SessionId(session_id)
        if self._session_factory is not None:
            async with self._session_factory() as session:
                async with session.begin():
                    repo = SQLAlchemyConversationMessageRepository(session)
                    turn = len(await repo.find_by_session(uid, sid)) + 1
                    return await repo.save(build(turn))
        turn = len(await self._message_repo.find_by_session(uid, sid)) + 1
        return await self._message_repo.save(build(turn))

    async def _save_assistant_message(
        self,
        answer: str,
        user_id: str,
        session_id: str,
        agent_id: str,
        *,
        charts: Optional[list[dict]] = None,
        analysis_data: Optional[dict] = None,
        persist: bool = True,
    ) -> int | None:
        """assistant message 저장 (user message 이후 turn_index 자동 계산).

        반환: 저장된 메시지 id — ANSWER_COMPLETED 의 `assistant_message_id`
        (agent-run-feedback-wiring §4.3). persist=False 또는 id 미발급이면 None.
        agent-model-benchmark D2: persist=False면 건너뛴다 (강등 경로도 동시 적용).
        chat-chart-persistence: charts는 표시 전용 메타 — LLM 컨텍스트(_build_messages)
        에는 재투입하지 않는다 (Design D7).
        analysis-data-continuity: analysis_data는 다음 턴 컨텍스트에 재주입되는
        데이터 스냅샷 (요약 입력에는 미포함).
        """
        if not persist:
            return None

        def _build(turn: int) -> ConversationMessage:
            return ConversationMessage(
                id=None,
                user_id=UserId(user_id),
                session_id=SessionId(session_id),
                agent_id=AgentId(agent_id),
                role=MessageRole.ASSISTANT,
                content=answer,
                turn_index=TurnIndex(turn),
                created_at=datetime.now(timezone.utc),
                charts=charts,
                analysis_data=analysis_data,
            )

        # Design Ref: agent-run-turn-index-fix §6.1 D3 — user 저장과 같은 별도 세션
        # 경로. 요청 세션 스냅샷으로 계산하던 기존 결함(같은 turn 저장) 제거.
        saved = await self._persist_message(user_id, session_id, _build)
        return _saved_message_id(saved)

    @staticmethod
    def _excluded_payload(state: "_StreamState") -> list[dict]:
        """tool-access-control FR-11 — ANSWER_COMPLETED 의 excluded_tools (빈 목록이면 키 생략)."""
        return [e.model_dump() for e in excluded_info(state.excluded_workers)]

    @staticmethod
    def _answer_payload(
        answer: str, tools_used: list[str], message_id: int | None, **flags,
    ) -> dict:
        """ANSWER_COMPLETED payload 의 단일 생성 지점 (agent-run-feedback-wiring D-02).

        `assistant_message_id` 는 저장했을 때만, flags 는 truthy 일 때만 싣는다
        (charts·limit_reached 선례). 헬퍼 우회는 test_answer_payload_contract 가 막는다.
        """
        payload: dict = {"answer": answer, "tools_used": tools_used}
        if message_id is not None:
            payload["assistant_message_id"] = message_id
        for key, value in flags.items():
            if value:
                payload[key] = value
        return payload

    def _maybe_extract_memory(
        self,
        *,
        agent,
        request: RunAgentRequest,
        answer: str,
        state: "_StreamState",
        run_id: RunId | None,
        inject_memory: bool,
        request_id: str,
    ) -> None:
        """대상 턴이면 메모리 후보 추출을 시작한다 (agent-run-memory-extraction §4.2).

        sync — kickoff 는 create_task 만 하고 돌아온다. 판정·인자 구성을 포함해
        어떤 예외도 런에 전파하지 않는다. __new__ 픽스처 호환을 위해 getattr.
        """
        extractor = getattr(self, "_memory_extractor", None)
        if extractor is None:
            return
        try:
            if not AgentRunMemoryExtractionPolicy.should_extract(
                inject_memory=inject_memory,
                include_user_context=bool(
                    getattr(agent, "include_user_context", True)
                ),
                persist_conversation=request.persist_conversation,
                approval_pending=bool(state.approval_pending),
                limit_reached=bool(state.limit_reached),
                answer=answer,
            ):
                return
            extractor.kickoff(
                request.user_id, request.query, answer,
                run_id.value if run_id is not None else None, request_id,
            )
        except Exception as e:
            self._logger.warning(
                "agent run memory extraction skipped by error",
                request_id=request_id, exception=e,
            )

    def _resolve_answer(self, state: "_StreamState") -> tuple[str, list[str]]:
        """런의 최종 답변 결정 — 승인 대기면 결정적 템플릿.

        Design Ref: approval-gate-run-termination §4.4 (Plan FR-03/05). 승인 대기
        런은 final_answer 를 거치지 않아 마지막 메시지가 워커 LLM 텍스트다 —
        실측에서 그 자리에 지어낸 성공 JSON 이 저장됐다. 동기 run()·웹훅·
        백그라운드 잡이 모두 stream 을 소비하므로 여기 한 곳에서 교체한다.
        """
        answer, tools_used = self._parse_result({"messages": state.final_messages})
        # image-generation-tool D-03: final_answer 가 링크를 지웠어도 본문에 결정적으로 덧붙인다.
        answer = append_generated_images(answer, state.generated_images)
        # answer-download-link-guard §3.2 C-2: 이번 턴 파일 링크 보존
        # (승인 대기면 아래에서 안내문으로 바뀌어 적용되지 않는다)
        answer = self._append_turn_file_links(answer, state.final_messages)
        pending = state.approval_pending
        if not pending:
            answer = self._append_basis_notes(answer, state.final_messages)
            return answer, tools_used
        self._logger.info(
            "run ended on approval gate",
            worker_id=pending.get("worker_id", ""), tool_id=pending.get("tool_id", ""),
        )
        notice = ApprovalPendingNoticePolicy.render(
            tool_id=pending.get("tool_id", ""),
            tool_args=pending.get("tool_args") or {},
            draft=pending.get("draft", ""),
        )
        return notice, tools_used

    def _append_basis_notes(self, answer: str, messages: list) -> str:
        """현재 값 답변에 빠진 기준일을 끝에 붙인다. 실패하면 원 답변을 돌려준다.

        Design Ref: web-search-freshness §5.4 (Plan SC-3).
        """
        try:
            fixed = append_basis_notes(answer, messages)
        except Exception as e:
            self._logger.warning("answer basis notes append failed", exception=e)
            return answer
        if fixed != answer:
            self._logger.info(
                "answer basis notes appended", count=len(collect_basis_notes(messages)),
            )
        return fixed

    def _append_turn_file_links(self, answer: str, messages: list) -> str:
        """이번 턴 워커가 만든 파일 링크 중 답변에 없는 것을 끝에 붙인다.

        answer-download-link-guard §3.2 C-1. 실패해도 원 답변을 돌려준다(§6 E-2).
        """
        try:
            # Act-1 G-1: 덧붙임과 로그가 같은 판정(missing_file_links)을 쓴다
            missing = missing_file_links(answer, turn_file_links(messages))
            fixed = append_missing_file_links(answer, missing)
        except Exception as e:
            self._logger.warning("turn file links append failed", exception=e)
            return answer
        if missing:
            self._logger.info(
                "turn file links appended", count=len(missing),
                file_ids=[link.file_id for link in missing],
            )
        return fixed

    def _parse_result(self, result: dict) -> tuple[str, list[str]]:
        messages = result.get("messages", [])
        answer = ""
        # 마지막이 사용자 메시지면 런이 답 없이 끝난 것.
        # 요청문을 답으로 돌려주지 않는다 (2026-11-30 시장 분석 섹션 24%).
        if messages and not ends_on_user_message(messages):
            answer = message_text(messages[-1])

        tools_used = list({
            getattr(m, "name", None)
            for m in messages
            if getattr(m, "name", None)
        })
        return answer, tools_used
