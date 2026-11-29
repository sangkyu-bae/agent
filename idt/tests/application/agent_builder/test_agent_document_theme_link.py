"""에이전트 저장·조회의 문서 유형 ↔ 테마 연결 (document-theme Design §4.1·D12, 테스트 #13·#14)."""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.agent_builder.create_agent_use_case import CreateAgentUseCase
from src.application.agent_builder.get_agent_use_case import GetAgentUseCase
from src.application.agent_builder.schemas import (
    CreateAgentRequest,
    DocumentGenerationTypeRequest,
    DocumentSectionRequest,
    UpdateAgentRequest,
)
from src.application.agent_builder.update_agent_use_case import UpdateAgentUseCase
from src.application.document_theme.access_checker import ThemeLinkInfo
from src.domain.agent_builder.schemas import AgentDefinition, WorkerDefinition
from src.domain.document_generator.schemas import DocumentGenerationType, DocumentSection
from src.domain.document_theme.exceptions import ThemeNotUsableError
from src.domain.llm_model.entity import LlmModel

NOW = datetime.now(timezone.utc)


def _type_request(theme_id=None) -> DocumentGenerationTypeRequest:
    return DocumentGenerationTypeRequest(
        name="보고서", sections=[DocumentSectionRequest(title="개요")],
        output_format="pdf", mcp_html_to_doc_tool_id="mcp_h2d", theme_id=theme_id,
    )


def _checker(raise_unusable=False, info=None):
    checker = MagicMock()
    checker.ensure_usable = AsyncMock(
        side_effect=ThemeNotUsableError("theme_id: 사용할 수 없는 테마입니다")
        if raise_unusable else None
    )
    checker.describe = AsyncMock(return_value=info or ThemeLinkInfo(name="여신", available=True))
    return checker


def _gen_worker() -> WorkerDefinition:
    return WorkerDefinition(
        tool_id="document_generator", worker_id="document_generator_worker",
        description="문서생성기", sort_order=0,
        tool_config={"type_id": "old-type", "mcp_html_to_doc_tool_id": "mcp_h2d",
                     "output_format": "pdf"},
    )


def _agent() -> AgentDefinition:
    return AgentDefinition(
        id="agent-1", user_id="7", name="보고서봇", description="d",
        system_prompt="p", flow_hint="f", workers=[_gen_worker()],
        llm_model_id="model-1", status="active", created_at=NOW, updated_at=NOW,
    )


def _old_type(theme_id=None) -> DocumentGenerationType:
    return DocumentGenerationType(
        id="old-type", agent_id="agent-1", worker_id="document_generator_worker",
        name="구유형", description="", sections=[DocumentSection(title="개요")],
        output_format="pdf", status="active", created_at=NOW, updated_at=NOW,
        theme_id=theme_id,
    )


# ── Create ──────────────────────────────────────────────────────────────

def _create_uc(checker):
    repository = MagicMock()
    repository.save = AsyncMock(side_effect=lambda agent, rid: agent)
    llm_repo = MagicMock()
    llm_repo.find_default = AsyncMock(return_value=LlmModel(
        id="m", provider="openai", model_name="gpt-4o", display_name="GPT-4o",
        description=None, api_key_env="OPENAI_API_KEY", max_tokens=None,
        is_active=True, is_default=True, created_at=NOW, updated_at=NOW,
    ))
    type_repo = MagicMock()
    type_repo.save = AsyncMock(side_effect=lambda t, rid: t)
    uc = CreateAgentUseCase(
        repository=repository, llm_model_repository=llm_repo,
        perm_repo=MagicMock(find_by_collection_name=AsyncMock(return_value=None)),
        logger=MagicMock(), document_generation_type_repo=type_repo,
        theme_access_checker=checker,
    )
    return uc, repository, type_repo


def _create_request(theme_id):
    return CreateAgentRequest(
        user_request="보고서", name="보고서봇", user_id="7", system_prompt="p",
        tool_ids=["document_generator"],
        document_generation_type=_type_request(theme_id),
    )


class TestCreate:
    @pytest.mark.asyncio
    async def test_theme_checked_and_saved(self):
        checker = _checker()
        uc, _, type_repo = _create_uc(checker)
        await uc.execute(_create_request("theme-1"), "req")
        checker.ensure_usable.assert_awaited_once_with("theme-1", "7", "req")
        assert type_repo.save.call_args.args[0].theme_id == "theme-1"

    @pytest.mark.asyncio
    async def test_unusable_theme_rejected_before_agent_save(self):
        uc, repository, type_repo = _create_uc(_checker(raise_unusable=True))
        with pytest.raises(ThemeNotUsableError):
            await uc.execute(_create_request("theme-x"), "req")
        repository.save.assert_not_awaited()
        type_repo.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_no_theme_skips_check(self):
        checker = _checker()
        uc, _, type_repo = _create_uc(checker)
        await uc.execute(_create_request(None), "req")
        checker.ensure_usable.assert_not_awaited()
        assert type_repo.save.call_args.args[0].theme_id is None

    @pytest.mark.asyncio
    async def test_theme_without_checker_wiring_rejected(self):
        uc, _, _ = _create_uc(None)
        with pytest.raises(ValueError, match="테마"):
            await uc.execute(_create_request("theme-1"), "req")


# ── Update ──────────────────────────────────────────────────────────────

def _update_uc(checker, existing_theme_id=None):
    repository = MagicMock()
    repository.find_by_id = AsyncMock(return_value=_agent())
    repository.update = AsyncMock(side_effect=lambda a, rid: a)
    type_repo = MagicMock()
    type_repo.find_active_by_agent_worker = AsyncMock(return_value=_old_type(existing_theme_id))
    type_repo.save = AsyncMock(side_effect=lambda t, rid: t)
    type_repo.soft_delete = AsyncMock()
    uc = UpdateAgentUseCase(
        repository=repository, perm_repo=MagicMock(), logger=MagicMock(),
        document_generation_type_repo=type_repo, theme_access_checker=checker,
    )
    return uc, type_repo


class TestUpdate:
    @pytest.mark.asyncio
    async def test_new_theme_checked_with_viewer(self):
        checker = _checker()
        uc, type_repo = _update_uc(checker)
        await uc.execute(
            "agent-1", UpdateAgentRequest(document_generation_type=_type_request("theme-2")),
            "req", viewer_user_id="7",
        )
        checker.ensure_usable.assert_awaited_once_with("theme-2", "7", "req")
        assert type_repo.save.call_args.args[0].theme_id == "theme-2"

    @pytest.mark.asyncio
    async def test_unchanged_theme_is_not_rechecked(self):
        """연결 후 사용 불가가 된 테마라도 그대로 다시 저장하면 막지 않는다(실행 시 폴백)."""
        checker = _checker(raise_unusable=True)
        uc, type_repo = _update_uc(checker, existing_theme_id="theme-1")
        await uc.execute(
            "agent-1", UpdateAgentRequest(document_generation_type=_type_request("theme-1")),
            "req", viewer_user_id="7",
        )
        checker.ensure_usable.assert_not_awaited()
        assert type_repo.save.call_args.args[0].theme_id == "theme-1"

    @pytest.mark.asyncio
    async def test_unusable_new_theme_rejected(self):
        uc, type_repo = _update_uc(_checker(raise_unusable=True), existing_theme_id="theme-1")
        with pytest.raises(ThemeNotUsableError):
            await uc.execute(
                "agent-1",
                UpdateAgentRequest(document_generation_type=_type_request("theme-x")),
                "req", viewer_user_id="7",
            )
        type_repo.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_clearing_theme(self):
        checker = _checker()
        uc, type_repo = _update_uc(checker, existing_theme_id="theme-1")
        await uc.execute(
            "agent-1", UpdateAgentRequest(document_generation_type=_type_request(None)), "req",
        )
        checker.ensure_usable.assert_not_awaited()
        assert type_repo.save.call_args.args[0].theme_id is None


# ── Get ─────────────────────────────────────────────────────────────────

def _get_uc(checker, theme_id):
    repository = MagicMock()
    repository.find_by_id = AsyncMock(return_value=_agent())
    type_repo = MagicMock()
    type_repo.find_active_by_agent_worker = AsyncMock(return_value=_old_type(theme_id))
    return GetAgentUseCase(
        repository=repository, dept_repository=MagicMock(), logger=MagicMock(),
        document_generation_type_repo=type_repo, theme_access_checker=checker,
    )


class TestGet:
    @pytest.mark.asyncio
    async def test_theme_info_filled(self):
        checker = _checker(info=ThemeLinkInfo(name="여신", available=True))
        response = await _get_uc(checker, "theme-1").execute("agent-1", "req", viewer_user_id="7")
        info = response.document_generation_type
        assert info.theme_id == "theme-1"
        assert info.theme_name == "여신"
        assert info.theme_available is True
        checker.describe.assert_awaited_once_with("theme-1", "7", "req")

    @pytest.mark.asyncio
    async def test_deleted_theme_marked_unavailable(self):
        checker = _checker(info=ThemeLinkInfo(name="여신", available=False))
        response = await _get_uc(checker, "theme-1").execute("agent-1", "req", viewer_user_id="7")
        assert response.document_generation_type.theme_available is False

    @pytest.mark.asyncio
    async def test_no_theme(self):
        checker = _checker()
        response = await _get_uc(checker, None).execute("agent-1", "req", viewer_user_id="7")
        info = response.document_generation_type
        assert info.theme_id is None and info.theme_name is None
        assert info.theme_available is True
        checker.describe.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_viewer_defaults_to_owner(self):
        checker = _checker()
        await _get_uc(checker, "theme-1").execute("agent-1", "req")
        checker.describe.assert_awaited_once_with("theme-1", "7", "req")
