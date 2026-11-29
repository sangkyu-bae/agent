"""Application 테스트: document_theme CRUD UseCase (Design §4·§6, 테스트 #11)."""
import base64
import dataclasses
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.document_theme.create_document_theme_use_case import (
    CreateDocumentThemeUseCase,
)
from src.application.document_theme.delete_document_theme_use_case import (
    DeleteDocumentThemeUseCase,
)
from src.application.document_theme.get_document_theme_use_case import (
    GetDocumentThemeUseCase,
)
from src.application.document_theme.list_document_themes_use_case import (
    ListDocumentThemesUseCase,
)
from src.application.document_theme.schemas import (
    CreateDocumentThemeRequest,
    UpdateDocumentThemeRequest,
)
from src.application.document_theme.update_document_theme_use_case import (
    UpdateDocumentThemeUseCase,
)
from src.domain.document_theme.exceptions import (
    DocumentThemeNotFoundError,
    InvalidThemeLogoError,
    InvalidThemeSpecError,
)
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.schemas import DocumentTheme, ThemeSpec, ThemeVisibility

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
PNG_URL = "data:image/png;base64," + base64.b64encode(PNG).decode()


def _theme(**overrides) -> DocumentTheme:
    base = dict(
        id="theme-1", user_id="1", name="여신 보고서", description="",
        spec=ThemeSpec.default(), logo=PNG, logo_mime="image/png",
        visibility=ThemeVisibility.PRIVATE, department_id=None, status="active",
        created_at=datetime(2026, 11, 27), updated_at=datetime(2026, 11, 27),
    )
    base.update(overrides)
    return DocumentTheme(**base)


def _repo(theme: DocumentTheme | None = None, usage: int = 0):
    repo = AsyncMock(spec=DocumentThemeRepositoryInterface)
    repo.save.side_effect = lambda t, rid: t
    repo.update.side_effect = lambda t, rid: t
    repo.find_by_id.return_value = theme
    repo.count_usage.return_value = usage
    repo.count_usage_bulk.side_effect = lambda ids, rid: {i: usage for i in ids}
    return repo


def _dept_repo(dept_ids=None):
    repo = MagicMock()
    rows = [MagicMock(department_id=d) for d in (dept_ids or [])]
    repo.find_departments_by_user = AsyncMock(return_value=rows)
    return repo


# ── Create ──────────────────────────────────────────────────────────────

class TestCreate:
    def _uc(self, repo, dept_ids=("d1",)):
        return CreateDocumentThemeUseCase(
            repository=repo, dept_repo=_dept_repo(list(dept_ids)),
            logger=MagicMock(), logo_max_kb=200,
        )

    @pytest.mark.asyncio
    async def test_department_must_be_owners_department(self):
        """G-4: 소속되지 않은 부서로는 공개할 수 없다."""
        repo = _repo()
        with pytest.raises(ValueError, match="department_id"):
            await self._uc(repo, dept_ids=["d1"]).execute(
                CreateDocumentThemeRequest(name="x", visibility="department", department_id="d9"),
                "1", "req",
            )
        repo.save.assert_not_awaited()
        await self._uc(repo, dept_ids=["d1"]).execute(
            CreateDocumentThemeRequest(name="x", visibility="department", department_id="d1"),
            "1", "req",
        )
        repo.save.assert_awaited_once()

    def test_name_max_length_matches_policy(self):
        """G-10: 요청 스키마 상한을 정책(100자)과 맞춘다."""
        from pydantic import ValidationError

        CreateDocumentThemeRequest(name="가" * 100)
        with pytest.raises(ValidationError):
            CreateDocumentThemeRequest(name="가" * 101)
        with pytest.raises(ValidationError):
            UpdateDocumentThemeRequest(name="가" * 101)

    @pytest.mark.asyncio
    async def test_creates_with_cleaned_spec_and_logo(self):
        repo = _repo()
        req = CreateDocumentThemeRequest(
            name="여신 보고서",
            spec={"color_heading": "#1f3864", "header_text": "대외비"},
            logo_data_url=PNG_URL,
        )
        detail = await self._uc(repo).execute(req, "1", "req")
        saved = repo.save.call_args.args[0]
        assert saved.user_id == "1"
        assert saved.spec.color_heading == "#1F3864"           # 정규화
        assert saved.spec.body_size_pt == ThemeSpec.default().body_size_pt  # 기본값 채움
        assert saved.logo == PNG and saved.logo_mime == "image/png"
        assert detail.logo_data_url == PNG_URL
        assert detail.can_edit and detail.can_delete
        assert detail.usage_count == 0
        assert detail.spec["header_text"] == "대외비"

    @pytest.mark.asyncio
    async def test_empty_spec_means_default(self):
        repo = _repo()
        await self._uc(repo).execute(CreateDocumentThemeRequest(name="기본"), "1", "req")
        assert repo.save.call_args.args[0].spec == ThemeSpec.default()

    @pytest.mark.asyncio
    async def test_invalid_spec_rejected_before_save(self):
        repo = _repo()
        with pytest.raises(InvalidThemeSpecError):
            await self._uc(repo).execute(
                CreateDocumentThemeRequest(name="x", spec={"body_size_pt": 30}), "1", "req"
            )
        repo.save.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_invalid_logo_rejected(self):
        with pytest.raises(InvalidThemeLogoError):
            await self._uc(_repo()).execute(
                CreateDocumentThemeRequest(name="x", logo_data_url="data:image/gif;base64,R0lG"),
                "1", "req",
            )

    @pytest.mark.asyncio
    async def test_department_visibility_requires_department(self):
        with pytest.raises(ValueError):
            await self._uc(_repo()).execute(
                CreateDocumentThemeRequest(name="x", visibility="department"), "1", "req"
            )

    @pytest.mark.asyncio
    async def test_blank_name_rejected(self):
        with pytest.raises(ValueError):
            await self._uc(_repo()).execute(CreateDocumentThemeRequest(name=" "), "1", "req")


# ── Update ──────────────────────────────────────────────────────────────

class TestUpdate:
    def _uc(self, repo, dept_ids=None):
        return UpdateDocumentThemeUseCase(
            repository=repo, dept_repo=_dept_repo(dept_ids), logger=MagicMock(), logo_max_kb=200,
        )

    @pytest.mark.asyncio
    async def test_owner_updates_fields(self):
        repo = _repo(_theme(), usage=2)
        detail = await self._uc(repo).execute(
            "theme-1",
            UpdateDocumentThemeRequest(name="새 이름", spec={"color_accent": "#00aa00"}),
            "1", "user", "req",
        )
        updated = repo.update.call_args.args[0]
        assert updated.name == "새 이름"
        assert updated.spec.color_accent == "#00AA00"
        assert updated.logo == PNG                       # 키 없음 → 로고 유지
        assert detail.usage_count == 2

    @pytest.mark.asyncio
    async def test_spec_update_replaces_whole_spec_from_partial(self):
        """spec은 부분 dict도 기본값 기준으로 복원한다 — 화면은 항상 전체 spec을 보낸다."""
        theme = _theme(spec=dataclasses.replace(ThemeSpec.default(), header_text="기존"))
        repo = _repo(theme)
        await self._uc(repo).execute(
            "theme-1", UpdateDocumentThemeRequest(spec={"footer_text": "새 바닥글"}),
            "1", "user", "req",
        )
        spec = repo.update.call_args.args[0].spec
        assert spec.footer_text == "새 바닥글"
        assert spec.header_text == ""

    @pytest.mark.asyncio
    async def test_logo_null_removes_logo(self):
        repo = _repo(_theme())
        await self._uc(repo).execute(
            "theme-1", UpdateDocumentThemeRequest(logo_data_url=None), "1", "user", "req",
        )
        updated = repo.update.call_args.args[0]
        assert updated.logo is None and updated.logo_mime is None

    @pytest.mark.asyncio
    async def test_logo_value_replaces(self):
        repo = _repo(_theme(logo=None, logo_mime=None))
        await self._uc(repo).execute(
            "theme-1", UpdateDocumentThemeRequest(logo_data_url=PNG_URL), "1", "user", "req",
        )
        assert repo.update.call_args.args[0].logo == PNG

    @pytest.mark.asyncio
    async def test_non_owner_with_access_gets_permission_error(self):
        repo = _repo(_theme(visibility=ThemeVisibility.PUBLIC))
        with pytest.raises(PermissionError):
            await self._uc(repo).execute(
                "theme-1", UpdateDocumentThemeRequest(name="x"), "2", "user", "req",
            )
        repo.update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_non_owner_without_access_gets_not_found(self):
        repo = _repo(_theme())
        with pytest.raises(DocumentThemeNotFoundError):
            await self._uc(repo).execute(
                "theme-1", UpdateDocumentThemeRequest(name="x"), "2", "user", "req",
            )

    @pytest.mark.asyncio
    async def test_deleted_or_missing_is_not_found(self):
        for theme in (None, _theme(status="deleted")):
            with pytest.raises(DocumentThemeNotFoundError):
                await self._uc(_repo(theme)).execute(
                    "theme-1", UpdateDocumentThemeRequest(name="x"), "1", "user", "req",
                )

    @pytest.mark.asyncio
    async def test_department_must_be_owners_department(self):
        """G-4: 수정으로도 소속되지 않은 부서로 공개할 수 없다."""
        repo = _repo(_theme())
        with pytest.raises(ValueError, match="department_id"):
            await self._uc(repo, dept_ids=["d1"]).execute(
                "theme-1",
                UpdateDocumentThemeRequest(visibility="department", department_id="d9"),
                "1", "user", "req",
            )
        repo.update.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_switch_to_department_requires_department(self):
        with pytest.raises(ValueError):
            await self._uc(_repo(_theme())).execute(
                "theme-1", UpdateDocumentThemeRequest(visibility="department"),
                "1", "user", "req",
            )


# ── Delete ──────────────────────────────────────────────────────────────

class TestDelete:
    def _uc(self, repo, dept_ids=None):
        return DeleteDocumentThemeUseCase(
            repository=repo, dept_repo=_dept_repo(dept_ids), logger=MagicMock()
        )

    @pytest.mark.asyncio
    async def test_owner_deletes(self):
        repo = _repo(_theme())
        await self._uc(repo).execute("theme-1", "1", "user", "req")
        repo.soft_delete.assert_awaited_once_with("theme-1", "req")

    @pytest.mark.asyncio
    async def test_admin_deletes_others_public(self):
        repo = _repo(_theme(visibility=ThemeVisibility.PUBLIC))
        await self._uc(repo).execute("theme-1", "9", "admin", "req")
        repo.soft_delete.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_other_user_forbidden_when_visible(self):
        repo = _repo(_theme(visibility=ThemeVisibility.PUBLIC))
        with pytest.raises(PermissionError):
            await self._uc(repo).execute("theme-1", "2", "user", "req")
        repo.soft_delete.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_missing_is_not_found(self):
        with pytest.raises(DocumentThemeNotFoundError):
            await self._uc(_repo(None)).execute("theme-1", "1", "user", "req")


# ── Get ─────────────────────────────────────────────────────────────────

class TestGet:
    def _uc(self, repo, dept_ids=None):
        return GetDocumentThemeUseCase(
            repository=repo, dept_repo=_dept_repo(dept_ids), logger=MagicMock()
        )

    @pytest.mark.asyncio
    async def test_owner_gets_detail_with_logo_and_usage(self):
        detail = await self._uc(_repo(_theme(), usage=3)).execute("theme-1", "1", "user", "req")
        assert detail.logo_data_url == PNG_URL
        assert detail.usage_count == 3
        assert detail.owner_user_id == "1"
        assert detail.spec == ThemeSpec.default().to_dict()

    @pytest.mark.asyncio
    async def test_department_member_can_read_not_edit(self):
        theme = _theme(visibility=ThemeVisibility.DEPARTMENT, department_id="d1")
        detail = await self._uc(_repo(theme), dept_ids=["d1"]).execute(
            "theme-1", "2", "user", "req"
        )
        assert detail.can_edit is False and detail.can_delete is False

    @pytest.mark.asyncio
    async def test_private_of_other_is_not_found(self):
        with pytest.raises(DocumentThemeNotFoundError):
            await self._uc(_repo(_theme())).execute("theme-1", "2", "user", "req")

    @pytest.mark.asyncio
    async def test_deleted_is_not_found(self):
        with pytest.raises(DocumentThemeNotFoundError):
            await self._uc(_repo(_theme(status="deleted"))).execute("theme-1", "1", "user", "req")


# ── List ────────────────────────────────────────────────────────────────

class TestList:
    @pytest.mark.asyncio
    async def test_passes_dept_ids_and_maps_summaries(self):
        repo = _repo(usage=1)
        repo.list_accessible.return_value = (
            [_theme(logo=None), _theme(id="theme-2", user_id="2", logo=None, logo_mime=None,
                                       visibility=ThemeVisibility.PUBLIC)],
            2,
        )
        uc = ListDocumentThemesUseCase(
            repository=repo, dept_repo=_dept_repo(["d1"]), logger=MagicMock()
        )
        result = await uc.execute("1", "user", "accessible", "보고", 1, 50, "req")

        kwargs = repo.list_accessible.call_args.kwargs
        assert kwargs["viewer_department_ids"] == ["d1"]
        assert kwargs["scope"] == "accessible" and kwargs["search"] == "보고"
        assert result.total == 2
        mine, other = result.themes
        assert mine.has_logo is True and mine.can_edit is True and mine.usage_count == 1
        assert other.has_logo is False and other.can_edit is False

    @pytest.mark.asyncio
    async def test_invalid_scope_rejected(self):
        uc = ListDocumentThemesUseCase(repository=_repo(), dept_repo=_dept_repo(), logger=MagicMock())
        with pytest.raises(ValueError):
            await uc.execute("1", "user", "everything", None, 1, 50, "req")
