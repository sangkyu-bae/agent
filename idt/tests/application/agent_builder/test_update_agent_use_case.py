"""UpdateAgentUseCase 단위 테스트."""
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.agent_builder.schemas import (
    SubAgentConfigRequest,
    UpdateAgentRequest,
    UpdateAgentResponse,
)
from src.application.agent_builder.update_agent_use_case import UpdateAgentUseCase
from src.domain.agent_builder.schemas import AgentDefinition, WorkerDefinition
from src.domain.collection.permission_schemas import CollectionPermission, CollectionScope
from src.domain.knowledge_base.entities import KnowledgeBase


def _make_agent(
    status: str = "active",
    workers: list[WorkerDefinition] | None = None,
    user_id: str = "user-1",
) -> AgentDefinition:
    now = datetime.now(timezone.utc)
    return AgentDefinition(
        id=str(uuid.uuid4()),
        user_id=user_id,
        name="원래 이름",
        description="설명",
        system_prompt="원래 프롬프트",
        flow_hint="힌트",
        workers=(
            workers
            if workers is not None
            else [WorkerDefinition("tavily_search", "search_worker", "검색", 0)]
        ),
        llm_model_id="model-1",
        status=status,
        created_at=now,
        updated_at=now,
    )


def _make_use_case(
    agent: AgentDefinition | None = None,
    perm_by_name: dict[str, CollectionPermission] | None = None,
    kb_by_id: dict[str, KnowledgeBase] | None = None,
    with_kb_repo: bool = True,
    llm_models: dict[str, object] | None = None,
    with_llm_repo: bool = False,
):
    repository = MagicMock()
    perm_repo = MagicMock()
    logger = MagicMock()
    _agent = agent or _make_agent()
    repository.find_by_id = AsyncMock(return_value=_agent)
    repository.update = AsyncMock(return_value=_agent)

    async def _find_perm(name, req_id):
        if perm_by_name:
            return perm_by_name.get(name)
        return None

    perm_repo.find_by_collection_name = AsyncMock(side_effect=_find_perm)

    kb_repo = None
    if with_kb_repo:
        kb_repo = MagicMock()

        async def _find_kb(kb_id, req_id):
            return (kb_by_id or {}).get(kb_id)

        kb_repo.find_by_id = AsyncMock(side_effect=_find_kb)

    llm_model_repo = None
    if with_llm_repo or llm_models is not None:
        llm_model_repo = MagicMock()

        async def _find_model(model_id, req_id):
            return (llm_models or {}).get(model_id)

        llm_model_repo.find_by_id = AsyncMock(side_effect=_find_model)

    use_case = UpdateAgentUseCase(
        repository=repository, perm_repo=perm_repo, logger=logger,
        kb_repo=kb_repo, llm_model_repo=llm_model_repo,
    )
    return use_case, repository, _agent


class TestUpdateAgentUseCase:
    @pytest.mark.asyncio
    async def test_execute_updates_system_prompt(self):
        use_case, _, agent = _make_use_case()
        request = UpdateAgentRequest(system_prompt="새 프롬프트")
        result = await use_case.execute(agent.id, request, "req-1")
        assert isinstance(result, UpdateAgentResponse)
        assert result.system_prompt == "새 프롬프트"

    @pytest.mark.asyncio
    async def test_execute_updates_name(self):
        use_case, _, agent = _make_use_case()
        request = UpdateAgentRequest(name="새 이름")
        result = await use_case.execute(agent.id, request, "req-1")
        assert result.name == "새 이름"

    @pytest.mark.asyncio
    async def test_execute_raises_not_found_when_agent_missing(self):
        use_case, repository, _ = _make_use_case()
        repository.find_by_id = AsyncMock(return_value=None)
        request = UpdateAgentRequest(system_prompt="새 프롬프트")
        with pytest.raises(ValueError, match="찾을 수 없"):
            await use_case.execute("non-existent", request, "req-1")

    @pytest.mark.asyncio
    async def test_execute_raises_for_inactive_agent(self):
        inactive_agent = _make_agent(status="inactive")
        use_case, _, _ = _make_use_case(agent=inactive_agent)
        request = UpdateAgentRequest(system_prompt="새 프롬프트")
        with pytest.raises(ValueError, match="비활성화"):
            await use_case.execute(inactive_agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_execute_calls_repository_update(self):
        use_case, repository, agent = _make_use_case()
        request = UpdateAgentRequest(system_prompt="새 프롬프트")
        await use_case.execute(agent.id, request, "req-1")
        repository.update.assert_awaited_once()


class TestUpdateSubAgents:
    def _make_parent(self) -> AgentDefinition:
        now = datetime.now(timezone.utc)
        return AgentDefinition(
            id="parent-1",
            user_id="user-1",
            name="부모",
            description="설명",
            system_prompt="프롬프트",
            flow_hint="힌트",
            workers=[WorkerDefinition("tavily_search", "search_worker", "검색", 0)],
            llm_model_id="model-1",
            status="active",
            created_at=now,
            updated_at=now,
        )

    def _make_sub(self, visibility: str = "public") -> AgentDefinition:
        now = datetime.now(timezone.utc)
        return AgentDefinition(
            id="sub-1",
            user_id="other",
            name="서브봇",
            description="서브 설명",
            system_prompt="프롬프트",
            flow_hint="힌트",
            workers=[WorkerDefinition("tavily_search", "w0", "검색", 0)],
            llm_model_id="model-1",
            status="active",
            visibility=visibility,
            created_at=now,
            updated_at=now,
        )

    def _make_use_case(self, parent, sub):
        repository = MagicMock()
        perm_repo = MagicMock()
        logger = MagicMock()
        by_id = {parent.id: parent, sub.id: sub}

        async def _find(agent_id, req_id):
            return by_id.get(agent_id)

        repository.find_by_id = AsyncMock(side_effect=_find)
        repository.update = AsyncMock(side_effect=lambda a, r: a)
        perm_repo.find_by_collection_name = AsyncMock(return_value=None)
        use_case = UpdateAgentUseCase(
            repository=repository, perm_repo=perm_repo, logger=logger
        )
        return use_case, repository, parent

    @pytest.mark.asyncio
    async def test_adds_public_sub_agent_keeps_tools(self):
        parent, sub = self._make_parent(), self._make_sub("public")
        use_case, _, agent = self._make_use_case(parent, sub)
        request = UpdateAgentRequest(
            sub_agent_configs=[SubAgentConfigRequest(ref_agent_id="sub-1")]
        )
        await use_case.execute("parent-1", request, "req-1", viewer_user_id="user-1")
        tool_workers = [w for w in agent.workers if w.worker_type == "tool"]
        sub_workers = [w for w in agent.workers if w.worker_type == "sub_agent"]
        assert len(tool_workers) == 1
        assert len(sub_workers) == 1
        assert sub_workers[0].ref_agent_id == "sub-1"

    @pytest.mark.asyncio
    async def test_empty_list_removes_all_sub_agents(self):
        parent = self._make_parent()
        parent.workers.append(
            WorkerDefinition(
                "sub_agent_x", "sub_x", "서브", 1,
                worker_type="sub_agent", ref_agent_id="sub-1",
            )
        )
        use_case, _, agent = self._make_use_case(parent, self._make_sub())
        request = UpdateAgentRequest(sub_agent_configs=[])
        await use_case.execute("parent-1", request, "req-1", viewer_user_id="user-1")
        assert all(w.worker_type == "tool" for w in agent.workers)

    @pytest.mark.asyncio
    async def test_none_leaves_sub_agents_untouched(self):
        parent = self._make_parent()
        parent.workers.append(
            WorkerDefinition(
                "sub_agent_x", "sub_x", "서브", 1,
                worker_type="sub_agent", ref_agent_id="sub-1",
            )
        )
        use_case, _, agent = self._make_use_case(parent, self._make_sub())
        request = UpdateAgentRequest(name="새 이름")
        await use_case.execute("parent-1", request, "req-1", viewer_user_id="user-1")
        assert any(w.worker_type == "sub_agent" for w in agent.workers)

    @pytest.mark.asyncio
    async def test_private_other_user_sub_agent_denied(self):
        parent, sub = self._make_parent(), self._make_sub("private")
        use_case, _, _ = self._make_use_case(parent, sub)
        request = UpdateAgentRequest(
            sub_agent_configs=[SubAgentConfigRequest(ref_agent_id="sub-1")]
        )
        with pytest.raises(PermissionError):
            await use_case.execute(
                "parent-1", request, "req-1", viewer_user_id="user-1"
            )


class TestUpdateVisibilityScope:
    def _make_rag_agent(
        self, visibility: str = "private", collection_name: str = "docs"
    ) -> AgentDefinition:
        now = datetime.now(timezone.utc)
        return AgentDefinition(
            id=str(uuid.uuid4()),
            user_id="user-1",
            name="RAG 에이전트",
            description="설명",
            system_prompt="프롬프트",
            flow_hint="힌트",
            workers=[
                WorkerDefinition(
                    "internal_document_search", "rag_worker", "RAG", 0,
                    tool_config={"collection_name": collection_name},
                ),
            ],
            llm_model_id="model-1",
            status="active",
            visibility=visibility,
            created_at=now,
            updated_at=now,
        )

    @pytest.mark.asyncio
    async def test_visibility_change_exceeding_scope_raises(self):
        agent = self._make_rag_agent(visibility="private", collection_name="my-docs")
        perm = CollectionPermission(
            collection_name="my-docs", owner_id=1, scope=CollectionScope.PERSONAL,
        )
        use_case, _, _ = _make_use_case(
            agent=agent, perm_by_name={"my-docs": perm}
        )
        request = UpdateAgentRequest(visibility="public")
        with pytest.raises(ValueError, match="최대 허용"):
            await use_case.execute(agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_visibility_change_within_scope_succeeds(self):
        agent = self._make_rag_agent(visibility="private", collection_name="pub-docs")
        perm = CollectionPermission(
            collection_name="pub-docs", owner_id=1, scope=CollectionScope.PUBLIC,
        )
        use_case, _, _ = _make_use_case(
            agent=agent, perm_by_name={"pub-docs": perm}
        )
        request = UpdateAgentRequest(visibility="public")
        result = await use_case.execute(agent.id, request, "req-1")
        assert isinstance(result, UpdateAgentResponse)

    @pytest.mark.asyncio
    async def test_no_visibility_change_skips_scope_check(self):
        agent = self._make_rag_agent(visibility="public", collection_name="my-docs")
        perm = CollectionPermission(
            collection_name="my-docs", owner_id=1, scope=CollectionScope.PERSONAL,
        )
        use_case, _, _ = _make_use_case(
            agent=agent, perm_by_name={"my-docs": perm}
        )
        request = UpdateAgentRequest(name="새 이름")
        result = await use_case.execute(agent.id, request, "req-1")
        assert result.name == "새 이름"


class TestUpdateVisibilityKbScope:
    """kb-rag-filter D7 — kb_id 워커의 KB scope가 visibility 변경을 제한."""

    def _make_kb_agent(self, kb_id: str = "kb-1") -> AgentDefinition:
        # user_id "1" == 테스트 KB 기본 owner_id(1) — 소유자 정상 흐름 재현
        return _make_agent(user_id="1", workers=[
            WorkerDefinition(
                "internal_document_search", "rag_worker", "RAG", 0,
                # 생성 시 canonicalize된 상태 재현 (D1)
                tool_config={"kb_id": kb_id, "collection_name": "admin-coll"},
            ),
        ])

    @staticmethod
    def _make_kb(
        scope: CollectionScope, owner_id: int = 1
    ) -> KnowledgeBase:
        return KnowledgeBase(
            id="kb-1", name="테스트 KB", owner_id=owner_id,
            scope=scope, collection_name="admin-coll",
        )

    @pytest.mark.asyncio
    async def test_personal_kb_blocks_public_visibility(self):
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(
            agent=agent, kb_by_id={"kb-1": self._make_kb(CollectionScope.PERSONAL)}
        )
        request = UpdateAgentRequest(visibility="public")
        with pytest.raises(ValueError, match="최대 허용"):
            await use_case.execute(agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_t11_too_narrow_error_lists_kbs_for_the_publish_modal(self):
        """kb-scope-publish-sync §4.3 — ValueError 이면서 KB 목록·필요 범위를 싣는다."""
        from src.domain.knowledge_base.errors import KbScopeTooNarrowError

        agent = self._make_kb_agent()
        agent.department_id = "dept-1"
        use_case, _, _ = _make_use_case(
            agent=agent, kb_by_id={"kb-1": self._make_kb(CollectionScope.PERSONAL)}
        )
        request = UpdateAgentRequest(visibility="department")
        with pytest.raises(KbScopeTooNarrowError) as exc:
            await use_case.execute(agent.id, request, "req-1")
        e = exc.value
        assert "최대 허용: 'private'" in str(e)
        assert (e.requested, e.max_visibility, e.required_scope) == (
            "department", "private", "DEPARTMENT",
        )
        assert e.target_department_id == "dept-1"
        assert e.kbs == [{"kb_id": "kb-1", "name": "테스트 KB",
                          "scope": "PERSONAL", "can_change": True}]

    @pytest.mark.asyncio
    async def test_t11_other_users_kb_cannot_change(self):
        from src.domain.knowledge_base.errors import KbScopeTooNarrowError

        agent = self._make_kb_agent()
        kb = self._make_kb(CollectionScope.DEPARTMENT, owner_id=99)
        kb.department_id = "dept-9"
        use_case, _, _ = _make_use_case(agent=agent, kb_by_id={"kb-1": kb})
        use_case._dept_repo = MagicMock()
        use_case._dept_repo.find_departments_by_user = AsyncMock(
            return_value=[MagicMock(department_id="dept-9")]
        )
        with pytest.raises(KbScopeTooNarrowError) as exc:
            await use_case.execute(agent.id, UpdateAgentRequest(visibility="public"), "r")
        assert exc.value.kbs[0]["can_change"] is False
        assert exc.value.target_department_id is None

    @pytest.mark.asyncio
    async def test_t11_collection_worker_keeps_the_plain_error(self):
        """kb_id 없는 컬렉션 워커 때문에 막히면 기존 ValueError 문자열 그대로(범위 밖)."""
        from src.domain.knowledge_base.errors import KbScopeTooNarrowError

        agent = _make_agent(user_id="1", workers=[
            WorkerDefinition("internal_document_search", "rag_worker", "RAG", 0,
                             tool_config={"collection_name": "private-coll"}),
        ])
        use_case, _, _ = _make_use_case(agent=agent)
        with pytest.raises(ValueError, match="최대 허용") as exc:
            await use_case.execute(agent.id, UpdateAgentRequest(visibility="public"), "r")
        assert not isinstance(exc.value, KbScopeTooNarrowError)

    @pytest.mark.asyncio
    async def test_public_kb_allows_public_visibility(self):
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(
            agent=agent, kb_by_id={"kb-1": self._make_kb(CollectionScope.PUBLIC)}
        )
        request = UpdateAgentRequest(visibility="public")
        result = await use_case.execute(agent.id, request, "req-1")
        assert isinstance(result, UpdateAgentResponse)

    @pytest.mark.asyncio
    async def test_kb_worker_collection_not_looked_up(self):
        """D7: canonicalize된 물리 컬렉션(admin-coll)은 perm 조회 제외."""
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(
            agent=agent, kb_by_id={"kb-1": self._make_kb(CollectionScope.PUBLIC)}
        )
        request = UpdateAgentRequest(visibility="public")
        await use_case.execute(agent.id, request, "req-1")
        use_case._perm_repo.find_by_collection_name.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_kb_raises(self):
        agent = self._make_kb_agent(kb_id="kb-gone")
        use_case, _, _ = _make_use_case(agent=agent, kb_by_id={})
        request = UpdateAgentRequest(visibility="public")
        with pytest.raises(ValueError, match="Knowledge base not found"):
            await use_case.execute(agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_kb_worker_without_repo_raises(self):
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(agent=agent, with_kb_repo=False)
        request = UpdateAgentRequest(visibility="public")
        with pytest.raises(ValueError, match="kb_repo"):
            await use_case.execute(agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_other_users_personal_kb_raises_permission_error(self):
        """D3(Act-1 G1): 타인 PERSONAL KB 참조 상태의 visibility 변경 → 403."""
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(
            agent=agent,
            kb_by_id={
                "kb-1": self._make_kb(CollectionScope.PERSONAL, owner_id=2)
            },
        )
        request = UpdateAgentRequest(visibility="private")
        with pytest.raises(PermissionError, match="No read access"):
            await use_case.execute(agent.id, request, "req-1")

    @pytest.mark.asyncio
    async def test_admin_can_reference_other_users_personal_kb(self):
        """D3(Act-1 G1): admin은 타인 KB 참조 허용 — scope clamp은 별도."""
        agent = self._make_kb_agent()
        use_case, _, _ = _make_use_case(
            agent=agent,
            kb_by_id={
                "kb-1": self._make_kb(CollectionScope.PERSONAL, owner_id=2)
            },
        )
        request = UpdateAgentRequest(visibility="private")
        result = await use_case.execute(
            agent.id, request, "req-1", viewer_role="admin"
        )
        assert isinstance(result, UpdateAgentResponse)


class TestUpdateLlmModel:
    """agent-builder-edit-mapping FR-5: 수정 시 모델 변경 (None=무변경)."""

    @pytest.mark.asyncio
    async def test_llm_model_id_none_leaves_model_unchanged(self):
        use_case, _, agent = _make_use_case(with_llm_repo=True)
        original = agent.llm_model_id
        await use_case.execute(agent.id, UpdateAgentRequest(name="x"), "req-1")
        assert agent.llm_model_id == original

    @pytest.mark.asyncio
    async def test_valid_llm_model_id_updates_agent(self):
        found = MagicMock()
        found.id = "model-2"
        use_case, repository, agent = _make_use_case(
            llm_models={"model-2": found}
        )
        request = UpdateAgentRequest(llm_model_id="model-2")
        await use_case.execute(agent.id, request, "req-1")
        assert agent.llm_model_id == "model-2"
        repository.update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_unknown_llm_model_id_raises(self):
        use_case, repository, agent = _make_use_case(llm_models={})
        request = UpdateAgentRequest(llm_model_id="ghost-model")
        with pytest.raises(ValueError, match="LLM 모델을 찾을 수 없습니다"):
            await use_case.execute(agent.id, request, "req-1")
        repository.update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_llm_model_id_without_repo_raises(self):
        use_case, _, agent = _make_use_case(with_llm_repo=False)
        request = UpdateAgentRequest(llm_model_id="model-2")
        with pytest.raises(ValueError, match="llm_model_repo"):
            await use_case.execute(agent.id, request, "req-1")


class TestUpdateAgentImageGenerationRevalidation:
    """image-generation-tool G-I4: 이미지 모델 재검증은 설정을 바꿀 때만 (Plan §6.3)."""

    def _agent_with_image_worker(self) -> AgentDefinition:
        config = {
            "llm_model_id": "img-gone",
            "default_size": "1024x1024",
            "quality": "standard",
        }
        return _make_agent(
            workers=[
                WorkerDefinition(
                    tool_id="image_generate", worker_id="image_generate_worker",
                    description="이미지", sort_order=0, tool_config=config,
                ),
            ],
        )

    @pytest.mark.asyncio
    async def test_unrelated_update_passes_even_if_image_model_is_gone(self):
        # 이미지 모델이 삭제·비활성화돼도 이름만 바꾸는 수정은 막히지 않는다
        use_case, repository, agent = _make_use_case(
            agent=self._agent_with_image_worker(), llm_models={},
        )
        request = UpdateAgentRequest(name="새 이름")
        result = await use_case.execute(agent.id, request, "req-1")
        assert result.name == "새 이름"
        repository.update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_changing_image_config_still_validates_model(self):
        from src.application.agent_builder.schemas import ImageGenerationConfigRequest

        use_case, repository, agent = _make_use_case(
            agent=self._agent_with_image_worker(), llm_models={},
        )
        request = UpdateAgentRequest(
            image_generation=ImageGenerationConfigRequest(
                llm_model_id="img-gone", default_size="1024x1024", quality="standard",
            ),
        )
        with pytest.raises(ValueError, match="IMAGE_MODEL_INVALID"):
            await use_case.execute(agent.id, request, "req-1")
        repository.update.assert_not_awaited()


class TestUpdateAgentSkillSync:
    """agent-skill-toggle: 수정 시점 부착 스킬 동기화."""

    @pytest.mark.asyncio
    async def test_skill_ids_none_skips_sync(self):
        use_case, _, agent = _make_use_case()
        use_case._skill_sync = MagicMock()
        use_case._skill_sync.sync = AsyncMock()
        await use_case.execute(agent.id, UpdateAgentRequest(name="x"), "req-1")
        use_case._skill_sync.sync.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_skill_ids_empty_triggers_sync(self):
        use_case, _, agent = _make_use_case()
        use_case._skill_sync = MagicMock()
        use_case._skill_sync.sync = AsyncMock()
        await use_case.execute(
            agent.id, UpdateAgentRequest(skill_ids=[]), "req-1",
            viewer_user_id="user-1",
        )
        use_case._skill_sync.sync.assert_awaited_once()
        assert use_case._skill_sync.sync.call_args.args[1] == []

    @pytest.mark.asyncio
    async def test_skill_ids_list_triggers_sync(self):
        use_case, _, agent = _make_use_case()
        use_case._skill_sync = MagicMock()
        use_case._skill_sync.sync = AsyncMock()
        await use_case.execute(
            agent.id, UpdateAgentRequest(skill_ids=["s1", "s2"]), "req-1",
            viewer_user_id="user-1", viewer_role="user",
        )
        use_case._skill_sync.sync.assert_awaited_once()
        assert use_case._skill_sync.sync.call_args.args[1] == ["s1", "s2"]


class TestUpdateAgentTokenLimit:
    """agent-token-limit D4/D5 — update 경로 전달 (Plan SC: SC-2)."""

    @pytest.mark.asyncio
    async def test_token_limit_updated(self):
        use_case, repository, agent = _make_use_case()
        request = UpdateAgentRequest(token_limit=65000)
        await use_case.execute(agent.id, request, "req-1")
        assert agent.token_limit == 65000

    @pytest.mark.asyncio
    async def test_none_keeps_token_limit(self):
        agent = _make_agent()
        agent.token_limit = 77000
        use_case, _, _ = _make_use_case(agent=agent)
        request = UpdateAgentRequest(name="새 이름")
        await use_case.execute(agent.id, request, "req-1")
        assert agent.token_limit == 77000


class TestUpdateReasoningEffort:
    """agent-reasoning-effort §4.2 — 생략=무변경, null=해제, 모델 기준 검증 (T11)."""

    @staticmethod
    def _model(name: str, provider: str = "anthropic"):
        found = MagicMock()
        found.id = "model-1"
        found.provider = provider
        found.model_name = name
        found.base_url = None
        return found

    @pytest.mark.asyncio
    async def test_omitted_keeps_value(self):
        use_case, _, agent = _make_use_case(with_llm_repo=True)
        agent.reasoning_effort = "low"
        await use_case.execute(agent.id, UpdateAgentRequest(name="x"), "req-1")
        assert agent.reasoning_effort == "low"

    @pytest.mark.asyncio
    async def test_explicit_null_clears(self):
        use_case, _, agent = _make_use_case(with_llm_repo=True)
        agent.reasoning_effort = "low"
        request = UpdateAgentRequest(reasoning_effort=None)
        await use_case.execute(agent.id, request, "req-1")
        assert agent.reasoning_effort is None

    @pytest.mark.asyncio
    async def test_supported_value_set(self):
        use_case, repository, agent = _make_use_case(
            llm_models={"model-1": self._model("claude-sonnet-5-5")}
        )
        request = UpdateAgentRequest(reasoning_effort="xhigh")
        result = await use_case.execute(agent.id, request, "req-1")
        assert agent.reasoning_effort == "xhigh"
        assert result.reasoning_effort == "xhigh"
        repository.update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_unsupported_value_raises(self):
        from src.domain.llm.reasoning_effort_policy import (
            ReasoningEffortNotSupportedError,
        )

        use_case, repository, agent = _make_use_case(
            llm_models={"model-1": self._model("claude-sonnet-4-6")}
        )
        request = UpdateAgentRequest(reasoning_effort="xhigh")
        with pytest.raises(ReasoningEffortNotSupportedError):
            await use_case.execute(agent.id, request, "req-1")
        repository.update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_model_change_invalidating_stored_value_raises(self):
        from src.domain.llm.reasoning_effort_policy import (
            ReasoningEffortNotSupportedError,
        )

        gpt4o = self._model("gpt-4o", provider="openai")
        gpt4o.id = "model-2"
        use_case, repository, agent = _make_use_case(llm_models={"model-2": gpt4o})
        agent.reasoning_effort = "low"
        request = UpdateAgentRequest(llm_model_id="model-2")
        with pytest.raises(ReasoningEffortNotSupportedError):
            await use_case.execute(agent.id, request, "req-1")
        repository.update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_model_change_with_null_effort_ok(self):
        gpt4o = self._model("gpt-4o", provider="openai")
        gpt4o.id = "model-2"
        use_case, _, agent = _make_use_case(llm_models={"model-2": gpt4o})
        agent.reasoning_effort = "low"
        request = UpdateAgentRequest(llm_model_id="model-2", reasoning_effort=None)
        await use_case.execute(agent.id, request, "req-1")
        assert agent.llm_model_id == "model-2"
        assert agent.reasoning_effort is None
