"""DocumentThemeRepository (SQLite 실제 세션) — document-theme Design §3.3·§9."""
from __future__ import annotations

import dataclasses
import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.domain.document_generator.schemas import DocumentGenerationType, DocumentSection
from src.domain.document_theme.schemas import (
    DocumentTheme,
    ThemeSpec,
    ThemeVisibility,
)
from src.infrastructure.document_generator.generation_type_repository import (
    DocumentGenerationTypeRepository,
)
from src.infrastructure.document_generator.models import DocumentGenerationTypeModel
from src.infrastructure.document_theme.document_theme_repository import (
    DocumentThemeRepository,
)
from src.infrastructure.persistence.models.base import Base
from src.infrastructure.persistence.models.document_theme.models import (
    DocumentThemeModel,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x01" * 64
T0 = datetime(2026, 11, 27, 9, 0, 0)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(
                c,
                tables=[DocumentThemeModel.__table__, DocumentGenerationTypeModel.__table__],
            )
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        try:
            os.unlink(tmp.name)
        except OSError:
            pass


def _theme(idx: int = 1, **overrides) -> DocumentTheme:
    base = dict(
        id=f"theme-{idx}",
        user_id="1",
        name=f"테마 {idx}",
        description="설명",
        spec=ThemeSpec.default(),
        logo=None,
        logo_mime=None,
        visibility=ThemeVisibility.PRIVATE,
        department_id=None,
        status="active",
        created_at=T0 + timedelta(minutes=idx),
        updated_at=T0 + timedelta(minutes=idx),
    )
    base.update(overrides)
    return DocumentTheme(**base)


def _gen_type(type_id: str, theme_id: str | None, status: str = "active"):
    return DocumentGenerationType(
        id=type_id,
        agent_id="agent-1",
        worker_id="w1",
        name="보고서",
        description="",
        sections=[DocumentSection(title="개요")],
        output_format="docx",
        status=status,
        created_at=T0,
        updated_at=T0,
        theme_id=theme_id,
    )


async def _seed(factory, *themes):
    async with factory() as s:
        repo = DocumentThemeRepository(s, MagicMock())
        for t in themes:
            await repo.save(t, "req")
        await s.commit()


class TestSaveFind:
    @pytest.mark.asyncio
    async def test_roundtrip_with_logo_and_spec(self, factory):
        spec = dataclasses.replace(ThemeSpec.default(), header_text="대외비", font="noto_sans_kr")
        await _seed(factory, _theme(spec=spec, logo=PNG, logo_mime="image/png"))
        async with factory() as s:
            found = await DocumentThemeRepository(s, MagicMock()).find_by_id("theme-1", "req")
        assert found is not None
        assert found.spec == spec
        assert found.logo == PNG and found.logo_mime == "image/png"
        assert found.visibility == ThemeVisibility.PRIVATE

    @pytest.mark.asyncio
    async def test_find_missing_returns_none(self, factory):
        async with factory() as s:
            assert await DocumentThemeRepository(s, MagicMock()).find_by_id("x", "req") is None

    @pytest.mark.asyncio
    async def test_find_returns_deleted_too(self, factory):
        await _seed(factory, _theme(status="deleted"))
        async with factory() as s:
            found = await DocumentThemeRepository(s, MagicMock()).find_by_id("theme-1", "req")
        assert found is not None and found.status == "deleted"


class TestUpdateDelete:
    @pytest.mark.asyncio
    async def test_update_persists_changes(self, factory):
        await _seed(factory, _theme(logo=PNG, logo_mime="image/png"))
        async with factory() as s:
            repo = DocumentThemeRepository(s, MagicMock())
            theme = await repo.find_by_id("theme-1", "req")
            theme.apply_update(
                name="바뀐 이름",
                spec=dataclasses.replace(theme.spec, color_accent="#00AA00"),
                visibility=ThemeVisibility.PUBLIC,
            )
            theme.set_logo(None, None)
            await repo.update(theme, "req")
            await s.commit()
        async with factory() as s:
            found = await DocumentThemeRepository(s, MagicMock()).find_by_id("theme-1", "req")
        assert found.name == "바뀐 이름"
        assert found.spec.color_accent == "#00AA00"
        assert found.visibility == ThemeVisibility.PUBLIC
        assert found.logo is None and found.logo_mime is None

    @pytest.mark.asyncio
    async def test_soft_delete(self, factory):
        await _seed(factory, _theme())
        async with factory() as s:
            await DocumentThemeRepository(s, MagicMock()).soft_delete("theme-1", "req")
            await s.commit()
        async with factory() as s:
            found = await DocumentThemeRepository(s, MagicMock()).find_by_id("theme-1", "req")
        assert found.status == "deleted"


class TestList:
    @pytest.fixture
    async def seeded(self, factory):
        await _seed(
            factory,
            _theme(1, user_id="1", logo=PNG, logo_mime="image/png"),          # 내 private
            _theme(2, user_id="2", visibility=ThemeVisibility.PUBLIC, name="공용 보고서"),
            _theme(3, user_id="2", visibility=ThemeVisibility.DEPARTMENT, department_id="d1"),
            _theme(4, user_id="2", visibility=ThemeVisibility.DEPARTMENT, department_id="d2"),
            _theme(5, user_id="2"),                                             # 남의 private
            _theme(6, user_id="1", status="deleted"),
        )
        return factory

    @pytest.mark.asyncio
    async def test_mine(self, seeded):
        async with seeded() as s:
            items, total = await DocumentThemeRepository(s, MagicMock()).list_accessible(
                viewer_user_id="1", viewer_department_ids=["d1"], scope="mine",
                search=None, page=1, size=50, request_id="req",
            )
        assert [t.id for t in items] == ["theme-1"] and total == 1

    @pytest.mark.asyncio
    async def test_accessible_respects_visibility_newest_first(self, seeded):
        async with seeded() as s:
            items, total = await DocumentThemeRepository(s, MagicMock()).list_accessible(
                viewer_user_id="1", viewer_department_ids=["d1"], scope="accessible",
                search=None, page=1, size=50, request_id="req",
            )
        assert [t.id for t in items] == ["theme-3", "theme-2", "theme-1"]
        assert total == 3

    @pytest.mark.asyncio
    async def test_list_excludes_logo_bytes_but_keeps_mime(self, seeded):
        async with seeded() as s:
            items, _ = await DocumentThemeRepository(s, MagicMock()).list_accessible(
                viewer_user_id="1", viewer_department_ids=[], scope="mine",
                search=None, page=1, size=50, request_id="req",
            )
        assert items[0].logo is None
        assert items[0].logo_mime == "image/png"
        assert items[0].has_logo is True

    @pytest.mark.asyncio
    async def test_search_and_paging(self, seeded):
        async with seeded() as s:
            repo = DocumentThemeRepository(s, MagicMock())
            items, total = await repo.list_accessible(
                viewer_user_id="1", viewer_department_ids=["d1"], scope="accessible",
                search="공용", page=1, size=50, request_id="req",
            )
            assert [t.id for t in items] == ["theme-2"] and total == 1
            items, total = await repo.list_accessible(
                viewer_user_id="1", viewer_department_ids=["d1"], scope="accessible",
                search=None, page=2, size=2, request_id="req",
            )
            assert [t.id for t in items] == ["theme-1"] and total == 3


class TestUsage:
    @pytest.mark.asyncio
    async def test_count_usage_counts_active_types_only(self, factory):
        await _seed(factory, _theme(1), _theme(2))
        async with factory() as s:
            types = DocumentGenerationTypeRepository(s, MagicMock())
            await types.save(_gen_type("t1", "theme-1"), "req")
            await types.save(_gen_type("t2", "theme-1"), "req")
            await types.save(_gen_type("t3", "theme-1", status="deleted"), "req")
            await types.save(_gen_type("t4", None), "req")
            await s.commit()
        async with factory() as s:
            repo = DocumentThemeRepository(s, MagicMock())
            assert await repo.count_usage("theme-1", "req") == 2
            assert await repo.count_usage_bulk(["theme-1", "theme-2"], "req") == {
                "theme-1": 2, "theme-2": 0,
            }
            assert await repo.count_usage_bulk([], "req") == {}

    @pytest.mark.asyncio
    async def test_generation_type_theme_id_roundtrip(self, factory):
        async with factory() as s:
            types = DocumentGenerationTypeRepository(s, MagicMock())
            await types.save(_gen_type("t1", "theme-9"), "req")
            await types.save(_gen_type("t2", None), "req")
            await s.commit()
        async with factory() as s:
            types = DocumentGenerationTypeRepository(s, MagicMock())
            assert (await types.find_by_id("t1", "req")).theme_id == "theme-9"
            assert (await types.find_by_id("t2", "req")).theme_id is None


class TestSessionScopedReader:
    @pytest.mark.asyncio
    async def test_find_by_id_opens_own_session(self, factory):
        from src.infrastructure.document_theme.document_theme_repository import (
            SessionScopedDocumentThemeReader,
        )

        await _seed(factory, _theme(logo=PNG, logo_mime="image/png"))
        reader = SessionScopedDocumentThemeReader(factory, MagicMock())
        found = await reader.find_by_id("theme-1", "req")
        assert found is not None and found.logo == PNG
        assert await reader.find_by_id("nope", "req") is None


class TestOrphanDepartment:
    """G-2: 부서 삭제(FK SET NULL)로 부서가 사라진 부서 공개 테마는 private으로 읽는다."""

    @pytest.mark.asyncio
    async def test_department_theme_without_department_reads_as_private(self, factory):
        async with factory() as s:
            s.add(DocumentThemeModel(
                id="theme-orphan", user_id="1", name="고아", description="",
                spec=ThemeSpec.default().to_dict(), logo=None, logo_mime=None,
                visibility="department", department_id=None, status="active",
                created_at=T0, updated_at=T0,
            ))
            await s.commit()
        async with factory() as s:
            repo = DocumentThemeRepository(s, MagicMock())
            found = await repo.find_by_id("theme-orphan", "req")
            items, total = await repo.list_accessible(
                viewer_user_id="1", viewer_department_ids=[], scope="mine",
                search=None, page=1, size=50, request_id="req",
            )
        assert found.visibility == ThemeVisibility.PRIVATE
        assert [t.id for t in items] == ["theme-orphan"] and total == 1
