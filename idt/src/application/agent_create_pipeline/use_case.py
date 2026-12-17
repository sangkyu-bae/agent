"""AgentCreatePipelineUseCase — intent → tools → prompt → create → bind 조합.

Design Ref: §2.1/§2.2 — async generator 하나가 단계 이벤트와 최종 결과를
순서대로 yield 한다. 동기 라우터는 소진해 마지막만, SSE 라우터는 실시간 송출.

**try/except 는 bind 한 곳뿐이다** (Design §6.1/§6.2):
  - intent·tools·prompt 의 LLM 실패는 각 모듈 어댑터가 흡수해 degraded 로
    돌려주는 것이 포트 계약이므로 여기서 잡을 것이 없다.
  - 저장 실패(프롬프트 버전·에이전트)는 잡으면 안 된다 — 200 으로 위장하면
    호출자가 없는 리소스를 참조한다 (FR-08). 예외는 그대로 전파된다.
  - bind 만 흡수한다: 이미 agent_id 라는 "쓸 수 있는 결과"가 존재하므로
    백필 실패가 생성 성공을 뒤집으면 안 된다 (FR-06).
"""
import asyncio
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from src.application.tool_access.resolver import ToolAccessResolver

from src.application.agent_builder.schemas import (
    CreateAgentRequest,
    CreateAgentResponse,
    DocumentGenerationTypeRequest,
    DocumentSectionRequest,
    DocumentTemplateRequest,
    RagToolConfigRequest,
)
from src.application.agent_create_pipeline.events import (
    PipelineOutcome,
    StageEvent,
)
from src.application.prompt_composer.compose_prompt_use_case import ComposeResult
from src.domain.agent_create_pipeline.interfaces import (
    RolePlannerPort,
    SubAgentCandidateReaderPort,
    SubAgentMatcherPort,
    ToolCandidateReaderPort,
)
from src.domain.agent_create_pipeline.policies import PipelinePolicy
from src.domain.agent_create_pipeline.roles import (
    RoleDraft,
    RolePlan,
    RoleSplitMode,
    RoleSplitPolicy,
)
from src.domain.agent_create_pipeline.spec import (
    PURPOSE_SLOT_KEY,
    build_agent_create_spec,
)
from src.domain.agent_create_pipeline.stages import (
    PipelineStage,
    PipelineStop,
    StageRecord,
    StageStatus,
)
from src.domain.agent_create_pipeline.sub_agent_match import (
    ExistingSubAgentEcho,
    SubAgentMatchPolicy,
    SubAgentSuggestion,
)
from src.domain.document_generator.policies import (
    GenerationTypeRequirementPolicy,
)
from src.domain.intent.schemas import (
    IntentResult,
    IntentSpec,
    SlotAnswer,
    SlotLimits,
    Turn,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.tool_catalog.policies import ToolCategoryPolicy
from src.domain.tool_selection.schemas import SelectionResult
from src.infrastructure.langsmith.pipeline_trace import (
    PipelineTrace,
    exception_status,
)

_NEED_INPUT = "need_input"
_NOT_REACHED = "not_reached"
_STOPPED = "stopped_for_review"
"""정지로 미도달한 단계의 skip 사유 (agent-create-wizard §4.3)."""


@dataclass
class _Run:
    """요청 1건의 가변 컨텍스트 — 단계 간 산출물 전달용 (외부 비노출)."""

    user_id: str
    user_request: str
    request_id: str
    history: list[Turn]
    answers: list[SlotAnswer] | None
    round: int
    tool_ids: tuple[str, ...]
    name: str | None
    llm_model_id: str | None
    session_id: str | None
    # agent-create-wizard §2.2 — 위저드 입력 3종. 전부 no-op 기본값이므로
    # 미지정이면 기존 논스톱 실행과 동일하다 (FR-B09).
    stop: PipelineStop | None = None
    tools_confirmed: bool = False
    intent_echo: IntentResult | None = None
    # agent-kb-quick-setup FR-12 — 위저드가 만든 KB. CREATE 에서 RAG 도구 주입.
    kb_id: str | None = None
    # wizard-template-request §4.2 — 위저드 양식 카드가 확정한 템플릿.
    # CREATE 에서 CreateAgentRequest 로 그대로 전달 (검증은 기존 바인딩 경로).
    document_template: DocumentTemplateRequest | None = None
    # wizard-role-subagents §2.2 — 역할 분담 에코(R3)와 결과
    roles_decided: bool = False
    roles_echo: tuple[RoleDraft, ...] = ()
    role_plan: RolePlan | None = None
    roles_pending: bool = False
    """역할 계획을 사용자에게 확인받아야 함 → roles_proposed 로 정지."""
    # wizard-existing-subagent-recommend §2.1 — 기존 에이전트 하위 추천
    existing_echo: tuple[ExistingSubAgentEcho, ...] = ()
    sub_agent_suggestions: tuple[SubAgentSuggestion, ...] = ()
    """tools_proposed 에 싣는 추천(첫 도구 추천 호출에서만 채움)."""
    existing_sub_agents: tuple[SubAgentSuggestion, ...] = ()
    """에코를 접근 가능 목록과 대조한 서버 확정본."""
    records: list[StageRecord] = field(default_factory=list)
    intent: IntentResult | None = None
    selection: SelectionResult | None = None
    compose: ComposeResult | None = None
    agent: CreateAgentResponse | None = None
    bind_ok: bool | None = None
    # pipeline-trace-tree §11.1 — 추적 루트. 기본값은 빈 동작.
    trace: PipelineTrace = field(default_factory=PipelineTrace)


class AgentCreatePipelineUseCase:
    """단계 이벤트를 방출하는 오케스트레이터."""

    def __init__(
        self,
        intent_use_case,
        candidate_reader: ToolCandidateReaderPort,
        tool_selector,
        compose_use_case,
        create_agent_use_case,
        logger: LoggerInterface,
        spec: IntentSpec | None = None,
        limits: SlotLimits | None = None,
        tool_access_resolver: "ToolAccessResolver | None" = None,
        role_planner: RolePlannerPort | None = None,
        outline_draft_use_case=None,
        sub_agent_reader: SubAgentCandidateReaderPort | None = None,
        sub_agent_matcher: SubAgentMatcherPort | None = None,
    ) -> None:
        # wizard-existing-subagent-recommend §2.3: 둘 다 있어야 추천한다.
        # 미주입 = 기존 동작(추천 없음, 에코는 버림).
        self._sub_agent_reader = sub_agent_reader
        self._sub_agent_matcher = sub_agent_matcher
        # wizard-role-subagents §2.3: 미주입이면 분할 요청 시 degraded(분할 없이 진행)
        self._role_planner = role_planner
        self._intent = intent_use_case
        self._candidates = candidate_reader
        # tool-access-control module-3: 셀렉터 후보를 요청 사용자 허용 도구로 한정.
        # 추천과 저장(CreateAgentUseCase 검증) 기준을 맞춘다. 미주입 = 전체 후보.
        self._tool_access_resolver = tool_access_resolver
        self._selector = tool_selector
        self._compose = compose_use_case
        self._create = create_agent_use_case
        # builder-doc-type-guard Act-1(G-1): 논스톱 CREATE 에서 문서생성기가 골라지면
        # 이 초안 UseCase 로 문서 유형을 채운다. 미주입 = 기존처럼 422.
        self._outline = outline_draft_use_case
        self._logger = logger
        self._spec = spec or build_agent_create_spec()
        self._limits = limits or SlotLimits()

    async def run(
        self,
        *,
        user_id: str,
        user_request: str,
        request_id: str,
        history: Sequence[Turn] | None = None,
        answers: Sequence[SlotAnswer] | None = None,
        round_: int = 0,
        tool_ids: Sequence[str] = (),
        name: str | None = None,
        llm_model_id: str | None = None,
        session_id: str | None = None,
        stop_after: PipelineStop | None = None,
        tools_confirmed: bool = False,
        intent_echo: IntentResult | None = None,
        kb_id: str | None = None,
        document_template: DocumentTemplateRequest | None = None,
        roles_decided: bool = False,
        roles: Sequence[RoleDraft] = (),
        existing_sub_agents: Sequence[ExistingSubAgentEcho] = (),
        wizard_id: str | None = None,
    ) -> AsyncIterator[StageEvent | PipelineOutcome]:
        """파이프라인 실행 — StageEvent* 를 yield 하고 PipelineOutcome 으로 끝난다.

        agent-create-wizard §2.2 — `stop_after` 가 주어지면 해당 단계 직후
        멈추고 `tools_proposed`/`prompt_ready` 로 끝난다. 미지정이면 기존
        논스톱 실행(intent→…→bind)과 완전히 동일하다.
        `wizard_id` 는 LangSmith 묶음 용도이며 실행 결과에 영향이 없다.
        """
        ctx = _Run(
            user_id=user_id,
            user_request=user_request,
            request_id=request_id,
            history=list(history or []),
            answers=list(answers) if answers else None,
            round=PipelinePolicy.clamp_round(round_, self._limits.max_rounds),
            tool_ids=tuple(tool_ids),
            name=name,
            llm_model_id=llm_model_id,
            session_id=session_id,
            stop=stop_after,
            tools_confirmed=tools_confirmed,
            intent_echo=intent_echo,
            kb_id=kb_id,
            document_template=document_template,
            roles_decided=roles_decided,
            roles_echo=tuple(roles),
            existing_echo=tuple(existing_sub_agents),
        )
        self._logger.info(
            "pipeline start",
            request_id=request_id,
            round=ctx.round,
            stop_after=stop_after.value if stop_after else None,
        )
        ctx.trace = _open_trace(ctx, wizard_id)
        async with aclosing(self._traced(ctx)) as events:
            async for event in events:
                yield event

    async def _traced(
        self, ctx: _Run
    ) -> AsyncIterator[StageEvent | PipelineOutcome]:
        """추적 루트의 수명 관리 — 어떻게 끝나도 루트를 닫는다.

        Design Ref: pipeline-trace-tree §11.1 — 여기의 `yield` 는 추적 컨텍스트
        밖이다. 루트는 객체로만 들고 있고 부모 지정은 `_stage` 안에서만 한다.
        """
        status: str | None = None
        error: BaseException | None = None
        try:
            async with aclosing(self._execute(ctx)) as events:
                async for event in events:
                    if isinstance(event, PipelineOutcome):
                        status = event.status
                    yield event
        except BaseException as e:
            error = e
            raise
        finally:
            try:
                _close_trace(ctx, status, error)
            except Exception as e:  # 추적 정리가 원래 결과·예외를 가리지 않게
                self._logger.warning(
                    "pipeline trace close failed",
                    request_id=ctx.request_id,
                    error_type=type(e).__name__,
                )

    async def _execute(
        self, ctx: _Run
    ) -> AsyncIterator[StageEvent | PipelineOutcome]:
        """단계 진행과 정지 분기."""
        async for event in self._stage(PipelineStage.INTENT, ctx, self._run_intent):
            yield event
        halted = self._intent_halt(ctx)
        if halted is not None:
            yield halted
            return
        # 실행 단계 목록은 domain Policy 가 계산한다 — 분기가 흐름 코드에
        # 흩어지면 후속 R1 수렴에서 재사용할 수 없다 (Design Option C).
        runners = {
            PipelineStage.TOOLS: self._run_tools,
            PipelineStage.ROLES: self._run_roles,
            PipelineStage.PROMPT: self._run_prompt,
            PipelineStage.CREATE: self._run_create,
            PipelineStage.BIND: self._run_bind,
        }
        for stage in PipelinePolicy.stages_to_run(ctx.stop):
            async for event in self._stage(stage, ctx, runners[stage]):
                yield event
            if ctx.roles_pending:  # wizard-role-subagents §2.2 — 사용자 확인 대기
                yield self._roles_outcome(ctx)
                return
            if PipelinePolicy.decide_after_stage(stage, ctx.stop) == "stop":
                yield self._stopped_outcome(ctx)
                return
        yield self._created_outcome(ctx)

    def _intent_halt(self, ctx: _Run) -> PipelineOutcome | None:
        """의도 단계 직후 멈춰야 하면 그 결과, 아니면 None."""
        assert ctx.intent is not None  # _run_intent 가 항상 채운다
        # 사용자 A안: 위저드는 의도 판정 실패(LLM 장애)에서 멈춘다. 재사용 의도는
        # 판정을 하지 않았으므로 기록이 OK 다 — 기록 기준으로 판단한다.
        intent_degraded = any(
            r.stage is PipelineStage.INTENT and r.status is StageStatus.DEGRADED
            for r in ctx.records
        )
        if PipelinePolicy.halts_on_intent_failure(
            degraded=intent_degraded, stop=ctx.stop
        ):
            return self._intent_failed_outcome(ctx)
        # 되묻기가 정지 지점보다 우선한다 — 물을 것이 남았는데 도구를
        # 추천하면 근거 없는 추천이 된다.
        # prompt-depth G-01 — round/max_rounds 를 넘겨야 "required 는 찼지만
        # optional 축이 남은" 상태에서 한 번 더 물을 수 있다. 상한은 IntentConfig
        # 단일 출처(FR-17)를 그대로 쓴다.
        decision = PipelinePolicy.decide_after_intent(
            ctx.intent, round_=ctx.round, max_rounds=self._limits.max_rounds
        )
        if decision == "ask":
            return self._need_input_outcome(ctx)
        return None

    # ── 단계 공통 실행기 ────────────────────────────────────────────────────

    async def _stage(
        self,
        stage: PipelineStage,
        ctx: _Run,
        stage_fn: Callable[[_Run], Awaitable[StageRecord]],
    ) -> AsyncIterator[StageEvent]:
        """started 이벤트 → 실행 → elapsed 채워 completed 이벤트."""
        yield StageEvent("stage_started", StageRecord(stage, StageStatus.OK))
        start = time.monotonic()
        # Design Ref: pipeline-trace-tree §11.1 — 이 한 곳이 모든 단계를 덮는다
        # (`_execute()` 가 INTENT 와 runners 루프 양쪽에서 `_stage` 를 쓴다).
        # `with` 는 `await` 만 감싼다. 위아래 `yield` 를 가로지르면
        # contextvar 가 소비자 컨텍스트로 샌다.
        with ctx.trace.stage(stage.value) as span:
            record = await stage_fn(ctx)
            record = replace(
                record, elapsed_ms=int((time.monotonic() - start) * 1000)
            )
            span.finish(
                status=record.status.value,
                reason=record.reason,
                elapsed_ms=record.elapsed_ms,
            )
        ctx.records.append(record)
        yield StageEvent("stage_completed", record)

    # ── 단계별 실행 ─────────────────────────────────────────────────────────

    async def _run_intent(self, ctx: _Run) -> StageRecord:
        # agent-create-wizard D2 — 확정된 의도를 에코백받았으면 LLM 을 다시
        # 돌리지 않는다. 재판정하면 사용자가 도구를 고른 근거였던 의도와
        # 프롬프트 생성에 쓰인 의도가 달라질 수 있다. 신뢰 경계(spec 검증·
        # 계산 필드 재계산)는 Policy 가 처리한다.
        reused = PipelinePolicy.reuse_intent(ctx.intent_echo, self._spec)
        if reused is not None:
            ctx.intent = reused
            return StageRecord(
                PipelineStage.INTENT, StageStatus.OK, "확정된 의도 재사용"
            )
        result = await self._intent.execute(
            message=ctx.user_request,
            spec=self._spec,
            history=ctx.history or None,
            answers=ctx.answers,
            round_=ctx.round,
            request_id=ctx.request_id,
        )
        ctx.intent = result
        if result.degraded:
            return StageRecord(
                PipelineStage.INTENT,
                StageStatus.DEGRADED,
                result.reason or "의도 판정 실패 — 의도 없이 진행",
            )
        return StageRecord(PipelineStage.INTENT, StageStatus.OK)

    async def _run_tools(self, ctx: _Run) -> StageRecord:
        # agent-create-wizard D1 — 사용자가 확정한 목록은 셀렉터를 태우지
        # 않는다. required_ids 로 넘기면 final = 추천 ∪ 확정 이 되어 사용자가
        # 제거한 도구가 되살아난다 (포트 계약상 required 는 항상 보존되므로).
        if ctx.tools_confirmed:
            selection = PipelinePolicy.confirmed_selection(ctx.tool_ids)
            ctx.selection = selection
            return StageRecord(
                PipelineStage.TOOLS, StageStatus.OK, selection.reason
            )
        # wizard-existing-subagent-recommend §2.1: 기존 에이전트 매칭은 셀렉터와
        # 병렬로 돈다. 매칭 결과는 TOOLS 단계 상태에 영향을 주지 않는다.
        selection, suggestions = await asyncio.gather(
            self._select_tools(ctx), self._match_sub_agents(ctx)
        )
        ctx.selection = selection
        ctx.sub_agent_suggestions = suggestions
        if selection.fallback:
            return StageRecord(
                PipelineStage.TOOLS,
                StageStatus.DEGRADED,
                selection.reason or "도구 추천 실패 — 지정 도구만 사용",
            )
        return StageRecord(PipelineStage.TOOLS, StageStatus.OK)

    async def _select_tools(self, ctx: _Run) -> SelectionResult:
        candidates = await self._allowed_candidates(
            await self._candidates.list_active(), ctx
        )
        if not candidates:
            # 후보 0건이면 LLM 호출 없이 강하한다 (Design §6.1)
            return PipelinePolicy.empty_candidate_selection(ctx.tool_ids)
        return await self._selector.select(
            PipelinePolicy.build_selector_query(ctx.user_request, ctx.intent),
            candidates,
            required_ids=ctx.tool_ids,
            request_id=ctx.request_id,
        )

    # ── 기존 에이전트 하위 추천 (wizard-existing-subagent-recommend) ──────

    async def _match_sub_agents(self, ctx: _Run) -> tuple[SubAgentSuggestion, ...]:
        """첫 도구 추천 호출에서만 매칭한다. 실패는 추천 없음(§6)."""
        if self._sub_agent_matcher is None or not SubAgentMatchPolicy.should_match(
            ctx.stop, ctx.tools_confirmed
        ):
            return ()
        candidates = SubAgentMatchPolicy.prepare_candidates(
            await self._accessible_sub_agents(ctx)
        )
        if not candidates:
            return ()
        try:
            result = await self._sub_agent_matcher.match(
                user_request=ctx.user_request,
                candidates=candidates,
                request_id=ctx.request_id,
            )
        except Exception as e:  # 포트 계약 위반 방어 — 추천만 포기한다
            self._logger.warning(
                "sub-agent match failed — no suggestions",
                request_id=ctx.request_id, exception=e,
            )
            return ()
        book = SubAgentMatchPolicy.alias_book(candidates)
        return SubAgentMatchPolicy.resolve(result, book)

    async def _accessible_sub_agents(self, ctx: _Run):
        if self._sub_agent_reader is None:
            return ()
        try:
            return await self._sub_agent_reader.list_for_user(
                user_id=ctx.user_id, request_id=ctx.request_id
            )
        except Exception as e:  # 포트 계약 위반 방어 — 빈 후보로 강하
            self._logger.warning(
                "sub-agent candidate lookup failed — empty",
                request_id=ctx.request_id, exception=e,
            )
            return ()

    async def _confirm_existing(self, ctx: _Run) -> None:
        """에코를 접근 가능 목록과 대조한다 — 접근 불가 id 는 조용히 버린다(§6)."""
        if not ctx.existing_echo:
            return
        accessible = await self._accessible_sub_agents(ctx)
        ctx.existing_sub_agents = SubAgentMatchPolicy.confirm_echo(
            ctx.existing_echo, accessible
        )
        kept = {s.agent_id for s in ctx.existing_sub_agents}
        dropped = [e.agent_id for e in ctx.existing_echo if e.agent_id not in kept]
        if dropped:
            self._logger.info(
                "existing sub-agents dropped",
                request_id=ctx.request_id, dropped_ids=dropped,
            )

    # ── ROLES (wizard-role-subagents §2.2) ──────────────────────────────

    async def _run_roles(self, ctx: _Run) -> StageRecord:
        # 논스톱 실행은 PipelinePolicy.stages_to_run 이 이 단계를 빼므로 오지 않는다.
        assert ctx.selection is not None
        tools = PipelinePolicy.resolve_tool_ids(ctx.selection)
        # Design Ref: wizard-tool-dependencies §3.1 (Plan FR-08, SC-6) — 카탈로그
        # 분류가 action 인 도구(결과물·변환)는 담당에 주지 않고 부모에 둔다.
        candidates = await self._candidates.list_active()
        parent_only = frozenset(
            c.tool_id for c in candidates if c.category == ToolCategoryPolicy.ACTION
        )
        # wizard-existing-subagent-recommend FR-07: 기존 에이전트 몫만큼
        # 새 담당 상한이 준다.
        await self._confirm_existing(ctx)
        budget = SubAgentMatchPolicy.role_budget(len(ctx.existing_sub_agents))
        if ctx.roles_decided:
            return self._apply_confirmed_roles(ctx, tools, parent_only, budget)
        mode = RoleSplitPolicy.decide(ctx.user_request, tools, parent_only)
        if mode is RoleSplitMode.SKIP:
            return _roles_record(StageStatus.SKIPPED, "역할 분담 요청 없음")
        if budget < 2:
            return _roles_record(
                StageStatus.SKIPPED, "기존 에이전트로 하위 상한에 가까워 새 담당 없음"
            )
        return await self._plan_roles(
            ctx, mode, tools, candidates, parent_only, budget
        )

    def _apply_confirmed_roles(
        self, ctx: _Run, tools, parent_only: frozenset[str], budget: int
    ) -> StageRecord:
        """R3 에코 — LLM 없이 재검증만 한다(D10). 빈 목록 = 나누지 않기."""
        mode = RoleSplitPolicy.decide(ctx.user_request, tools, parent_only)
        if mode is RoleSplitMode.SKIP:
            mode = RoleSplitMode.EXPLICIT
        plan = RoleSplitPolicy.validate(
            mode, ctx.roles_echo, tools, parent_only, max_roles=budget
        )
        if plan is None:
            return _roles_record(StageStatus.SKIPPED, "나누지 않기")
        ctx.role_plan = plan
        return _roles_record(StageStatus.OK, f"확정 담당 {len(plan.roles)}개")

    async def _plan_roles(
        self,
        ctx: _Run,
        mode: RoleSplitMode,
        tools,
        all_candidates,
        parent_only: frozenset[str],
        budget: int,
    ) -> StageRecord:
        if self._role_planner is None:
            return _roles_record(
                StageStatus.DEGRADED, "역할 계획기 미구성 — 나누지 않고 진행"
            )
        assignable = set(RoleSplitPolicy.assignable_tools(tools, parent_only))
        candidates = tuple(c for c in all_candidates if c.tool_id in assignable)
        # covered 는 있을 때만 — 기존 계획기 구현(인자 없는 대역 포함)과 호환
        covered = _covered(ctx.existing_sub_agents)
        result = await self._role_planner.plan(
            user_request=ctx.user_request, mode=mode,
            candidates=candidates, request_id=ctx.request_id,
            **({"covered": covered} if covered else {}),
        )
        if result.degraded:
            reason = result.reason or "역할 계획 실패"
            return _roles_record(StageStatus.DEGRADED, f"{reason} — 나누지 않고 진행")
        plan = RoleSplitPolicy.validate(
            mode, result.drafts, tools, parent_only, max_roles=budget
        )
        if plan is None:
            return _roles_record(StageStatus.SKIPPED, "나눌 담당이 2개 미만")
        ctx.role_plan = plan
        ctx.roles_pending = True
        return _roles_record(StageStatus.OK, f"담당 {len(plan.roles)}개 제안")

    async def _run_prompt(self, ctx: _Run) -> StageRecord:
        assert ctx.selection is not None
        intent_payload = (
            ctx.intent.model_dump()
            if ctx.intent is not None and not ctx.intent.degraded
            else None
        )
        # wizard-role-subagents §3.5: 분할 시 부모 도구만으로 조립 + 담당 위임 부록.
        # appendix 는 분할 때만 넘긴다(다른 compose 구현·기존 호출과 호환).
        # sub-agent-handoff-quality §3.4: 같은 역할 계획을 프롬프트 생성 입력으로도
        # 넘겨 "보고서 담당" 처럼 실제로 없는 담당을 적지 않게 한다.
        result = await self._compose.compose(
            user_id=ctx.user_id,
            user_request=ctx.user_request,
            request_id=ctx.request_id,
            history=[turn.model_dump() for turn in ctx.history],
            intent=intent_payload,
            tool_ids=self._prompt_tool_ids(ctx),
            session_id=ctx.session_id,
            **_delegation_extra(ctx),
        )
        ctx.compose = result
        if result.prompt.degraded:
            return StageRecord(
                PipelineStage.PROMPT,
                StageStatus.DEGRADED,
                result.prompt.reason or "프롬프트 생성 실패 — 규칙기반 폴백",
            )
        return StageRecord(PipelineStage.PROMPT, StageStatus.OK)

    @staticmethod
    def _prompt_tool_ids(ctx: _Run) -> tuple[str, ...]:
        assert ctx.selection is not None
        if ctx.role_plan is not None:
            return ctx.role_plan.parent_tool_ids
        return PipelinePolicy.resolve_tool_ids(ctx.selection)

    async def _allowed_candidates(self, candidates, ctx: _Run):
        """후보 리더 포트 계약(예외 금지 → 빈 후보 강하)과 같은 규칙으로 실패를 다룬다."""
        if self._tool_access_resolver is None or not candidates:
            return candidates
        try:
            access = await self._tool_access_resolver.for_user_id(
                ctx.user_id, ctx.request_id
            )
        except Exception as e:
            self._logger.warning(
                "pipeline tool access lookup failed — empty candidates",
                request_id=ctx.request_id, exception=e,
            )
            return ()
        return tuple(c for c in candidates if access.allows_reference(c.tool_id))

    async def _run_create(self, ctx: _Run) -> StageRecord:
        assert ctx.selection is not None and ctx.compose is not None
        prompt, clamp_reason = PipelinePolicy.clamp_prompt(
            ctx.compose.prompt.assembled
        )
        # agent-kb-quick-setup FR-12: kb_id 가 있으면 RAG 도구 + tool_configs 주입.
        # KB 존재·읽기권한은 CreateAgentUseCase 의 기존 검증을 그대로 거친다.
        tool_ids, kb_cfgs = PipelinePolicy.with_knowledge_tool(
            PipelinePolicy.resolve_tool_ids(ctx.selection), ctx.kb_id
        )
        # Design Ref: wizard-template-request D3 — 저장 전에 정합 검증.
        # Plan SC-6: 추출기 없는 템플릿은 422 로 끝나고 저장 UseCase 를 안 부른다.
        PipelinePolicy.validate_template_tools(
            tool_ids, has_template=ctx.document_template is not None
        )
        agent_name = PipelinePolicy.resolve_agent_name(
            ctx.name, ctx.intent, ctx.user_request
        )
        # Design Ref: builder-doc-type-guard §6.1 + Act-1(G-1) — 문서생성기가 있으면
        # 초안 UseCase 로 문서 유형을 채운다. 초안 실패(degraded)·미주입이면
        # 저장 전에 거부한다(422).
        generation_type = await self._draft_generation_type(ctx, tool_ids, agent_name)
        PipelinePolicy.validate_generator_tools(
            tool_ids, has_generation_type=generation_type is not None
        )
        request = CreateAgentRequest(
            user_request=ctx.user_request[:1000],
            name=agent_name,
            user_id=ctx.user_id,
            llm_model_id=ctx.llm_model_id,
            tool_ids=list(tool_ids),
            tool_configs=(
                {k: RagToolConfigRequest(**v) for k, v in kb_cfgs.items()}
                if kb_cfgs
                else None
            ),
            system_prompt=prompt,
            visibility="private",  # 공개 범위 승격은 기존 PATCH 경로로 (§7)
            # wizard-template-request FR-04: 그대로 전달. 검증·저장은 기존
            # document_template_binding 경로가 수행한다 (우회 없음).
            document_template=ctx.document_template,
            document_generation_type=generation_type,
        )
        ctx.agent = await self._create.execute(request, ctx.request_id)
        return StageRecord(PipelineStage.CREATE, StageStatus.OK, clamp_reason)

    async def _draft_generation_type(
        self, ctx: _Run, tool_ids: Sequence[str], agent_name: str
    ) -> DocumentGenerationTypeRequest | None:
        """문서생성기가 있을 때만 초안 1회. 섹션 없는 결과는 None (호출자가 422)."""
        if self._outline is None or not GenerationTypeRequirementPolicy.has_generator(
            tool_ids
        ):
            return None
        from src.application.document_generator.schemas import OutlineDraftRequest

        purpose = ""
        if ctx.intent is not None:
            purpose = " ".join(
                str(ctx.intent.filled_slots.get(PURPOSE_SLOT_KEY, "")).split()
            )
        draft = await self._outline.execute(
            OutlineDraftRequest(
                user_request=ctx.user_request[:1000],
                purpose=purpose[:300],
                agent_name=agent_name[:200],
            ),
            ctx.request_id,
        )
        if draft.degraded or not draft.sections:
            return None
        return DocumentGenerationTypeRequest(
            name=(draft.name or agent_name)[:200],
            description=draft.description,
            sections=[
                DocumentSectionRequest(title=s.title, guidance=s.guidance)
                for s in draft.sections
            ],
            output_format=draft.output_format,
        )

    async def _run_bind(self, ctx: _Run) -> StageRecord:
        assert ctx.compose is not None and ctx.agent is not None
        try:
            await self._compose.bind_agent(
                ctx.compose.session_id, ctx.user_id, ctx.agent.agent_id
            )
        except Exception as e:  # 유일한 흡수 지점 — 생성 성공을 뒤집지 않는다
            self._logger.warning(
                "pipeline bind failed",
                request_id=ctx.request_id,
                session_id=ctx.compose.session_id,
                agent_id=ctx.agent.agent_id,
                exception=e,
            )
            ctx.bind_ok = False
            return StageRecord(PipelineStage.BIND, StageStatus.FAILED, str(e))
        ctx.bind_ok = True
        return StageRecord(PipelineStage.BIND, StageStatus.OK)

    # ── 결과 조립 ───────────────────────────────────────────────────────────

    def _intent_failed_outcome(self, ctx: _Run) -> PipelineOutcome:
        """의도 판정 실패 정지 — round 는 그대로(재시도는 같은 라운드)."""
        return PipelineOutcome(
            status="intent_failed",
            steps=PipelinePolicy.finalize_steps(ctx.records, "intent_failed"),
            round=ctx.round,
            intent=ctx.intent,
            kb_id=ctx.kb_id,
            document_template_attached=ctx.document_template is not None,
        )

    def _need_input_outcome(self, ctx: _Run) -> PipelineOutcome:
        assert ctx.intent is not None
        return PipelineOutcome(
            status="need_input",
            steps=PipelinePolicy.finalize_steps(ctx.records, _NEED_INPUT),
            questions=tuple(ctx.intent.questions),
            round=ctx.round + 1,
            intent=ctx.intent,
            kb_id=ctx.kb_id,
            document_template_attached=ctx.document_template is not None,
        )

    def _stopped_outcome(self, ctx: _Run) -> PipelineOutcome:
        """정지 지점 결과 조립 — tools_proposed / prompt_ready 공통 (§4.3).

        빌더를 상태별로 쪼개지 않는 이유: 두 응답의 차이는 "compose 가
        끝났는가" 하나뿐이고, 쪼개면 steps·intent·도구 목록 조립이 복사된다.
        """
        assert ctx.stop is not None and ctx.selection is not None
        compose = ctx.compose
        prompt, clamp_reason = (
            PipelinePolicy.clamp_prompt(compose.prompt.assembled)
            if compose is not None
            else (None, None)
        )
        self._logger.info(
            "pipeline stopped for review",
            request_id=ctx.request_id,
            stop_after=ctx.stop.value,
            tool_count=len(ctx.selection.final_ids),
        )
        return PipelineOutcome(
            status=PipelinePolicy.stop_status(ctx.stop),
            steps=PipelinePolicy.finalize_steps(ctx.records, _STOPPED),
            round=ctx.round,
            intent=ctx.intent,
            recommended_tool_ids=ctx.selection.selected_ids,
            # wizard-role-subagents §3.3: 분할 확정 후 prompt_ready 는 부모 도구
            final_tool_ids=(
                ctx.role_plan.parent_tool_ids
                if ctx.role_plan is not None and compose is not None
                else ctx.selection.final_ids
            ),
            unknown_tool_ids=(
                compose.prompt.unknown_tool_ids if compose is not None else ()
            ),
            session_id=compose.session_id if compose is not None else None,
            version_id=compose.version_id if compose is not None else None,
            assembled_prompt=prompt,
            prompt_clamp_reason=clamp_reason,
            suggested_name=PipelinePolicy.resolve_agent_name(
                ctx.name, ctx.intent, ctx.user_request
            ),
            kb_id=ctx.kb_id,
            # wizard-template-request D1: 확정 목록 기준 — 뒤로가기·재확정 후에도
            # 프론트가 요청 목록을 재동기화할 수 있다.
            document_requests=PipelinePolicy.document_requests_for(
                ctx.selection.final_ids, ctx.intent
            ),
            document_template_attached=ctx.document_template is not None,
            role_plan=ctx.role_plan,
            sub_agent_suggestions=ctx.sub_agent_suggestions,
            existing_sub_agents=ctx.existing_sub_agents,
        )

    def _roles_outcome(self, ctx: _Run) -> PipelineOutcome:
        """역할 계획 확인 정지 — 정지 결과와 같고 status 만 다르다 (§2.2).

        PROMPT 전이라 compose 가 없다 → final_tool_ids 는 확정 도구 그대로.
        """
        assert ctx.role_plan is not None
        return replace(self._stopped_outcome(ctx), status="roles_proposed")

    def _created_outcome(self, ctx: _Run) -> PipelineOutcome:
        assert (
            ctx.selection is not None
            and ctx.compose is not None
            and ctx.agent is not None
        )
        self._logger.info(
            "pipeline created",
            request_id=ctx.request_id,
            agent_id=ctx.agent.agent_id,
            session_id=ctx.compose.session_id,
            bind_ok=ctx.bind_ok,
        )
        return PipelineOutcome(
            status="created",
            steps=PipelinePolicy.finalize_steps(ctx.records, _NOT_REACHED),
            round=ctx.round,
            intent=ctx.intent,
            recommended_tool_ids=ctx.selection.selected_ids,
            final_tool_ids=ctx.selection.final_ids,
            unknown_tool_ids=ctx.compose.prompt.unknown_tool_ids,
            session_id=ctx.compose.session_id,
            version_id=ctx.compose.version_id,
            agent_id=ctx.agent.agent_id,
            agent_name=ctx.agent.name,
            assembled_prompt=ctx.agent.system_prompt,
            bind_ok=ctx.bind_ok,
            kb_id=ctx.kb_id,
            document_requests=PipelinePolicy.document_requests_for(
                ctx.selection.final_ids, ctx.intent
            ),
            document_template_attached=ctx.document_template is not None,
        )


def _covered(
    existing: Sequence[SubAgentSuggestion],
) -> tuple[tuple[str, str], ...]:
    """기존 에이전트 (이름, 맡길 일) — 역할 계획기·위임 부록 공용."""
    return tuple((s.name, s.task) for s in existing)


def _delegation_extra(ctx: _Run) -> dict:
    """위임 부록·담당 목록 — 새 담당이나 기존 에이전트가 있을 때만 넘긴다.

    없으면 빈 dict: 다른 compose 구현·기존 호출과 호환(wizard-role-subagents §3.5).
    wizard-existing-subagent-recommend FR-09: 기존 에이전트도 위임 대상으로 적는다.
    """
    existing = _covered(ctx.existing_sub_agents)
    if ctx.role_plan is None and not existing:
        return {}
    roles = (
        tuple((r.name, r.description) for r in ctx.role_plan.roles)
        if ctx.role_plan is not None
        else ()
    )
    return {
        "appendix": RoleSplitPolicy.render_parent_appendix(ctx.role_plan, existing),
        "roles": roles + existing,
    }


def _roles_record(status: StageStatus, reason: str) -> StageRecord:
    """ROLES 단계 기록 — 생략·강하 사유는 화면 툴팁에 그대로 쓰인다 (FR-10)."""
    return StageRecord(PipelineStage.ROLES, status, reason)


# ── 추적 (pipeline-trace-tree §3.1) ─────────────────────────────────────────


def _open_trace(ctx: _Run, wizard_id: str | None) -> PipelineTrace:
    """루트 입력은 메타 정보만 — 요청 원문·답변·이름은 싣지 않는다 (§7)."""
    stop = ctx.stop.value if ctx.stop else None
    return PipelineTrace.open(
        request_id=ctx.request_id,
        round_=ctx.round,
        stop_after=stop,
        wizard_id=wizard_id,
        inputs={
            "round": ctx.round,
            "stop_after": stop,
            "request_length": len(ctx.user_request),
            "history_count": len(ctx.history),
            "answer_count": len(ctx.answers or []),
            "tool_count": len(ctx.tool_ids),
            "tools_confirmed": ctx.tools_confirmed,
            "intent_reused": ctx.intent_echo is not None,
            "roles_decided": ctx.roles_decided,
        },
    )


def _close_trace(
    ctx: _Run, status: str | None, error: BaseException | None
) -> None:
    """결과가 이미 나갔으면 그 뒤의 연결 종료는 중단으로 보지 않는다."""
    if status is not None:
        error = None
    ctx.trace.close(
        status=status or exception_status(error),
        steps=[
            {
                "stage": r.stage.value,
                "status": r.status.value,
                "elapsed_ms": r.elapsed_ms,
            }
            for r in ctx.records
        ],
        error=type(error).__name__ if error else None,
    )
