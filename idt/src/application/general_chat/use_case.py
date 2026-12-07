"""GeneralChatUseCase: ReAct 에이전트 + 멀티턴 대화 메모리 오케스트레이션.

ws-chat-streaming Design §4.1/§4.2 (2026-05-25):
- stream(): transport-독립 AsyncIterator[ChatEvent] 반환
- execute(): stream()을 내부 소비해 기존 GeneralChatResponse 반환 (호환성 유지)
- LangGraph create_react_agent.ainvoke → astream_events(version="v2") 전환
- 기존 테스트 호환: 헬퍼의 astream_events가 내부적으로 ainvoke를 호출하므로
  기존 ainvoke assertion(call_count/side_effect/return_value) 모두 그대로 동작.
"""
from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, AsyncIterator, Optional

if TYPE_CHECKING:  # 순환 import 방지: tracker는 런타임에 duck-typed
    from src.application.agent_run.tracker import RunTracker

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain.agents import create_agent
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.agent_run.auth_context import (
    reset_current_auth_context,
    set_current_auth_context,
)
from src.application.agent_run.context import (
    RunContext,
    reset_run_context,
    set_current_run_context,
)
from src.application.agent_run.prompt_rendering import (
    render_datetime_block,
    render_user_context_block,
)
from src.domain.agent_run.value_objects import RunId
from src.application.conversation.interfaces import ConversationSummarizerInterface
from src.application.general_chat.tools import REQUIRED_TOOL_IDS, ChatToolBuilder
from src.application.repositories.conversation_repository import ConversationMessageRepository
from src.application.repositories.conversation_summary_repository import (
    ConversationSummaryRepository,
)
from src.domain.agent_run.auth_context import AuthContext
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy
from src.domain.conversation.chart_caption_policy import ChartCaptionPolicy
from src.domain.conversation.entities import ConversationMessage, ConversationSummary
from src.domain.conversation.policies import SummarizationPolicy
from src.domain.conversation.value_objects import AgentId, MessageRole, SessionId, TurnIndex, UserId
from src.domain.general_chat.schemas import DocumentSource, GeneralChatRequest, GeneralChatResponse
from src.domain.general_chat.value_objects import ChatEvent, ChatEventType
from src.domain.llm.interfaces import LLMFactoryInterface
from src.domain.llm.message_content import coerce_message_text
from src.domain.llm_model.entity import LlmModel
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.application.middleware.middleware_builder import MiddlewareBuilder
from src.application.pii_masking.message_masker import PiiMessageMasker
from src.domain.pii_masking.policies import PiiRunSummaryPolicy
from src.domain.prompt_guard.interfaces import PromptGuardPort
from src.domain.prompt_guard.policies import BLOCK_NOTICE_KO, BlockedTurnPolicy
from src.domain.prompt_guard.schemas import GuardDecision, GuardTier, InputSource
from src.domain.visualization.followup_policy import (
    ChartFollowupDecision,
    ChartFollowupPolicy,
)
from src.domain.visualization.interfaces import (
    ChartBuilderInterface,
    ChartTransformerInterface,
    ChartTransformResult,
    VisualizationClassifierInterface,
)
from src.domain.visualization.policies import VisualizationRoutingPolicy
from src.domain.visualization.schemas import VizDecision
from src.infrastructure.langsmith.langsmith import make_general_chat_tracer
from src.infrastructure.persistence.repositories.conversation_repository import (
    SQLAlchemyConversationMessageRepository,
)

_SYSTEM_PROMPT = (
    "당신은 사용자의 일반 질문에 답하는 AI 어시스턴트입니다.\n"
    "이전 대화 내용이 있다면 반드시 참고하여 문맥에 맞게 답변하세요.\n"
    "필요에 따라 다음 도구를 사용하세요:\n"
    "- tavily_search: 최신 웹 정보 검색\n"
    "- internal_document_search: 내부 문서(금융/정책 등) 검색\n"
    "- MCP 도구: 등록된 외부 서비스 연동\n"
    "이전 턴에 [생성된 차트: ...] 표기가 있으면 그 차트를 참조하는 "
    "후속 요청을 문맥으로 이해하세요.\n"
    "[이전 분석 데이터] 블록이 있으면 후속 분석/차트 요청에 그 데이터를 "
    "재사용하고, 범위를 벗어난 요청이면 도구로 새 데이터를 수집하세요.\n"
    "항상 한국어로 답변하세요."
)

# analysis-data-continuity D7: General Chat 스냅샷 수집 제외 도구 기본값.
# 웹 검색 스니펫은 데이터성이 낮아 캡처하지 않는다.
_DEFAULT_SNAPSHOT_EXCLUDED_TOOLS = frozenset({"tavily_search"})

# chart-context-continuity §3.7: 변환 성공 + message 누락 시 기본 확인 답변
_CHART_EDIT_DEFAULT_ANSWER = "요청하신 차트 수정을 적용했습니다."

_CHAT_FAILED_CODE = "CHAT_EXEC_FAILED"
_STEP_NAME_CHAT_AGENT = "chat_agent"  # agent-chat-reasoning-display §10.1

# retrieval-observability D3: ai_run.agent_id sentinel (FK 없음 — V021 확인).
GENERAL_CHAT_AGENT_ID = "general-chat"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class _SeqCounter:
    def __init__(self) -> None:
        self._n = 0

    def next(self) -> int:
        self._n += 1
        return self._n


@dataclass
class _ChatStreamState:
    tool_start_ts: dict[str, datetime] = field(default_factory=dict)
    final_messages: list = field(default_factory=list)
    # pii-masking-integration §4.5 (FR-09): 토큰·추론 텍스트 원복기. None 이면 해제.
    pii_restorer: Any = None
    # FR-13 (Check G-2): 런 요약 로그용 scope. ai_run 스텝 대신 로그로 남긴다.
    pii_scope: Any = None


class GeneralChatUseCase:
    """LangGraph ReAct 에이전트 기반 범용 채팅 UseCase.

    의존성 (CONV-001 재사용):
    - ConversationMessageRepository: 대화 저장/조회
    - ConversationSummaryRepository: 요약 저장
    - ConversationSummarizerInterface: 오래된 턴 요약
    - SummarizationPolicy: 요약 정책 판단
    """

    # pii-masking-integration: 클래스 기본값 — __new__ 픽스처가 깨지지 않도록.
    _pii_masker: PiiMessageMasker | None = None

    def __init__(
        self,
        chat_tool_builder: ChatToolBuilder,
        message_repo: ConversationMessageRepository,
        summary_repo: ConversationSummaryRepository,
        summarizer: ConversationSummarizerInterface,
        summarization_policy: SummarizationPolicy,
        logger: LoggerInterface,
        llm_factory: LLMFactoryInterface,
        llm_model: LlmModel,
        max_iterations: int = 10,
        viz_policy: VisualizationRoutingPolicy | None = None,
        viz_classifier: VisualizationClassifierInterface | None = None,
        chart_builder: ChartBuilderInterface | None = None,
        chart_transformer: ChartTransformerInterface | None = None,
        followup_policy: ChartFollowupPolicy | None = None,
        caption_policy: ChartCaptionPolicy | None = None,
        snapshot_policy: AnalysisSnapshotPolicy | None = None,
        snapshot_excluded_tools: frozenset[str] | None = None,
        tracker: "RunTracker | None" = None,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
        memory_assembler=None,
        memory_extractor=None,
        middleware_provider=None,
        tool_filter=None,
        *,
        agent_timezone: str | None = None,
        # prompt-guard Design §4.6: 채팅 입력 인젹션 가드. None 이면 비활성 (FR-10).
        prompt_guard: PromptGuardPort | None = None,
        # pii-masking-integration §2.1: 외부 LLM 경계 PII 마스킹. None 이면 해제(D-03).
        pii_masker: PiiMessageMasker | None = None,
        # tool-access-control Check G-01: 실행자 도구 권한. None 이면 필터 없음(기존 동작).
        # tool_id_resolver 는 도구 → 카탈로그 id (tool-recommender 와 같은 규칙).
        tool_access_resolver=None,
        tool_id_resolver=None,
    ) -> None:
        self._pii_masker = pii_masker
        self._tool_builder = chat_tool_builder
        self._tool_access_resolver = tool_access_resolver
        self._tool_id_resolver = tool_id_resolver
        self._prompt_guard = prompt_guard
        # runtime-datetime-context D3/D8: [현재 날짜] 블록 기준 타임존
        # (main.py가 settings.agent_timezone 주입). None이면 블록 생략 — 무회귀.
        self._agent_timezone = agent_timezone
        # tool-recommender module-4: 미주입(None) 시 도구 선별 비활성 —
        # 즉 이 기능이 없던 상태와 동일하게 전량 바인딩된다 (하위호환).
        self._tool_filter = tool_filter
        self._msg_repo = message_repo
        self._summary_repo = summary_repo
        self._summarizer = summarizer
        self._policy = summarization_policy
        self._logger = logger
        self._llm_factory = llm_factory
        self._llm_model = llm_model
        self._max_iterations = max_iterations
        # chart-builder: 모두 Optional → 미주입 시 차트 비활성(하위호환)
        self._viz_policy = viz_policy
        self._viz_classifier = viz_classifier
        self._chart_builder = chart_builder
        # chart-context-continuity: transformer 미주입 시 편집 분기 비활성(하위호환).
        # 캡션은 D7-rev1 핵심 동작이므로 기본 활성.
        self._chart_transformer = chart_transformer
        self._followup_policy = followup_policy or ChartFollowupPolicy()
        self._caption_policy = caption_policy or ChartCaptionPolicy()
        # analysis-data-continuity: 미주입(None) 시 스냅샷 기능 비활성 (하위호환).
        self._snapshot_policy = snapshot_policy
        self._snapshot_excluded_tools = (
            snapshot_excluded_tools or _DEFAULT_SNAPSHOT_EXCLUDED_TOOLS
        )
        # retrieval-observability: 미주입(None) 시 관측성 완전 비활성 (하위호환).
        self._tracker = tracker
        # AGENT-OBS-001 fix 미러링: 메시지는 별도 세션에서 즉시 commit해야
        # tracker의 별도 세션 attach(UPDATE ai_run.user_message_id)가
        # FK 검사에서 미커밋 메시지 row 락을 기다리다 1205로 죽지 않는다.
        # None이면 요청 세션 repo 사용 (legacy fallback — 테스트/기존 경로).
        self._session_factory = session_factory
        # agent-memory: 미주입(None) 시 메모리 주입 비활성 (하위호환).
        # MemoryContextAssembler — 실패 격리("" 반환)는 assembler 내부 책임.
        self._memory_assembler = memory_assembler
        # agent-memory-extraction: 미주입(None) 시 추출 비활성 (하위호환).
        # kickoff는 fire-and-forget — 실패 격리는 서비스 내부 책임.
        self._memory_extractor = memory_extractor
        # builtin-middleware D7: 미주입(None) 시 미들웨어 0 (하위호환).
        # General Chat은 에이전트 정의가 없어 카탈로그 빌트인 ∪ enforced 전부 적용.
        self._middleware_provider = middleware_provider

    async def _inspect_safe(
        self, request: GeneralChatRequest, request_id: str, session_id: str,
    ) -> GuardDecision:
        """prompt-guard Design §4.6 — 가드 예외는 PASS + warning (가드가 채팅을 죽이지 않는다)."""
        try:
            return await self._prompt_guard.inspect(
                request.message, source=InputSource.USER_CHAT, request_id=request_id,
                user_id=request.user_id, agent_id=None, session_id=session_id,
            )
        except Exception as e:  # noqa: BLE001
            self._logger.warning(
                "prompt_guard inspect failed — treating as PASS",
                exception=e, request_id=request_id,
            )
            return GuardDecision(
                tier=GuardTier.PASS, enforced=False, rule_ids=(), judge=None,
                judge_error="inspect_exception", input_len=len(request.message),
                input_hash12="", source=InputSource.USER_CHAT,
            )

    async def _begin_observability(
        self, request: GeneralChatRequest, session_id_str: str,
    ):
        """retrieval-observability D1~D4: ai_run open + RunContext 세팅.

        agent 경로 `_begin_observability`와 동일 계약 —
        start_run 실패 시 degraded mode (run 없이 채팅 계속).
        user_message_id는 D2 deferred attach (start 시점엔 None).
        반환: (run_id | None, callback | None, ctx_token | None)
        """
        if self._tracker is None:
            return None, None, None

        run_id = RunId(str(uuid.uuid4()))
        try:
            await self._tracker.start_run(
                run_id=run_id,
                conversation_id=session_id_str,
                user_id=request.user_id,
                agent_id=GENERAL_CHAT_AGENT_ID,
                agent_llm_model_id=self._llm_model.id,
                user_message_id=None,
                langgraph_thread_id=session_id_str,
            )
        except Exception as e:
            self._logger.warning(
                "Observability degraded — start_run failed, continuing",
                exception=e,
                session_id=session_id_str,
            )
            return None, None, None

        from src.infrastructure.llm.usage_callback import UsageCallback

        callback = UsageCallback(
            tracker=self._tracker,
            run_id=run_id,
            user_id=request.user_id,
            agent_id=GENERAL_CHAT_AGENT_ID,
            logger=self._logger,
        )
        ctx_token = set_current_run_context(
            RunContext(
                run_id=run_id,
                user_id=request.user_id,
                agent_id=GENERAL_CHAT_AGENT_ID,
                callback=callback,
            )
        )
        return run_id, callback, ctx_token

    async def _finish_observability(
        self, run_id, user_message_id: int | None,
    ) -> None:
        """D2 attach + complete_run — 전부 best-effort."""
        if self._tracker is None or run_id is None:
            return
        if isinstance(user_message_id, int):
            await self._tracker.attach_user_message(run_id, user_message_id)
        from src.infrastructure.langsmith.trace_extractor import TraceExtractor

        trace_id, run_url = TraceExtractor.extract()
        await self._tracker.complete_run(
            run_id, langsmith_trace_id=trace_id, langsmith_run_url=run_url,
        )

    async def _permitted_tools(
        self, tools: list, auth_ctx: AuthContext | None, user_id, request_id: str
    ) -> list:
        """tool-access-control Check G-01 — 실행자에게 허용된 도구만 바인딩.

        판정 규칙은 에이전트 실행과 같다(ToolAccessSet): auth_ctx 가 있으면 그것,
        없으면 user_id. 조회 실패는 도구 없이 대화(Fail-Closed). 도구 id 를 해석하지
        못하면 비관리자에게는 불허.
        """
        if self._tool_access_resolver is None or self._tool_id_resolver is None:
            return tools
        try:
            if auth_ctx is not None:
                access = await self._tool_access_resolver.for_auth_ctx(auth_ctx, request_id)
            else:
                access = await self._tool_access_resolver.for_user_id(user_id, request_id)
        except Exception as e:
            self._logger.error(
                "general chat tool access resolve failed — no tools bound",
                exception=e, request_id=request_id,
            )
            return []
        kept = [t for t in tools if access.allows(self._tool_id_resolver.resolve(t))]
        if len(kept) != len(tools):
            self._logger.info(
                "general chat tools excluded — no permission",
                request_id=request_id, excluded=len(tools) - len(kept),
            )
        return kept

    def _create_agent(
        self,
        tools: list,
        auth_ctx: AuthContext | None = None,
        memory_block: str = "",
        middlewares: list | None = None,
    ):
        """ReAct 에이전트 생성 (테스트에서 패치 가능).

        agent-user-context Design §4.4.3:
        - auth_ctx가 있으면 system prompt 앞에 사용자 컨텍스트 블록 prepend.
        - render_user_context_block은 None/anonymous면 빈 문자열 반환 (graceful).
        agent-memory 결정 ③: 메모리 블록은 사용자 정보 다음, 시스템 규칙 앞.
        runtime-datetime-context D8: 날짜 블록은 맨 앞 (날짜 → 사용자 → 메모리 → 규칙).
        """
        llm = self._llm_factory.create(self._llm_model, temperature=0)
        datetime_block = render_datetime_block(
            self._agent_timezone, logger=self._logger
        )
        prompt = (
            datetime_block + render_user_context_block(auth_ctx)
            + memory_block + _SYSTEM_PROMPT
        )
        return create_agent(
            model=llm, tools=tools, system_prompt=prompt,
            middleware=middlewares or [],
        )

    # ── Public API ──────────────────────────────────────────────────────────

    async def stream(
        self,
        request: GeneralChatRequest,
        request_id: str,
        *,
        auth_ctx: AuthContext | None = None,
    ) -> AsyncIterator[ChatEvent]:
        """transport-독립 SSE/WS용 이벤트 스트림 (Design §4.1).

        이벤트 시퀀스:
          CHAT_STARTED → (TOKEN | TOOL_STARTED | TOOL_COMPLETED)* → ANSWER_COMPLETED → CHAT_DONE
          (예외 시 ANSWER/DONE 대신 CHAT_FAILED, generator 정상 종료)
        """
        seq = _SeqCounter()
        # pipeline-langsmith-tracing FR-06: 전역 `langsmith()` 제거.
        # 프로젝트 지정은 astream_events config 의 per-run tracer 가 맡는다.
        self._logger.info(
            "GeneralChatUseCase.stream start",
            request_id=request_id, user_id=request.user_id,
            session_id=request.session_id,
        )

        session_id_str = request.session_id or str(uuid.uuid4())
        user_id = UserId(request.user_id)
        session_id = SessionId(session_id_str)

        yield self._build_event(
            seq, ChatEventType.CHAT_STARTED, session_id_str,
            {"session_id": session_id_str},
        )

        # agent-user-context Design §4.4.3: AuthContext ContextVar 세팅
        auth_token = (
            set_current_auth_context(auth_ctx) if auth_ctx is not None else None
        )
        # retrieval-observability: run 핸들 (chart-edit 분기 이후 D1에서 open)
        run_id = None
        callback = None
        ctx_token = None
        # finally 의 PII 요약이 참조하므로 try 밖에서 만든다 (Check G-2).
        state = _ChatStreamState()

        try:
            history = await self._msg_repo.find_by_session(user_id, session_id)

            # prompt-guard Design §4.6 (D5): LLM 을 쓰는 모든 분기(차트 편집 포함) 앞.
            # Plan SC: 차단 시 LLM 호출 0. 이 경로는 run 이 아직 없어 로그만 (FR-13).
            if self._prompt_guard is not None:
                decision = await self._inspect_safe(request, request_id, session_id_str)
                if decision.enforced:
                    _, assistant_message_id = await self._persist_messages(
                        user_id, session_id, request.message, BLOCK_NOTICE_KO,
                        len(history),
                    )
                    yield self._build_event(
                        seq, ChatEventType.ANSWER_COMPLETED, session_id_str,
                        {
                            "answer": BLOCK_NOTICE_KO,
                            "tools_used": [],
                            "sources": [],
                            "was_summarized": False,
                            # 정상 경로와 동일하게 빈 리스트 — execute() 가 list() 로 감싼다
                            # (module-4 실런: None 이면 REST /chat 이 500 TypeError).
                            "charts": [],
                            "assistant_message_id": assistant_message_id,
                            "guard_blocked": True,  # Design D2
                        },
                    )
                    yield self._build_event(
                        seq, ChatEventType.CHAT_DONE, session_id_str,
                        {"session_id": session_id_str},
                    )
                    return

            # prompt-guard Design §4.6 (OQ2): 차단 턴은 컨텍스트 조립에서만 제외한다.
            # 저장 turn_index 는 아래 _persist_messages(..., len(history)) 가 원본으로 계산.
            context_history = BlockedTurnPolicy.exclude_blocked_turns(history)

            # chart-context-continuity D4: 차트 편집 의도 → ReAct 우회 전용 분기.
            # 실패/미해당 시 None → 아래 일반 경로로 폴백.
            edited = await self._try_chart_edit(request.message, context_history)
            if edited is not None:
                answer, charts = edited
                _, assistant_message_id = await self._persist_messages(
                    user_id, session_id, request.message, answer, len(history),
                    charts=charts,
                )
                yield self._build_event(
                    seq, ChatEventType.ANSWER_COMPLETED, session_id_str,
                    {
                        "answer": answer,
                        "tools_used": ["chart_transformer"],
                        "sources": [],
                        "was_summarized": False,
                        "charts": charts,
                        "assistant_message_id": assistant_message_id,
                    },
                )
                yield self._build_event(
                    seq, ChatEventType.CHAT_DONE, session_id_str,
                    {"session_id": session_id_str},
                )
                return

            # retrieval-observability D1: chart-edit 이후, tool build 직전 run open.
            run_id, callback, ctx_token = await self._begin_observability(
                request, session_id_str,
            )

            if self._policy.needs_summarization(context_history):
                was_summarized = True
                context = await self._build_summarized_context(
                    context_history, request.message, user_id, session_id,
                    AgentId.super(), request_id,
                )
            else:
                was_summarized = False
                context = self._build_full_context(context_history, request.message)

            tools = await self._tool_builder.build(
                top_k=request.top_k, request_id=request_id, auth_ctx=auth_ctx,
            )
            # tool-access-control Check G-01: 권한 판정이 관련도 선별보다 먼저다.
            tools = await self._permitted_tools(
                tools, auth_ctx, request.user_id, request_id
            )
            # tool-recommender Design §4.3: 바인딩 직전 질의 기준으로 도구를 좁힌다.
            # Plan SC: 회귀 방지 — 실패 시 filter가 입력을 그대로 돌려주므로
            # 도구가 줄어들 뿐 사라지지 않는다.
            if self._tool_filter is not None:
                tools = await self._tool_filter.filter(
                    tools,
                    request.message,
                    required_ids=REQUIRED_TOOL_IDS,
                    request_id=request_id,
                )
            # agent-memory 결정 ③: 블록 조립은 agent 생성 직전 1회 (비동기).
            # agent-memory-org-scope: 소속 부서 org 메모리도 병합 (auth_ctx 기반).
            memory_block = ""
            if self._memory_assembler is not None:
                dept_ids = (
                    list(auth_ctx.department_ids) if auth_ctx is not None else None
                )
                memory_block = await self._memory_assembler.build_block(
                    request.user_id, request_id, dept_ids=dept_ids
                )
            # builtin-middleware D7: 카탈로그 빌트인 ∪ enforced 적용 (실패 격리 —
            # 조회/조립 실패 시 미들웨어 없이 채팅 계속).
            middlewares: list = []
            if self._middleware_provider is not None:
                try:
                    plan = await self._middleware_provider.prepare(
                        None, request_id
                    )
                    middlewares = plan.instantiate()
                except Exception as e:
                    self._logger.warning(
                        "Middleware prepare failed — continuing without",
                        request_id=request_id, exception=e,
                    )
            # FR-03: PII 미들웨어는 체인 맨 앞 — 재시도·폴백이 안쪽에서 돈다.
            middlewares = self._pii_middlewares(state) + middlewares
            agent = self._create_agent(
                tools, auth_ctx=auth_ctx, memory_block=memory_block,
                middlewares=middlewares,
            )

            # D4: callback 부착 시 general_chat LLM 호출도 ai_llm_call에 기록.
            stream_kwargs: dict = {"version": "v2"}
            # pipeline-langsmith-tracing §4-2(편차) — 전역 os.environ 대신
            # per-run tracer 를 callbacks 선두에 얹는다. `astream_events` 는
            # yield 를 가로지르므로 컨텍스트 매니저(scoped_tracing)를 쓸 수 없다.
            # 키가 없으면 None 이라 기존 동작과 동일하다.
            callbacks = [
                cb
                for cb in (make_general_chat_tracer(tags=["general-chat"]), callback)
                if cb is not None
            ]
            if callbacks:
                stream_kwargs["config"] = {"callbacks": callbacks}
            async for raw in agent.astream_events(
                {"messages": context}, **stream_kwargs,
            ):
                # FR-09: 호출이 끝나면 보류 꼬리를 추론 이벤트보다 먼저 내보낸다.
                flushed = self._flush_pii_token(raw, seq, session_id_str, state)
                if flushed is not None:
                    yield flushed
                mapped = self._map_event(raw, seq, session_id_str, state)
                if mapped is not None:
                    yield mapped

            answer, tools_used, sources = self._parse_agent_output(
                {"messages": state.final_messages}, tools,
            )

            # chat-chart-persistence D4: 차트 생성 → 저장 순서.
            # (저장이 먼저면 charts를 영속화할 수 없음. 빌드 실패 시 [] graceful)
            charts = await self._maybe_build_charts(
                request.message, answer, sources, tools_used, history,
            )

            # analysis-data-continuity D7: 도구 산출 데이터 스냅샷 수집.
            snapshot = self._collect_snapshot(
                request.message, state.final_messages,
            )
            user_message_id, assistant_message_id = await self._persist_messages(
                user_id, session_id, request.message, answer, len(history),
                charts=charts or None,
                analysis_data=snapshot,
            )

            # retrieval-observability D2: 메시지 commit 후 attach + complete.
            await self._finish_observability(run_id, user_message_id)

            # agent-memory-extraction 결정 ⑤: 답변 확정 후 후보 추출 킥오프.
            # sync 즉시 반환(fire-and-forget) — yield 지연 0, 실패는 서비스가 격리.
            # agent-run-memory-extraction Act-1 G-1: source_run_id 는 ai_run.id 와
            # 같은 UUID — str(RunId) 는 "RunId(value='…')" 라 조인이 깨졌다.
            if self._memory_extractor is not None:
                self._memory_extractor.kickoff(
                    request.user_id, request.message, answer,
                    run_id.value if run_id is not None else None, request_id,
                )

            yield self._build_event(
                seq, ChatEventType.ANSWER_COMPLETED, session_id_str,
                {
                    "answer": answer,
                    "tools_used": tools_used,
                    "sources": [s.model_dump() for s in sources],
                    "was_summarized": was_summarized,
                    "charts": charts,
                    "assistant_message_id": assistant_message_id,
                },
            )
            yield self._build_event(
                seq, ChatEventType.CHAT_DONE, session_id_str,
                {"session_id": session_id_str},
            )
        except asyncio.CancelledError as ce:
            self._logger.warning(
                "GeneralChatUseCase.stream cancelled", request_id=request_id,
            )
            if self._tracker is not None and run_id is not None:
                await self._tracker.fail_run(run_id, ce)
            raise
        except Exception as e:
            self._logger.error(
                "GeneralChatUseCase failed", exception=e, request_id=request_id,
            )
            if self._tracker is not None and run_id is not None:
                await self._tracker.fail_run(run_id, e)
            yield self._build_event(
                seq, ChatEventType.CHAT_FAILED, session_id_str,
                {"code": _CHAT_FAILED_CODE, "message": str(e)[:512]},
            )
        finally:
            self._log_pii_summary(state.pii_scope, request_id)
            if ctx_token is not None:
                reset_run_context(ctx_token)
            if auth_token is not None:
                reset_current_auth_context(auth_token)

    async def execute(
        self,
        request: GeneralChatRequest,
        request_id: str,
        *,
        auth_ctx: AuthContext | None = None,
    ) -> GeneralChatResponse:
        """기존 시그니처. stream()을 내부 소비해 GeneralChatResponse 조립.

        Breaking change 0 — 호출자(테스트/라우터/외부)는 코드 변경 불필요.
        auth_ctx는 키워드 전용으로 추가.
        """
        answer = ""
        tools_used: list[str] = []
        sources: list[DocumentSource] = []
        was_summarized = False
        charts: list[dict] = []
        session_id_str = request.session_id or ""
        failure_message: Optional[str] = None

        async for ev in self.stream(request, request_id, auth_ctx=auth_ctx):
            if ev.event_type == ChatEventType.CHAT_STARTED:
                session_id_str = ev.payload["session_id"]
            elif ev.event_type == ChatEventType.ANSWER_COMPLETED:
                answer = ev.payload["answer"]
                tools_used = list(ev.payload["tools_used"])
                sources = [DocumentSource(**s) for s in ev.payload["sources"]]
                was_summarized = ev.payload["was_summarized"]
                charts = list(ev.payload.get("charts", []))
            elif ev.event_type == ChatEventType.CHAT_FAILED:
                failure_message = ev.payload.get("message", "unknown")

        if failure_message is not None:
            raise RuntimeError(failure_message)

        return GeneralChatResponse(
            user_id=request.user_id,
            session_id=session_id_str,
            answer=answer,
            tools_used=tools_used,
            sources=sources,
            was_summarized=was_summarized,
            request_id=request_id,
            charts=charts,
        )

    # ── chart-context-continuity (편집 분기) ────────────────────────────────

    async def _try_chart_edit(
        self, message: str, history: list[ConversationMessage],
    ) -> tuple[str, list[dict]] | None:
        """편집 의도 + 세션 저장 차트 → 변환 결과 (answer, charts).

        미해당/실패 시 None 반환해 호출측이 일반 경로로 폴백한다 (D4).
        """
        if self._chart_transformer is None:
            return None
        recent_charts = self._find_recent_charts(history)
        if not recent_charts:
            return None  # 오분류 안전망: 저장 차트 없으면 일반 경로
        decision = self._followup_policy.decide(message)
        if decision != ChartFollowupDecision.EDIT:
            return None
        result = await self._transform_safe(message, recent_charts)
        if not result.charts:
            return None
        charts = [c.model_dump(exclude_none=True) for c in result.charts]
        return (result.message or _CHART_EDIT_DEFAULT_ANSWER, charts)

    @staticmethod
    def _find_recent_charts(
        history: list[ConversationMessage],
    ) -> list[dict] | None:
        """세션 내 최근 charts 부속 assistant 메시지의 charts (역순 첫 발견)."""
        for msg in sorted(
            history, key=lambda m: m.turn_index.value, reverse=True,
        ):
            if msg.role == MessageRole.ASSISTANT and msg.charts:
                return msg.charts
        return None

    async def _transform_safe(
        self, instruction: str, charts: list[dict],
    ) -> ChartTransformResult:
        """변환 예외 → 빈 결과 (일반 경로 폴백). _classify_safe 동형."""
        try:
            return await self._chart_transformer.transform(instruction, charts)
        except Exception as e:
            self._logger.error(
                "chart transform failed, fallback to agent", exception=e,
            )
            return ChartTransformResult(charts=[], message="")

    # ── analysis-data-continuity (스냅샷 수집·복원) ─────────────────────────

    def _collect_snapshot(
        self, question: str, final_messages: list,
    ) -> Optional[dict]:
        """도구 산출 데이터 수집 → 스냅샷 (Design §3.7).

        제외 목록 도구(웹 검색 등)는 캡처하지 않는다.
        미주입/실패 시 None — 본 답변 흐름을 막지 않는다 (graceful).
        """
        if self._snapshot_policy is None:
            return None
        try:
            items = [
                {"origin": getattr(m, "name", "") or "", "kind": "tool",
                 "content": coerce_message_text(getattr(m, "content", None))}
                for m in final_messages
                if isinstance(m, ToolMessage)
                and getattr(m, "name", "") not in self._snapshot_excluded_tools
            ]
            return self._snapshot_policy.build_snapshot(question, items)
        except Exception as e:
            self._logger.error(
                "chat analysis snapshot collect failed", exception=e,
            )
            return None

    def _snapshot_block(self, history: list[ConversationMessage]) -> str:
        """세션 최신 스냅샷 → [이전 분석 데이터] 블록 (없으면 "")."""
        if self._snapshot_policy is None:
            return ""
        return self._snapshot_policy.render_context_block(
            self._snapshot_policy.select_recent(history)
        )

    def _snapshot_context_messages(
        self, history: list[ConversationMessage],
    ) -> list:
        """스냅샷 블록 → [SystemMessage] (재주입, 비영속 — compact 공존)."""
        block = self._snapshot_block(history)
        return [SystemMessage(content=block)] if block else []

    # ── chart-builder ───────────────────────────────────────────────────────

    async def _maybe_build_charts(
        self,
        question: str,
        answer: str,
        sources: list[DocumentSource],
        tools_used: list[str],
        history: list[ConversationMessage],
    ) -> list[dict]:
        """시각화 판단 후 Chart.js config 리스트 생성 (Design §5.2).

        실패/비-visualize/미주입 시 항상 [] 반환해 본 흐름을 막지 않는다.
        """
        if self._chart_builder is None or not answer:
            return []
        policy = self._viz_policy or VisualizationRoutingPolicy()
        decision = policy.decide(question, answer)
        if decision is None:
            decision = await self._classify_safe(question, answer)
        if decision != VizDecision.VISUALIZE.value:
            return []
        # analysis-data-continuity D7: sources 없으면 스냅샷을 수치 근거로 사용.
        context = self._build_chart_context(sources) or self._snapshot_block(
            history
        )
        try:
            charts = await self._chart_builder.build(question, answer, context)
        except Exception as e:
            self._logger.error("maybe_build_charts failed", exception=e)
            return []
        return [c.model_dump(exclude_none=True) for c in charts]

    async def _classify_safe(self, question: str, answer: str) -> str:
        """애매구간 LLM 분류. 미주입/예외 시 보수적으로 'text'."""
        if self._viz_classifier is None:
            return VizDecision.TEXT.value
        try:
            return await self._viz_classifier.classify(question, answer)
        except Exception as e:
            self._logger.error("viz classify failed, fallback=text", exception=e)
            return VizDecision.TEXT.value

    def _build_chart_context(self, sources: list[DocumentSource]) -> str:
        """수치 근거 보강용 컨텍스트 (Design §5.2, D3)."""
        if not sources:
            return ""
        return "\n".join(s.content for s in sources if s.content)[:2000]

    # ── Stream helpers ─────────────────────────────────────────────────────

    def _build_event(
        self,
        seq: _SeqCounter,
        event_type: ChatEventType,
        session_id: Optional[str],
        payload: dict,
    ) -> ChatEvent:
        return ChatEvent(
            seq=seq.next(),
            event_type=event_type,
            session_id=session_id,
            payload=payload,
            timestamp=_utcnow(),
        )

    def _map_event(
        self,
        raw: dict,
        seq: _SeqCounter,
        session_id: str,
        state: _ChatStreamState,
    ) -> Optional[ChatEvent]:
        """LangGraph astream_events(v2) dict → ChatEvent (또는 None=skip)."""
        ev_type = raw.get("event", "")
        data = raw.get("data", {}) or {}

        if ev_type == "on_chain_end":
            output = data.get("output")
            if isinstance(output, dict) and "messages" in output:
                state.final_messages = list(output["messages"])
            return None  # chain_end는 UI 표시 안 함
        if ev_type == "on_chat_model_stream":
            return self._map_token(data, seq, session_id, raw=raw, state=state)
        if ev_type == "on_chat_model_end":
            # agent-chat-reasoning-display §4.1
            return self._map_model_reasoning(data, seq, session_id, state=state)
        if ev_type == "on_tool_start":
            return self._map_tool_start(raw, data, seq, session_id, state)
        if ev_type == "on_tool_end":
            return self._map_tool_end(raw, data, seq, session_id, state)
        return None

    def _map_model_reasoning(
        self, data: dict, seq: _SeqCounter, session_id: str,
        state: _ChatStreamState | None = None,
    ) -> Optional[ChatEvent]:
        """on_chat_model_end + tool_calls + content → STEP_REASONING.

        agent-chat-reasoning-display Design §4.1.
        - tool_calls가 비어 있으면 일반 응답 — 발행하지 않음 (token 스트림으로 이미 노출).
        - content가 비어 있으면 잡음 방지 — 발행하지 않음.
        """
        output = data.get("output")
        tool_calls = getattr(output, "tool_calls", None)
        if not tool_calls:
            return None
        content = getattr(output, "content", None)
        if not isinstance(content, str) or not content.strip():
            return None
        # pii-masking-integration §4.5: on_chat_model_end 는 내부 모델 원문이라
        # placeholder 가 그대로 있다 — 화면에 보내기 전에 원복한다.
        if state is not None and state.pii_restorer is not None:
            content = state.pii_restorer.restore(content)
        return self._build_event(
            seq, ChatEventType.STEP_REASONING, session_id,
            {
                "step_name": _STEP_NAME_CHAT_AGENT,
                "reasoning": content,
                "tool_calls": [
                    tc.get("name", "") for tc in tool_calls if isinstance(tc, dict)
                ],
            },
        )

    def _map_token(
        self, data: dict, seq: _SeqCounter, session_id: str,
        raw: dict | None = None, state: _ChatStreamState | None = None,
    ) -> Optional[ChatEvent]:
        chunk_obj = data.get("chunk")
        # content가 content block 리스트로 내려올 수 있어 평탄화 문자열로 정규화.
        # (정규화하지 않으면 WS payload에 list가 실려 프론트에서 [object Object]로 표시됨)
        chunk_text = coerce_message_text(getattr(chunk_obj, "content", None))
        if not chunk_text:
            return None
        if state is not None and state.pii_restorer is not None:
            # §4.5: placeholder 접두는 보류했다가 원복한다(LLM 호출 단위 버퍼).
            key = str((raw or {}).get("run_id", ""))
            chunk_text = state.pii_restorer.feed(key, chunk_text)
            if not chunk_text:
                return None
        return self._build_event(
            seq, ChatEventType.TOKEN, session_id, {"chunk": chunk_text},
        )

    def _flush_pii_token(
        self, raw: dict, seq: _SeqCounter, session_id: str, state: _ChatStreamState,
    ) -> Optional[ChatEvent]:
        """LLM 호출 종료(on_chat_model_end) 시 보류 꼬리를 TOKEN 1건으로 내보낸다."""
        if raw.get("event") != "on_chat_model_end" or state.pii_restorer is None:
            return None
        tail = state.pii_restorer.flush(str(raw.get("run_id", "")))
        if not tail:
            return None
        return self._build_event(
            seq, ChatEventType.TOKEN, session_id, {"chunk": tail},
        )

    def _log_pii_summary(self, scope: Any, request_id: str) -> None:
        """FR-13 (Check G-2) — 모드와 타입별 고유 건수만. 원문·매핑은 남기지 않는다."""
        if scope is None:
            return
        self._logger.info(
            "PII masking summary", request_id=request_id,
            summary=PiiRunSummaryPolicy.render(scope),
        )

    def _pii_middlewares(self, state: _ChatStreamState) -> list:
        """런 scope·원복기를 만들고 체인 맨 앞에 붙일 미들웨어를 돌려준다."""
        if self._pii_masker is None:
            return []
        scope = self._pii_masker.new_scope()
        state.pii_restorer = self._pii_masker.new_stream_restorer(scope)
        state.pii_scope = scope
        return [
            MiddlewareBuilder.build_pii_masking(masker=self._pii_masker, scope=scope)
        ]

    def _map_tool_start(
        self, raw: dict, data: dict,
        seq: _SeqCounter, session_id: str, state: _ChatStreamState,
    ) -> ChatEvent:
        tool_call_id = raw.get("run_id", "")
        state.tool_start_ts[tool_call_id] = _utcnow()
        return self._build_event(
            seq, ChatEventType.TOOL_STARTED, session_id,
            {
                "tool_name": raw.get("name", ""),
                "tool_call_id": tool_call_id,
                "input_preview": str(data.get("input", ""))[:1024],
            },
        )

    def _map_tool_end(
        self, raw: dict, data: dict,
        seq: _SeqCounter, session_id: str, state: _ChatStreamState,
    ) -> ChatEvent:
        tool_call_id = raw.get("run_id", "")
        start = state.tool_start_ts.pop(tool_call_id, None)
        duration_ms = (
            int((_utcnow() - start).total_seconds() * 1000) if start else 0
        )
        return self._build_event(
            seq, ChatEventType.TOOL_COMPLETED, session_id,
            {
                "tool_name": raw.get("name", ""),
                "tool_call_id": tool_call_id,
                "output_preview": str(data.get("output", ""))[:1024],
                "duration_ms": duration_ms,
            },
        )

    async def _persist_messages(
        self, user_id: UserId, session_id: SessionId,
        user_query: str, answer: str, base_turn: int,
        *, charts: list[dict] | None = None,
        analysis_data: dict | None = None,
    ) -> int | None:
        """사용자 메시지 + AI 응답 DB 저장 (기존 execute() §7과 동일 동작).

        chat-chart-persistence: charts는 assistant 메시지에만 부속 (D8).
        D7-rev1(chart-context-continuity): full config는 컨텍스트/요약에
        재투입하지 않되, 캡션 1줄은 _to_langchain_message에서 부착한다.
        analysis-data-continuity: analysis_data는 assistant 메시지에만 부속.
        retrieval-observability D2: 저장된 user 메시지 id 반환 (ai_run attach용).

        AGENT-OBS-001 fix 미러링: session_factory 주입 시 별도 세션에서 즉시
        commit — 요청 세션은 스트림 종료까지 안 닫히므로, 거기 남은 미커밋
        메시지 row는 tracker attach의 FK 검사를 50초(1205) 블록시킨다.
        """
        super_agent = AgentId.super()
        user_msg = ConversationMessage(
            id=None, user_id=user_id, session_id=session_id,
            agent_id=super_agent, role=MessageRole.USER, content=user_query,
            turn_index=TurnIndex(base_turn + 1), created_at=datetime.utcnow(),
        )
        ai_msg = ConversationMessage(
            id=None, user_id=user_id, session_id=session_id,
            agent_id=super_agent, role=MessageRole.ASSISTANT, content=answer,
            turn_index=TurnIndex(base_turn + 2), created_at=datetime.utcnow(),
            charts=charts,
            analysis_data=analysis_data,
        )
        if self._session_factory is not None:
            async with self._session_factory() as session:
                async with session.begin():
                    repo = SQLAlchemyConversationMessageRepository(session)
                    saved_user = await repo.save(user_msg)
                    saved_ai = await repo.save(ai_msg)
        else:
            # legacy fallback (session_factory 미주입 시) — 기존 동작 유지
            saved_user = await self._msg_repo.save(user_msg)
            saved_ai = await self._msg_repo.save(ai_msg)
        # agent-eval-gate 결정 ④: assistant 메시지 id도 반환 → ANSWER_COMPLETED 노출
        return (self._message_id_of(saved_user), self._message_id_of(saved_ai))

    @staticmethod
    def _message_id_of(saved) -> int | None:
        saved_id = getattr(saved, "id", None)
        return getattr(saved_id, "value", None) if saved_id is not None else None

    # ── Conversation helpers (기존 그대로) ──────────────────────────────────

    async def _build_summarized_context(
        self,
        history: list[ConversationMessage],
        new_message: str,
        user_id: UserId,
        session_id: SessionId,
        agent_id: AgentId,
        request_id: str,
    ) -> list:
        """오래된 턴 요약 → 저장 → (SystemMessage(요약) + 최근 3턴 + 새 메시지)."""
        to_summarize = self._policy.get_turns_to_summarize(history)
        start_turn, end_turn = self._policy.get_summary_range(history)

        summary_text = await self._summarizer.summarize(to_summarize, request_id)

        summary = ConversationSummary(
            id=None,
            user_id=user_id,
            session_id=session_id,
            agent_id=agent_id,
            summary_content=summary_text,
            start_turn=start_turn,
            end_turn=end_turn,
            created_at=datetime.utcnow(),
        )
        await self._summary_repo.save(summary)

        recent = self._policy.get_recent_turns(history)
        messages = [SystemMessage(content=f"[이전 대화 요약]\n{summary_text}")]
        for msg in sorted(recent, key=lambda m: m.turn_index.value):
            messages.append(self._to_langchain_message(msg))
        # analysis-data-continuity D7: 스냅샷은 전체 히스토리에서 복원 (compact 공존).
        messages.extend(self._snapshot_context_messages(history))
        messages.append(HumanMessage(content=new_message))
        return messages

    def _build_full_context(
        self,
        history: list[ConversationMessage],
        new_message: str,
    ) -> list:
        """전체 히스토리 + 새 메시지 → LangChain 메시지 목록."""
        messages = []
        for msg in sorted(history, key=lambda m: m.turn_index.value):
            messages.append(self._to_langchain_message(msg))
        # analysis-data-continuity D7: 최신 스냅샷을 새 질문 직전에 재주입.
        messages.extend(self._snapshot_context_messages(history))
        messages.append(HumanMessage(content=new_message))
        return messages

    def _to_langchain_message(self, msg: ConversationMessage):
        """저장 메시지 → LangChain 메시지.

        chart-context-continuity D7-rev1: charts 부속 assistant 메시지는
        캡션 1줄을 부착한다 (full config는 미투입). 요약 본문에는 미포함
        (summarizer 입력은 content만 사용하므로 기존과 동일).
        """
        if msg.role == MessageRole.USER:
            return HumanMessage(content=msg.content)
        content = msg.content
        if msg.charts:
            caption = self._caption_policy.build_caption(msg.charts)
            if caption:
                content = f"{content}\n\n{caption}"
        return AIMessage(content=content)

    def _parse_agent_output(
        self,
        result: dict,
        tools: list,
    ) -> tuple[str, list[str], list[DocumentSource]]:
        """에이전트 결과 파싱.

        Returns:
            (answer, tools_used, sources)
        """
        raw_messages = result.get("messages", [])

        answer = ""
        for msg in reversed(raw_messages):
            if isinstance(msg, AIMessage) and msg.content:
                answer = msg.content
                break

        tools_used = [
            msg.name
            for msg in raw_messages
            if isinstance(msg, ToolMessage) and getattr(msg, "name", None)
        ]

        sources: list[DocumentSource] = []
        for tool in tools:
            if getattr(tool, "name", None) == "internal_document_search":
                for src in getattr(tool, "collected_sources", []):
                    if isinstance(src, DocumentSource):
                        sources.append(src)
                    else:
                        sources.append(
                            DocumentSource(
                                content=src.content,
                                source=src.source,
                                chunk_id=src.chunk_id,
                                score=src.score,
                            )
                        )
                break

        return answer, tools_used, sources
