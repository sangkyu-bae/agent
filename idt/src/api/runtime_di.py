"""공용 조립 (실행 경로) — lifespan 슬롯, 가드, 추적, 메모리, 미들웨어.

Design Ref: main-di-split §3.2 — 슬롯은 lifespan 이 setter 로 채우고 소비자는
getter 로 읽는다. 슬롯 변수를 이름으로 import 하면 import 시점의 None 이 고정된다.
"""
from typing import TYPE_CHECKING, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from src.api.answer_citation_di import answer_citation_enricher
from src.api.core_di import get_app_logger
from src.api.llm_di import get_utility_llm_provider, raw_llm_factory
from src.api.source_viewer_di import source_viewer_enricher
from src.application.agent_run.cost_calculator import CostCalculator
from src.application.agent_run.model_name_resolver import ModelNameResolver
from src.application.agent_run.run_sources import RunSourcesService
from src.application.agent_run.run_tool_trace import RunToolTraceService
from src.application.agent_run.schemas import RunObservabilityConfig
from src.application.agent_run.tracker import RunTracker
from src.application.hybrid_search.use_case import HybridSearchUseCase
from src.application.memory.context_assembler import MemoryContextAssembler
from src.application.memory.extraction_service import MemoryExtractionService
from src.application.permission.assemble_auth_context import AssembleAuthContextUseCase
from src.application.workflows.excel_analysis_workflow import ExcelAnalysisWorkflow
from src.config import settings
from src.domain.conversation.analysis_snapshot_policy import AnalysisSnapshotPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_attachment.store import AgentAttachmentStore
from src.infrastructure.auth.user_repository import UserRepository
from src.infrastructure.department.department_repository import DepartmentRepository
from src.infrastructure.doc_browse.document_metadata_repository import (
    DocumentMetadataRepository,
)
from src.infrastructure.memory.extractor import MemoryCandidateExtractor
from src.infrastructure.permission.repository import PermissionRepository
from src.infrastructure.persistence.database import get_session_factory
from src.infrastructure.persistence.repositories.agent_run_repository import (
    SqlAlchemyAgentRunRepository,
)
from src.infrastructure.tool_catalog.tool_catalog_repository import (
    ToolCatalogRepository,
)
from src.infrastructure.user_profile.repository import UserProfileRepository

if TYPE_CHECKING:
    from src.application.prompt_guard.service import PromptGuardService


# ws-agent-excel-attachment: Global attachment store (initialized on startup)
_attachment_store: Optional[AgentAttachmentStore] = None


def set_attachment_store(store: AgentAttachmentStore | None) -> None:
    global _attachment_store
    _attachment_store = store


def get_attachment_store() -> AgentAttachmentStore | None:
    """lifespan 이 만든 첨부 저장소. 기동 전이면 None."""
    return _attachment_store


def create_attachment_store() -> AgentAttachmentStore:
    """첨부 임시 저장소 생성. config 경로가 비면 시스템 tmp 하위로 해석."""
    import os
    import tempfile

    upload_dir = settings.agent_attachment_upload_dir or os.path.join(
        tempfile.gettempdir(), "agent_attachments"
    )
    return AgentAttachmentStore(
        upload_dir, ttl_seconds=settings.agent_attachment_ttl_seconds
    )


# Global hybrid search use case instance (initialized on startup)
_hybrid_search_use_case: Optional[HybridSearchUseCase] = None


def set_hybrid_search_use_case(use_case: HybridSearchUseCase | None) -> None:
    global _hybrid_search_use_case
    _hybrid_search_use_case = use_case


def get_configured_hybrid_search_use_case() -> HybridSearchUseCase:
    """Get the configured hybrid search use case."""
    if _hybrid_search_use_case is None:
        raise RuntimeError("HybridSearchUseCase not initialized")
    return _hybrid_search_use_case


_routed_retrieval_use_case = None  # RoutedRetrievalUseCase (summary-routed-retrieval)


def set_routed_retrieval_use_case(use_case) -> None:
    global _routed_retrieval_use_case
    _routed_retrieval_use_case = use_case


def get_configured_routed_retrieval_use_case():
    """Get the configured routed retrieval use case (summary-routed-retrieval)."""
    if _routed_retrieval_use_case is None:
        raise RuntimeError("RoutedRetrievalUseCase not initialized")
    return _routed_retrieval_use_case


# excel-chart-routing-dedup: Supervisor 재사용용 차트 OFF 워크플로우.
# 시각화는 상위 Supervisor chart_router가 전담하므로 내부 차트 서브그래프 미등록(중복 제거).
_supervisor_excel_workflow: Optional[ExcelAnalysisWorkflow] = None


def set_supervisor_excel_workflow(workflow: ExcelAnalysisWorkflow | None) -> None:
    global _supervisor_excel_workflow
    _supervisor_excel_workflow = workflow


def get_configured_excel_analysis_workflow():
    """analysis-node-agent: 분석 노드의 엑셀 분기용 ExcelAnalysisWorkflow.

    excel-chart-routing-dedup: 차트 OFF 인스턴스(`_supervisor_excel_workflow`)를 반환한다.
    시각화는 상위 Supervisor chart_router/chart_builder가 전담하므로 내부 차트 노드를
    태우지 않아 중복(폐기되는 chart_builder LLM 호출)을 제거한다.
    미초기화 시 None 반환 → 분석 노드가 문맥 분석으로 graceful fallback.
    """
    return _supervisor_excel_workflow


# prompt-guard Design §4.4: 채팅 입력 인젹션 가드 (앱 수명 싱글톤, lazy).
# 킬스위치 off 또는 조립 실패 시 None — 두 채팅 유스케이스는 가드 없는 기존 동작
# (탈착형 이음매). 실패는 한 번만 기록하고 재시도하지 않는다.
_prompt_guard: Optional["PromptGuardService"] = None
_prompt_guard_built = False


def get_prompt_guard() -> Optional["PromptGuardService"]:
    """prompt-guard Design §4.4 — None 이면 가드 비활성 (FR-10)."""
    global _prompt_guard, _prompt_guard_built
    if _prompt_guard_built:
        return _prompt_guard
    _prompt_guard_built = True
    if not settings.prompt_guard_enabled:
        return None
    try:
        _prompt_guard = _build_prompt_guard()
    except Exception as e:  # noqa: BLE001 — 가드 조립 실패가 앱 기동을 막으면 안 된다
        get_app_logger().warning(
            "prompt_guard assembly failed — guard disabled", exception=e
        )
    return _prompt_guard


def _build_prompt_guard() -> "PromptGuardService":
    from src.application.prompt_guard.service import PromptGuardService
    from src.domain.prompt_guard.policies import PromptGuardPolicy
    from src.domain.prompt_guard.rules import DEFAULT_RULES
    from src.infrastructure.prompt_guard.llm_judge import LlmInjectionJudge

    app_logger = get_app_logger()
    judge = (
        LlmInjectionJudge(get_utility_llm_provider(), app_logger)
        if settings.prompt_guard_judge_enabled
        else None
    )
    return PromptGuardService(
        policy=PromptGuardPolicy(DEFAULT_RULES),
        judge=judge,
        mode=settings.prompt_guard_mode,
        judge_timeout_seconds=settings.prompt_guard_judge_timeout_seconds,
        judge_max_chars=settings.prompt_guard_judge_max_chars,
        logger=app_logger,
    )


# retrieval-observability §4.5: RunTracker lazy singleton.
# agent_run(create_agent_builder_factories)과 general_chat factory가 동일 인스턴스를
# 공유한다 — 상태 없는 파사드(session_factory만 보유)라 공유 안전.
_run_tracker_singleton: RunTracker | None = None
_tracker_cost_calculator: CostCalculator | None = None


def get_run_tracker() -> RunTracker:
    global _run_tracker_singleton, _tracker_cost_calculator
    if _run_tracker_singleton is None:
        app_logger = get_app_logger()
        from src.infrastructure.llm_model.session_scoped_llm_model_repository import (
            SessionScopedLlmModelRepository,
        )

        scoped_llm_model_repo = SessionScopedLlmModelRepository(
            session_factory=get_session_factory(),
            logger=app_logger,
        )
        _tracker_cost_calculator = CostCalculator(
            llm_model_repo=scoped_llm_model_repo,
            config=RunObservabilityConfig(),
        )
        _run_tracker_singleton = RunTracker(
            session_factory=get_session_factory(),
            cost_calculator=_tracker_cost_calculator,
            model_name_resolver=ModelNameResolver(
                llm_model_repo=scoped_llm_model_repo,
                logger=app_logger,
            ),
            logger=app_logger,
        )
    return _run_tracker_singleton


def get_tracker_cost_calculator() -> CostCalculator:
    """M4 가격 PATCH invalidate 공유용 — tracker와 동일 CostCalculator."""
    get_run_tracker()
    return _tracker_cost_calculator


# agent-memory §3-4: 주입용 assembler lazy singleton.
# 상태 없는 파사드(session_factory만 보유)라 앱 전역 공유 안전 — RunTracker 선례.
_memory_assembler_singleton: MemoryContextAssembler | None = None


def get_memory_assembler() -> MemoryContextAssembler:
    global _memory_assembler_singleton
    if _memory_assembler_singleton is None:
        _memory_assembler_singleton = MemoryContextAssembler(
            session_factory=get_session_factory(),
            logger=get_app_logger(),
            token_cap=settings.memory_inject_token_cap,
        )
    return _memory_assembler_singleton


# agent-memory-extraction §3-4: 추출 서비스 lazy singleton.
# enabled 판정은 서비스 내부(kickoff no-op) — off여도 주입은 항상(코드 경로 단일화).
_memory_extraction_singleton: MemoryExtractionService | None = None


def get_memory_extraction_service() -> MemoryExtractionService:
    global _memory_extraction_singleton
    if _memory_extraction_singleton is None:
        app_logger = get_app_logger()
        extractor = MemoryCandidateExtractor.from_openai(
            model_name=settings.memory_extraction_model_name,
            api_key=settings.openai_api_key,
            logger=app_logger,
            llm_provider=get_utility_llm_provider(),
        )
        _memory_extraction_singleton = MemoryExtractionService(
            session_factory=get_session_factory(),
            extractor=extractor,
            logger=app_logger,
            enabled=settings.memory_extraction_enabled,
            max_per_turn=settings.memory_extraction_max_per_turn,
            pending_cap=settings.memory_max_pending_per_user,
            feedback_enabled=settings.eval_feedback_extraction_enabled,
        )
    return _memory_extraction_singleton


# builtin-middleware D6/D7: MiddlewareProvider lazy singleton.
# 컴파일러/General Chat(앱 싱글톤)이 공유 — 세션은 session-scoped 어댑터가
# 매 호출 새로 연다 (SessionScopedDocumentTemplateRepository 패턴).
_middleware_provider_singleton = None


def get_middleware_provider():
    global _middleware_provider_singleton
    if _middleware_provider_singleton is None:
        from src.application.middleware.middleware_provider import (
            MiddlewareProvider,
        )
        from src.infrastructure.llm_model.session_scoped_llm_model_repository import (
            SessionScopedLlmModelRepository,
        )
        from src.infrastructure.middleware.session_scoped import (
            SessionScopedAgentMiddlewareRepository,
            SessionScopedMiddlewareCatalogRepository,
        )

        app_logger = get_app_logger()
        _middleware_provider_singleton = MiddlewareProvider(
            catalog_repo=SessionScopedMiddlewareCatalogRepository(
                session_factory=get_session_factory(), logger=app_logger
            ),
            agent_middleware_repo=SessionScopedAgentMiddlewareRepository(
                session_factory=get_session_factory(), logger=app_logger
            ),
            llm_model_repo=SessionScopedLlmModelRepository(
                session_factory=get_session_factory(), logger=app_logger
            ),
            llm_factory=raw_llm_factory,
            logger=app_logger,
        )
    return _middleware_provider_singleton


def make_run_sources_service(session: AsyncSession, logger) -> RunSourcesService:
    """답변 근거 서비스 조립 — 저장소 3종이 같은 세션을 쓴다 (DB-001)."""
    return RunSourcesService(
        SqlAlchemyAgentRunRepository(session),
        DocumentMetadataRepository(session, logger),
        ToolCatalogRepository(session, logger),
        logger,
        max_items=settings.agent_run_sources_max_items,
        viewer_enricher=source_viewer_enricher(),
        citation_enricher=answer_citation_enricher(session, logger),
    )


def make_run_tool_trace_service(session: AsyncSession, logger) -> RunToolTraceService:
    """도구 실행 내역 서비스 조립 (agent-run-tool-trace §2.1) — 저장소가 같은 세션을 쓴다."""
    return RunToolTraceService(
        SqlAlchemyAgentRunRepository(session),
        ToolCatalogRepository(session, logger),
        logger,
        max_items=settings.agent_run_tool_trace_max_items,
    )


def make_analysis_snapshot_policy() -> AnalysisSnapshotPolicy:
    """analysis-data-continuity D8: settings 기반 스냅샷 정책 (하드코딩 금지)."""
    return AnalysisSnapshotPolicy(
        item_max_chars=settings.analysis_snapshot_item_max_chars,
        total_max_chars=settings.analysis_snapshot_total_max_chars,
        retention=settings.analysis_snapshot_retention,
        raw_source_max_chars=settings.analysis_snapshot_raw_source_max_chars,
        raw_source_total_max_chars=settings.analysis_snapshot_raw_source_total_max_chars,
        raw_source_max_rows=settings.analysis_snapshot_raw_source_max_rows,
        # analysis-source-carryover §4 C-3
        source_max_cells=settings.analysis_snapshot_source_max_cells,
        # followup-reinjection-trim §3.4
        carried_preview_rows=settings.analysis_snapshot_carried_preview_rows,
    )


def make_theme_applier(logger):
    """document-theme §2.2: 테마 → 변환 입력 준비기 (상태 없음 — 공유 가능)."""
    from src.infrastructure.document_theme.docx_theme_builder import DocxThemeBuilder
    from src.infrastructure.document_theme.theme_applier import ThemeApplier

    return ThemeApplier(docx_builder=DocxThemeBuilder(), logger=logger)


def make_tool_access_resolver(session: AsyncSession, logger):
    """tool-access-control §2.1 — 요청 세션 하나로 묶인 ToolAccessResolver (DB-001).

    목록·저장·포크·상세·추천 후보 팩토리가 모두 이 함수로만 만든다 —
    주입 여부는 tests/api/test_tool_access_di_wiring.py 가 고정한다.
    """
    from src.application.tool_access.resolver import ToolAccessResolver
    from src.infrastructure.tool_access.repository import ToolAccessRepository

    return ToolAccessResolver(
        grant_repo=ToolAccessRepository(session=session, logger=logger),
        user_repo=UserRepository(session=session, logger=logger),
        department_repo=DepartmentRepository(session=session, logger=logger),
        logger=logger,
    )


async def resolve_approval_gate_config(
    session: AsyncSession, agent_id: str, request_id: str
) -> dict:
    """approval-gate 게이트 config 해석 — 적재(RunAgentUseCase)와 승인
    (DecideApprovalUseCase)이 공유하는 **단일 출처** (Check G4).

    카탈로그 default_config ∪ 에이전트 override 를 MergePolicy 로 병합한다.
    게이트가 적용 목록에 없으면 빈 dict (도메인 기본값이 쓰인다).
    """
    from src.domain.middleware.entities import MiddlewareType
    from src.domain.middleware.policies import MiddlewareMergePolicy
    from src.infrastructure.middleware.repository import (
        AgentMiddlewareRepository,
        MiddlewareCatalogRepository,
    )

    logger = get_app_logger()
    catalog = await MiddlewareCatalogRepository(session, logger).list_all(request_id)
    records = await AgentMiddlewareRepository(session, logger).list_by_agent(
        agent_id, request_id
    )
    applied = MiddlewareMergePolicy.merge(records, catalog)
    gate = next(
        (a for a in applied if a.middleware_type is MiddlewareType.APPROVAL_GATE),
        None,
    )
    return dict(gate.config) if gate is not None else {}


async def assemble_user_auth_context(
    session_factory, user_id: str, request_id: str, logger: LoggerInterface
):
    """user_id → AuthContext 재조립 (요청 밖 실행 경로용) — 미존재/비활성이면 None.

    백그라운드 잡(D3)과 RAGAS 에이전트 평가가 함께 쓴다. auth_ctx 없이 에이전트를
    돌리면 내부 문서 검색 도구가 public_anonymous 로 판단해 검색을 거부한다.
    """
    from src.domain.auth.entities import UserStatus

    async with session_factory() as session:
        user_repo = UserRepository(session=session, logger=logger)
        try:
            user = await user_repo.find_by_id(int(user_id))
        except (TypeError, ValueError):
            return None
        if user is None or user.status != UserStatus.APPROVED:
            return None
        assemble_uc = AssembleAuthContextUseCase(
            profile_repo=UserProfileRepository(session=session, logger=logger),
            department_repo=DepartmentRepository(session=session, logger=logger),
            permission_repo=PermissionRepository(session=session, logger=logger),
            logger=logger,
        )
        return await assemble_uc.execute(user, request_id)
