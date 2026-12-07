"""CreateAgentUseCase: 에이전트 생성 오케스트레이션."""
import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from src.application.agent_builder.document_generation_type_binding import (
    build_document_generation_type_plan,
    ensure_generation_type_wiring,
    ensure_theme_usable,
    persist_document_generation_type,
)
from src.application.agent_builder.document_template_binding import (
    build_document_template_plan,
    ensure_template_wiring,
    persist_document_template,
)
from src.application.agent_builder.presentation_generator_binding import (
    apply_presentation_generator_config,
)
from src.application.image_generation.binding import (
    apply_image_generation_config,
    validate_image_generation_model,
)
from src.application.agent_builder.schemas import (
    CreateAgentRequest,
    CreateAgentResponse,
    SubAgentConfigRequest,
    WorkerInfo,
)
from src.application.agent_builder.sub_agent_worker_builder import SubAgentWorkerBuilder
from src.application.agent_builder.supplemental_flag import strip_unexposed_graph_flag
from src.application.agent_builder.worker_skeleton_builder import (
    WorkerSkeletonBuilder,
)
from src.application.agent_skill.sync_agent_skills_use_case import (
    SyncAgentSkillsUseCase,
)
from src.domain.agent_builder.interfaces import (
    AgentDefinitionRepositoryInterface,
    SubscriptionRepositoryInterface,
)
from src.domain.agent_create_pipeline.roles import RoleSplitPolicy
from src.domain.agent_builder.policies import (
    AgentBuilderPolicy,
    VisibilityPolicy,
)
from src.domain.agent_builder.schemas import (
    AgentDefinition,
    WorkerDefinition,
    WorkflowSkeleton,
)
from src.domain.auth.entities import UserRole
from src.domain.llm.reasoning_effort_policy import ensure_effort_supported
from src.domain.collection.permission_interfaces import (
    CollectionPermissionRepositoryInterface,
)
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_extractor.policies import DEFAULT_MAX_SLOTS
from src.domain.extension_hooks import ExtensionHooks
from src.domain.document_generator.policies import (
    DEFAULT_MAX_SECTIONS,
    GenerationTypeRequirementPolicy,
)
from src.domain.knowledge_base.entities import KnowledgeBase
from src.domain.knowledge_base.interfaces import KnowledgeBaseRepositoryInterface
from src.domain.knowledge_base.policy import KnowledgeBasePolicy
from src.domain.llm_model.interfaces import LlmModelRepositoryInterface
from src.domain.llm_model.policies import LlmModelPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.application.agent_builder.gated_worker_validation import (
    validate_gated_workers,
)
from src.domain.agent_create_pipeline.policies import DegradedPromptPolicy
from src.domain.prompt_composer.interfaces import PromptRepositoryPort
from src.domain.agent_opener.interfaces import AgentOpenerRepositoryInterface
from src.domain.agent_opener.policies import OpenerPolicy
from src.domain.tool_catalog.interfaces import ToolCatalogRepositoryInterface
from src.application.tool_access.validation import (
    ensure_new_tools_allowed,
    partition_tool_workers,
)

if TYPE_CHECKING:
    from src.application.tool_access.resolver import ToolAccessResolver


class CreateAgentUseCase:
    def __init__(
        self,
        repository: AgentDefinitionRepositoryInterface,
        llm_model_repository: LlmModelRepositoryInterface,
        perm_repo: CollectionPermissionRepositoryInterface,
        logger: LoggerInterface,
        subscription_repo: SubscriptionRepositoryInterface | None = None,
        dept_repo: DepartmentRepositoryInterface | None = None,
        skill_sync: "SyncAgentSkillsUseCase | None" = None,
        document_template_repo=None,
        source_archiver=None,
        max_template_slots: int = DEFAULT_MAX_SLOTS,
        document_generation_type_repo=None,
        max_generation_sections: int = DEFAULT_MAX_SECTIONS,
        mcp_server_repo=None,
        kb_repo: KnowledgeBaseRepositoryInterface | None = None,
        tool_catalog_repo: "ToolCatalogRepositoryInterface | None" = None,
        middleware_catalog_repo=None,
        prompt_version_reader: PromptRepositoryPort | None = None,
        opener_repo: AgentOpenerRepositoryInterface | None = None,
        tool_access_resolver: "ToolAccessResolver | None" = None,
        extension_hooks: ExtensionHooks | None = None,
        theme_access_checker=None,
    ) -> None:
        self._repository = repository
        # document-theme D12: 문서 유형에 테마를 연결할 때만 권한 검사 (미주입 시 테마 요청은 에러)
        self._theme_access_checker = theme_access_checker
        # graph-rag-foundation §7: 노출되지 않은 use_graph 는 저장 시 조용히 False.
        self._extension_hooks = extension_hooks
        # Design Ref: tool-access-control §2.2 (FR-06·07) — 저장 시 도구 권한 판정.
        # 미주입 = 판정 없음(기존 동작). 프로덕션 주입은 배선 계약 테스트가 고정한다.
        self._tool_access_resolver = tool_access_resolver
        self._llm_model_repository = llm_model_repository
        self._perm_repo = perm_repo
        self._logger = logger
        self._subscription_repo = subscription_repo
        self._dept_repo = dept_repo
        self._skill_sync = skill_sync
        # agent-opener D4.3: 대화 시작 예시 질문 저장 (미주입 시 무시 — 무회귀)
        self._opener_repo = opener_repo
        # document-template-extractor Design §3-4 (미주입 시 템플릿 요청은 에러)
        self._document_template_repo = document_template_repo
        self._source_archiver = source_archiver
        self._max_template_slots = max_template_slots
        # doc-generator §4-3 (미주입 시 문서 유형 요청은 에러)
        self._document_generation_type_repo = document_generation_type_repo
        self._max_generation_sections = max_generation_sections
        # nl-agent-composer FR-08: mcp_* tool_id 메타 해석용 (미주입 시 mcp_* 거부)
        self._mcp_server_repo = mcp_server_repo
        # kb-rag-filter D7: kb_id 검증·scope clamp용 (kb_id 지정 요청은 주입 필수)
        self._kb_repo = kb_repo
        # builtin-tools D5: 빌트인 주입용 (미주입 시 주입 생략 — 무회귀)
        self._tool_catalog_repo = tool_catalog_repo
        # builtin-middleware D5: 빌트인 미들웨어 스냅샷용 (미주입 시 생략 — 무회귀)
        self._middleware_catalog_repo = middleware_catalog_repo
        # prompt-fallback-visibility module-1: degraded 프롬프트 저장 게이트.
        # 미주입 시 게이트 전체 비활성 — 파이프라인 _run_create·기존 호출부 무회귀.
        self._prompt_version_reader = prompt_version_reader
        self._sub_agent_builder = SubAgentWorkerBuilder(repository, logger)
        # agent-update-tool-editing D §2.3: 워커 빌드 규칙은 update 경로와 공유한다
        self._skeleton_builder = WorkerSkeletonBuilder(
            logger=logger,
            mcp_server_repo=mcp_server_repo,
            tool_catalog_repo=tool_catalog_repo,
        )

    async def execute(
        self,
        request: CreateAgentRequest,
        request_id: str,
        viewer_role: str = "user",
    ) -> CreateAgentResponse:
        self._logger.info(
            "CreateAgentUseCase start", request_id=request_id, user_id=request.user_id
        )
        try:
            # wizard-role-subagents §3.4: 새 하위 에이전트를 같은 세션에서 먼저
            # 만들고 참조로 바꾼다 — 이후 단계는 기존 서브에이전트 경로 그대로.
            if request.new_sub_agents:
                request = await self._create_new_sub_agents(request, request_id)
            # Step 0: LLM 모델 ID 결정 (지정 없으면 기본 모델 사용)
            llm_model_id = await self._resolve_llm_model_id(
                request.llm_model_id, request_id
            )
            # agent-reasoning-effort §4.2: 정한 모델이 받지 않는 값이면 422
            await self._ensure_reasoning_effort(
                request.reasoning_effort, llm_model_id, request_id
            )

            # Step 1: 도구 선택 + 플로우 결정
            # 우선순위: 명시적 tool_ids → tool_configs → 도구 없음(순수 대화형)
            # agent-instruction-required: LLM 도구 자동선택 제거 — 도구 구성은
            # 사용자가 직접(또는 Fix 에이전트로) 결정한다. 미지정 시 워커 0개.
            if request.tool_ids:
                skeleton = await self._skeleton_builder.build_from_tool_ids(
                    request.tool_ids, request.tool_configs, request_id
                )
            elif request.tool_configs:
                skeleton = self._skeleton_builder.build_from_configs(
                    request.tool_configs, request_id
                )
            else:
                skeleton = WorkflowSkeleton(workers=[], flow_hint="")

            # Step 1.2 (tool-access-control FR-06): 사용자가 고른 도구는 생성 시점에
            # 전부 "신규"다 — 하나라도 불허면 403 으로 생성 전체를 막는다.
            # 조회 실패는 올린다(권한 미확인 상태로 저장하지 않는다 — Design §6.2).
            tool_access = None
            if self._tool_access_resolver is not None:
                tool_access = await self._tool_access_resolver.for_user_id(
                    request.user_id, request_id
                )
                ensure_new_tools_allowed(
                    tool_access,
                    [w.tool_id for w in skeleton.workers if w.worker_type == "tool"],
                )

            # Step 1.5: 서브 에이전트 워커 빌드
            sub_agent_workers: list[WorkerDefinition] = []
            if request.sub_agent_configs:
                parent_dept_ids = await self._resolve_department_ids(
                    request.user_id, request_id
                )
                sub_agent_workers = await self._sub_agent_builder.build(
                    configs=request.sub_agent_configs,
                    parent_user_id=request.user_id,
                    parent_department_ids=parent_dept_ids,
                    existing_tool_count=len(skeleton.workers),
                    request_id=request_id,
                )

            # graph-rag-foundation §7: 이후 바인딩이 skeleton.workers 를
            # 제자리 갱신하므로 같은 리스트 안에서 교체한다.
            skeleton.workers[:] = await strip_unexposed_graph_flag(
                skeleton.workers, self._extension_hooks,
                caller_is_admin=(viewer_role == UserRole.ADMIN.value),
                logger=self._logger, request_id=request_id,
            )
            all_workers = list(skeleton.workers) + sub_agent_workers

            # Step 1.75 (document-template-extractor GA4): 확정 템플릿 검증 +
            # 대상 워커 tool_config 주입. 실패 시 예외 전파 = 생성 전체 롤백(R6).
            template_plan = None
            if request.document_template is not None:
                ensure_template_wiring(
                    self._document_template_repo, self._source_archiver
                )
                template_plan = build_document_template_plan(
                    request.document_template,
                    skeleton.workers,
                    self._max_template_slots,
                )

            # Design Ref: builder-doc-type-guard §6.2 — 문서생성기는 문서 유형과
            # 함께만 생긴다. 없으면 실행이 반드시 실패하므로 저장 전에 거부한다
            # (모든 생성 경로 공통).
            GenerationTypeRequirementPolicy.validate_create(
                [w.tool_id for w in skeleton.workers],
                request.document_generation_type is not None,
            )

            # Step 1.8 (doc-generator §4-3): 문서 유형 검증 + 워커 tool_config 주입.
            # 실패 시 예외 전파 = 생성 전체 롤백(R6).
            generation_type_plan = None
            if request.document_generation_type is not None:
                ensure_generation_type_wiring(self._document_generation_type_repo)
                generation_type_plan = build_document_generation_type_plan(
                    request.document_generation_type,
                    skeleton.workers,
                    self._max_generation_sections,
                )
                await ensure_theme_usable(
                    generation_type_plan, self._theme_access_checker,
                    request.user_id, request_id,
                )

            # Step 1.9 (golden-sample-blueprint D7): 발표자료 워커 tool_config 주입.
            if request.presentation_generator is not None:
                apply_presentation_generator_config(
                    request.presentation_generator, skeleton.workers
                )

            # Step 1.10 (image-generation-tool Design §4.2): 이미지 생성 워커 설정 주입 +
            # 모델이 활성 image 종류인지 검증. 실패 시 예외 전파 = 생성 전체 롤백.
            if request.image_generation is not None:
                apply_image_generation_config(
                    request.image_generation, skeleton.workers
                )
            await validate_image_generation_model(
                skeleton.workers, self._llm_model_repository, request_id
            )

            # Step 2: Policy 검증
            if sub_agent_workers:
                AgentBuilderPolicy.validate_worker_count(all_workers)
            else:
                AgentBuilderPolicy.validate_tool_count(len(skeleton.workers))
            AgentBuilderPolicy.validate_name(request.name)

            # Step 2.5: 컬렉션/지식베이스 scope 기반 visibility 자동 조정
            # (kb-rag-filter D1/D7: KB 검증 → clamp → 물리 컬렉션 고정)
            kbs = await self._resolve_kbs(
                skeleton.workers, request_id, request.user_id, viewer_role
            )
            visibility, clamped, max_vis = await self._resolve_visibility(
                request, skeleton.workers, request_id, kbs
            )
            self._canonicalize_kb_collections(skeleton.workers, kbs)

            # Step 2.7 (builtin-tools D5): 빌트인 도구 주입 — 정책 검증(사용자
            # 선택분) 이후이므로 상한(MAX_TOOLS)에서 제외된다(D6). 빌트인은
            # tool_config가 없어 visibility/KB 해석 대상이 아니며, flow_hint에도
            # 포함하지 않는다(보조 도구 — supervisor 워커 목록으로만 인지).
            builtin_workers = await self._skeleton_builder.build_builtin_workers(
                all_workers, request.exclude_builtin_tool_ids, request_id
            )
            # tool-access-control FR-07: 생성자에게 허용되지 않은 빌트인은 주입하지 않는다.
            if tool_access is not None:
                builtin_workers, skipped = partition_tool_workers(
                    tool_access, builtin_workers
                )
                if skipped:
                    self._logger.info(
                        "builtin tools skipped — no permission",
                        request_id=request_id,
                        tool_ids=[w.tool_id for w in skipped],
                    )
            all_workers = all_workers + builtin_workers

            # Step 2.75 (approval-gate FR-05): 단독 워커 제약.
            # 빌트인 주입 **후**에 검증한다 — 주입으로 제약이 깨질 수 있고,
            # 주입 전에 통과시키면 실행 시점에야 문제가 드러난다.
            await self._validate_gated_workers(all_workers, request_id)

            # Step 2.8 (builtin-middleware D5): 빌트인 미들웨어 스냅샷 —
            # exclude는 폼 전용 필드(채팅 초안 경로는 미사용 = LLM 우회 불가).
            middleware_types = await self._build_builtin_middleware(
                request.exclude_builtin_middleware_types, request_id
            )

            # Step 3: 시스템 프롬프트 필수 (agent-instruction-required)
            # LLM 자동생성 제거 — 지침은 사용자 입력 또는 Fix 에이전트 초안 전담.
            AgentBuilderPolicy.validate_system_prompt(request.system_prompt or "")
            system_prompt = request.system_prompt

            # Step 3.5 (prompt-fallback-visibility module-1): degraded 게이트.
            await self._check_degraded_prompt(request, request_id)

            # Step 4: AgentDefinition 저장
            now = datetime.now(timezone.utc)
            # agent-opener D4.3: save 전에 정규화 — 무효면 에이전트도 저장하지 않는다 (FR-02/06)
            openers: list[str] = []
            if request.openers and self._opener_repo is not None:
                openers = OpenerPolicy.normalize(request.openers)

            agent = AgentDefinition(
                id=str(uuid.uuid4()),
                user_id=request.user_id,
                name=request.name,
                description=request.user_request,
                system_prompt=system_prompt,
                flow_hint=skeleton.flow_hint,
                workers=all_workers,
                llm_model_id=llm_model_id,
                status="active",
                visibility=visibility,
                department_id=request.department_id,
                temperature=request.temperature,
                reasoning_effort=request.reasoning_effort,
                max_iterations=request.max_iterations,
                token_limit=request.token_limit,
                created_at=now,
                updated_at=now,
                middleware_types=middleware_types,
            )
            saved = await self._repository.save(agent, request_id)

            # Step 4.5: 등록 시점 부착 스킬 동기화 (agent-skill-toggle)
            # 무효 스킬 시 예외 전파 → 요청 트랜잭션 롤백(all-or-nothing).
            if request.skill_ids and self._skill_sync is not None:
                await self._skill_sync.sync(
                    saved.id, request.skill_ids, request_id,
                    viewer_user_id=request.user_id, viewer_role=viewer_role,
                )

            if openers:
                await self._opener_repo.replace(saved.id, openers, request_id)

            # Step 4.6 (document-template-extractor GA4): 원본 승격(D3) +
            # document_template 저장 — 동일 세션 트랜잭션 편승(R6).
            if template_plan is not None:
                await persist_document_template(
                    template_plan, saved.id,
                    self._document_template_repo, self._source_archiver,
                    request_id,
                )

            # Step 4.7 (doc-generator §4-3): document_generation_type 저장 —
            # 동일 세션 트랜잭션 편승(R6).
            if generation_type_plan is not None:
                await persist_document_generation_type(
                    generation_type_plan, saved.id,
                    self._document_generation_type_repo, request_id,
                )

            self._logger.info(
                "CreateAgentUseCase done", request_id=request_id, agent_id=saved.id
            )
            return CreateAgentResponse(
                agent_id=saved.id,
                name=saved.name,
                system_prompt=saved.system_prompt,
                tool_ids=[w.tool_id for w in saved.workers if w.worker_type == "tool"],
                workers=[
                    WorkerInfo(
                        tool_id=w.tool_id,
                        worker_id=w.worker_id,
                        description=w.description,
                        sort_order=w.sort_order,
                        tool_config=w.tool_config,
                        worker_type=w.worker_type,
                        ref_agent_id=w.ref_agent_id,
                    )
                    for w in saved.workers
                ],
                flow_hint=saved.flow_hint,
                llm_model_id=saved.llm_model_id,
                visibility=saved.visibility,
                visibility_clamped=clamped,
                max_visibility=max_vis,
                department_id=saved.department_id,
                temperature=saved.temperature,
                reasoning_effort=saved.reasoning_effort,
                max_iterations=saved.max_iterations,
                token_limit=saved.token_limit,
                openers=openers,
                created_at=saved.created_at.isoformat(),
                has_sub_agents=any(w.worker_type == "sub_agent" for w in saved.workers),
            )
        except Exception as e:
            self._logger.error(
                "CreateAgentUseCase failed", exception=e, request_id=request_id
            )
            raise

    async def _create_new_sub_agents(
        self, request: CreateAgentRequest, request_id: str
    ) -> CreateAgentRequest:
        """새 하위 에이전트를 먼저 저장하고 sub_agent_configs 참조로 바꾼다.

        Design Ref: wizard-role-subagents §3.4. 하위도 이 UseCase 의 전체 검증
        (모델·도구 권한·지침)을 거친다(재귀 1단 — new_sub_agents=None).
        같은 요청 세션이라 어느 단계든 예외면 하위까지 함께 롤백된다.
        """
        specs = request.new_sub_agents or []
        configs = list(request.sub_agent_configs or [])
        if len(configs) + len(specs) > AgentBuilderPolicy.MAX_SUB_AGENTS:
            raise ValueError(
                "서브 에이전트는 최대 "
                f"{AgentBuilderPolicy.MAX_SUB_AGENTS}개까지 선택할 수 있습니다."
            )
        for spec in specs:
            child = await self.execute(
                CreateAgentRequest(
                    user_request=(spec.description or spec.name)[:1000],
                    name=RoleSplitPolicy.child_name(request.name, spec.name),
                    user_id=request.user_id,
                    llm_model_id=request.llm_model_id,
                    temperature=request.temperature,
                    tool_ids=spec.tool_ids,
                    system_prompt=spec.system_prompt,
                    visibility="private",
                ),
                request_id,
            )
            configs.append(SubAgentConfigRequest(
                ref_agent_id=child.agent_id, description=spec.description,
            ))
        self._logger.info(
            "CreateAgentUseCase new sub agents created",
            request_id=request_id, count=len(specs),
        )
        return request.model_copy(
            update={"sub_agent_configs": configs, "new_sub_agents": None}
        )

    async def _check_degraded_prompt(
        self, request: CreateAgentRequest, request_id: str
    ) -> None:
        """degraded 프롬프트를 편집 없이 저장하려 하면 거부한다.

        Design Ref: prompt-fallback-visibility §4-2 / Option C.
        클라이언트 플래그를 믿지 않고 `prompt_version` 을 DB 에서 재조회한다.

        게이트가 꺼지는 조건은 **전부 통과**다 — 관측성 결함이 에이전트 생성
        실패로 번지면 안 된다 (Design §6):
          · reader 미주입 / version_id 미전달 (FR-06)
          · 조회 실패 · 없음 · 타인 소유 (FR-02)
        """
        if self._prompt_version_reader is None or not request.prompt_version_id:
            return
        version = await self._find_prompt_version(request, request_id)
        if version is None:
            return
        if DegradedPromptPolicy.blocks(
            version_degraded=bool(version.degraded),
            stored_assembled=version.assembled or "",
            submitted_prompt=request.system_prompt or "",
        ):
            # Plan SC: SC-02 — 라우터가 ValueError → 422 로 변환한다.
            # FR-07: 사유를 실어 프론트가 안내할 수 있게 한다.
            raise ValueError(
                "자동 생성에 실패해 임시로 만들어진 프롬프트입니다 "
                f"(사유: {version.reason or 'unknown'}). "
                "다시 생성하거나 프롬프트를 직접 수정한 뒤 저장하세요."
            )

    async def _find_prompt_version(
        self, request: CreateAgentRequest, request_id: str
    ):
        """버전 조회. 실패는 흡수하고 warning — 생성을 막지 않는다 (T-08)."""
        try:
            return await self._prompt_version_reader.find_version(
                request.prompt_version_id, request.user_id
            )
        except Exception as e:
            self._logger.warning(
                "Prompt version lookup failed — degraded gate skipped",
                request_id=request_id,
                prompt_version_id=request.prompt_version_id,
                exception=e,
            )
            return None

    async def _validate_gated_workers(self, workers: list, request_id: str) -> None:
        """approval-gate FR-05 — 수정 경로와 같은 공용 검증을 쓴다 (Check G10)."""
        await validate_gated_workers(
            self._tool_catalog_repo, workers, request_id, self._logger
        )

    async def _build_builtin_middleware(
        self,
        exclude_types: list[str] | None,
        request_id: str,
    ) -> list[str]:
        """builtin-middleware D5: 빌트인(is_builtin AND is_active) 타입 스냅샷.

        카탈로그 sort_order 순서를 유지하고, 수동 opt-out(exclude)만 제외한다.
        config는 저장하지 않는다 — 설정값은 카탈로그 default_config 단일 소스.
        """
        if self._middleware_catalog_repo is None:
            return []
        entries = await self._middleware_catalog_repo.list_builtin(request_id)
        exclude = set(exclude_types or [])
        types = [
            e.middleware_type.value
            for e in sorted(entries, key=lambda e: e.sort_order)
            if e.middleware_type.value not in exclude
        ]
        if types:
            self._logger.info(
                "Builtin middleware snapshot",
                request_id=request_id,
                middleware_types=types,
            )
        return types
    async def _resolve_visibility(
        self,
        request: CreateAgentRequest,
        workers: list[WorkerDefinition],
        request_id: str,
        kbs: dict[str, KnowledgeBase] | None = None,
    ) -> tuple[str, bool, str | None]:
        collection_names = self._extract_collection_names(workers)
        kb_scopes = [kb.scope.value for kb in (kbs or {}).values()]
        if not collection_names and not kb_scopes:
            return request.visibility, False, None
        scopes = await self._lookup_collection_scopes(
            collection_names, request_id
        )
        scopes += kb_scopes
        clamped_vis = VisibilityPolicy.clamp_visibility(
            request.visibility, scopes
        )
        max_vis = VisibilityPolicy.max_visibility_for_scopes(scopes)
        was_clamped = clamped_vis != request.visibility
        return clamped_vis, was_clamped, max_vis

    @staticmethod
    def _extract_collection_names(
        workers: list[WorkerDefinition],
    ) -> list[str]:
        """kb-rag-filter D7: kb_id 워커는 KB scope가 지배 — 컬렉션 조회 제외."""
        names: list[str] = []
        for w in workers:
            if not w.tool_config or w.tool_config.get("kb_id"):
                continue
            if w.tool_config.get("collection_name"):
                names.append(w.tool_config["collection_name"])
        return names

    async def _resolve_kbs(
        self,
        workers: list[WorkerDefinition],
        request_id: str,
        user_id: str,
        viewer_role: str,
    ) -> dict[str, KnowledgeBase]:
        """kb-rag-filter D3: kb_id 수집 + 존재/읽기권한 검증.

        미존재 → ValueError(400), 읽기권한 없음 → PermissionError(403).
        """
        kb_ids = {
            w.tool_config["kb_id"]
            for w in workers
            if w.tool_config and w.tool_config.get("kb_id")
        }
        if not kb_ids:
            return {}
        if self._kb_repo is None:
            raise ValueError(
                "kb_id가 지정된 도구 설정에는 kb_repo 주입이 필요합니다"
            )
        role = (
            UserRole.ADMIN
            if viewer_role == UserRole.ADMIN.value
            else UserRole.USER
        )
        dept_ids = (
            []
            if role == UserRole.ADMIN
            else await self._resolve_department_ids(user_id, request_id)
        )
        kbs: dict[str, KnowledgeBase] = {}
        for kb_id in kb_ids:
            kb = await self._kb_repo.find_by_id(kb_id, request_id)
            if kb is None:
                raise ValueError(f"Knowledge base not found: {kb_id}")
            if not KnowledgeBasePolicy.can_read_ref(
                self._owner_ref(user_id), role, kb, dept_ids
            ):
                raise PermissionError(
                    f"No read access to knowledge base '{kb_id}'"
                )
            kbs[kb_id] = kb
        return kbs

    @staticmethod
    def _owner_ref(user_id: str | None) -> int | None:
        """user_id(str) → KB owner_id(int) 비교용. 비정수 형식은 소유자 불일치."""
        try:
            return int(user_id)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _canonicalize_kb_collections(
        workers: list[WorkerDefinition],
        kbs: dict[str, KnowledgeBase],
    ) -> None:
        """kb-rag-filter D1: kb_id 워커의 collection_name을 KB 물리 컬렉션으로 고정."""
        for w in workers:
            kb_id = w.tool_config.get("kb_id") if w.tool_config else None
            if kb_id:
                w.tool_config["collection_name"] = kbs[kb_id].collection_name

    async def _lookup_collection_scopes(
        self,
        collection_names: list[str],
        request_id: str,
    ) -> list[str]:
        scopes: list[str] = []
        for name in collection_names:
            perm = await self._perm_repo.find_by_collection_name(
                name, request_id
            )
            scopes.append(perm.scope.value if perm else "PERSONAL")
        return scopes

    async def _resolve_department_ids(
        self, user_id: str, request_id: str
    ) -> list[str]:
        """서브에이전트 가시성 검증용 부서 ID 목록. dept_repo 미주입 시 빈 목록."""
        if self._dept_repo is None:
            return []
        try:
            memberships = await self._dept_repo.find_departments_by_user(
                int(user_id), request_id
            )
        except (TypeError, ValueError):
            return []
        return [m.department_id for m in memberships]

    async def _ensure_reasoning_effort(
        self, effort: str | None, llm_model_id: str, request_id: str
    ) -> None:
        if effort is None:
            return
        model = await self._llm_model_repository.find_by_id(llm_model_id, request_id)
        if model is None:
            raise ValueError(f"LLM 모델을 찾을 수 없습니다: {llm_model_id}")
        ensure_effort_supported(effort, model)

    async def _resolve_llm_model_id(
        self, llm_model_id: str | None, request_id: str
    ) -> str:
        if llm_model_id:
            found = await self._llm_model_repository.find_by_id(
                llm_model_id, request_id
            )
            if found is None:
                raise ValueError(f"LLM 모델을 찾을 수 없습니다: {llm_model_id}")
            # image-generation-tool Design §4.2: 이미지 생성 모델은 에이전트 모델 불가
            LlmModelPolicy.require_chat_model(found)
            return found.id

        default = await self._llm_model_repository.find_default(request_id)
        if default is None:
            raise ValueError("기본 LLM 모델이 설정되지 않았습니다.")
        return default.id
