"""문서생성기 문서 유형 필수 — 생성·수정 UseCase + 라우터 매핑.

builder-doc-type-guard Design §6 (T-7, T-8, T-10).
"""
import pytest
from src.api.routes.agent_builder_router import save_error_http_exception
from src.application.agent_builder.schemas import UpdateAgentRequest
from src.domain.document_generator.exceptions import GenerationTypeRequiredError
from src.domain.document_generator.policies import GenerationTypeRequirementPolicy

from tests.application.agent_builder.test_create_agent_document_generation_type import (
    _make_use_case as _make_create_use_case,
)
from tests.application.agent_builder.test_create_agent_document_generation_type import (
    _request as _create_request,
)
from tests.application.agent_builder.test_create_agent_document_generation_type import (
    _type_request,
)
from tests.application.agent_builder.test_update_agent_tool_editing import (
    _make_agent,
    _tool,
)
from tests.application.agent_builder.test_update_agent_tool_editing import (
    _make_use_case as _make_update_use_case,
)

# ── T-7 생성 ──────────────────────────────────────────────────────────────


class TestCreateRequiresGenerationType:
    @pytest.mark.asyncio
    async def test_generator_without_type_rejected_before_save(self):
        use_case, repository, type_repo = _make_create_use_case()
        with pytest.raises(GenerationTypeRequiredError):
            await use_case.execute(_create_request(), "req")
        repository.save.assert_not_awaited()
        type_repo.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_catalog_notation_generator_also_rejected(self):
        use_case, repository, _ = _make_create_use_case()
        with pytest.raises(GenerationTypeRequiredError):
            await use_case.execute(
                _create_request(tool_ids=["internal:document_generator"]), "req"
            )
        repository.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_generator_with_type_saved(self):
        use_case, repository, type_repo = _make_create_use_case()
        await use_case.execute(
            _create_request(document_generation_type=_type_request()), "req"
        )
        repository.save.assert_awaited_once()
        type_repo.save.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_without_generator_unaffected(self):
        use_case, repository, _ = _make_create_use_case()
        await use_case.execute(_create_request(tool_ids=["excel_export"]), "req")
        repository.save.assert_awaited_once()


# ── T-8 수정 ──────────────────────────────────────────────────────────────


class TestUpdateRequiresGenerationTypeOnlyWhenNewlyAttached:
    @pytest.mark.asyncio
    async def test_existing_generator_agent_name_only_update_passes(self):
        """SC-5: 문서 유형 없이 저장된 기존 문서생성기 에이전트의 이름 수정."""
        agent = _make_agent([_tool("document_generator")])
        use_case, repository, _, _ = _make_update_use_case(agent)
        await use_case.execute(agent.id, UpdateAgentRequest(name="새 이름"), "req-1")
        repository.update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_existing_generator_same_tools_resent_passes(self):
        agent = _make_agent([_tool("document_generator")])
        use_case, repository, _, _ = _make_update_use_case(agent)
        await use_case.execute(
            agent.id,
            UpdateAgentRequest(tool_ids=["internal:document_generator"]),
            "req-1",
        )
        repository.update.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_newly_attached_generator_without_type_rejected(self):
        agent = _make_agent([_tool("tavily_search")])
        use_case, repository, _, _ = _make_update_use_case(agent)
        with pytest.raises(GenerationTypeRequiredError):
            await use_case.execute(
                agent.id,
                UpdateAgentRequest(
                    tool_ids=["internal:tavily_search", "internal:document_generator"]
                ),
                "req-1",
            )
        repository.update.assert_not_awaited()


# ── T-10 라우터 매핑 ──────────────────────────────────────────────────────


def test_router_maps_generation_type_required_to_422():
    with pytest.raises(GenerationTypeRequiredError) as exc:
        GenerationTypeRequirementPolicy.validate_create(["document_generator"], False)
    http = save_error_http_exception(exc.value)
    assert http.status_code == 422
    assert str(http.detail).startswith("GENERATION_TYPE_REQUIRED")
