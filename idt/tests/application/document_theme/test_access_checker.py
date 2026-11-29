"""Application 테스트: ThemeAccessChecker (Design §6.1·D12, 테스트 #12)."""
from datetime import datetime
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.application.document_theme.access_checker import ThemeAccessChecker
from src.domain.document_theme.exceptions import ThemeNotUsableError
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.schemas import DocumentTheme, ThemeSpec, ThemeVisibility


def _theme(**overrides) -> DocumentTheme:
    base = dict(
        id="theme-1", user_id="1", name="여신 보고서", description="",
        spec=ThemeSpec.default(), logo=None, logo_mime=None,
        visibility=ThemeVisibility.PRIVATE, department_id=None, status="active",
        created_at=datetime(2026, 11, 27), updated_at=datetime(2026, 11, 27),
    )
    base.update(overrides)
    return DocumentTheme(**base)


def _checker(theme, dept_ids=None) -> ThemeAccessChecker:
    repo = AsyncMock(spec=DocumentThemeRepositoryInterface)
    repo.find_by_id.return_value = theme
    dept = MagicMock()
    dept.find_departments_by_user = AsyncMock(
        return_value=[MagicMock(department_id=d) for d in (dept_ids or [])]
    )
    return ThemeAccessChecker(repository=repo, dept_repo=dept, logger=MagicMock())


class TestEnsureUsable:
    @pytest.mark.asyncio
    async def test_owner_can_use(self):
        theme = await _checker(_theme()).ensure_usable("theme-1", "1", "req")
        assert theme.id == "theme-1"

    @pytest.mark.asyncio
    async def test_public_and_same_department_can_use(self):
        await _checker(_theme(visibility=ThemeVisibility.PUBLIC)).ensure_usable("theme-1", "2", "req")
        await _checker(
            _theme(visibility=ThemeVisibility.DEPARTMENT, department_id="d1"), dept_ids=["d1"]
        ).ensure_usable("theme-1", "2", "req")

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "theme",
        [None, _theme(status="deleted"), _theme()],  # 마지막: 남의 private
    )
    async def test_unusable(self, theme):
        with pytest.raises(ThemeNotUsableError):
            await _checker(theme).ensure_usable("theme-1", "2", "req")


class TestDescribe:
    @pytest.mark.asyncio
    async def test_available(self):
        info = await _checker(_theme()).describe("theme-1", "1", "req")
        assert info.name == "여신 보고서" and info.available is True

    @pytest.mark.asyncio
    async def test_deleted_keeps_name_unavailable(self):
        info = await _checker(_theme(status="deleted")).describe("theme-1", "1", "req")
        assert info.name == "여신 보고서" and info.available is False

    @pytest.mark.asyncio
    async def test_no_access_hides_name(self):
        info = await _checker(_theme()).describe("theme-1", "2", "req")
        assert info.name is None and info.available is False

    @pytest.mark.asyncio
    async def test_missing(self):
        info = await _checker(None).describe("theme-1", "1", "req")
        assert info.name is None and info.available is False
