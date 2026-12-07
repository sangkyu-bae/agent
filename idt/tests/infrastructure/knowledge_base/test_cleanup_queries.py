"""kb-delete-cleanup Design §3.2 — find_deleted · count_active_by_collection (C8)."""

from __future__ import annotations

import tempfile
from collections.abc import AsyncGenerator
from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.collection.permission_schemas import CollectionScope
from src.domain.knowledge_base.entities import KnowledgeBase
from src.infrastructure.auth.models import UserModel
from src.infrastructure.department.models import DepartmentModel
from src.infrastructure.knowledge_base.repository import KnowledgeBaseRepository
from src.infrastructure.persistence.models.base import Base
from src.infrastructure.persistence.models.chunking_profile import ChunkingProfileModel
from src.infrastructure.persistence.models.knowledge_base import KnowledgeBaseModel

pytestmark = pytest.mark.asyncio


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(
                c,
                tables=[
                    UserModel.__table__,
                    DepartmentModel.__table__,
                    ChunkingProfileModel.__table__,
                    KnowledgeBaseModel.__table__,
                ],
            )
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()


async def _seed(factory, rows):
    async with factory() as s:
        repo = KnowledgeBaseRepository(s, MagicMock())
        for kb_id, collection, status in rows:
            await repo.save(
                KnowledgeBase(
                    id=kb_id,
                    name=kb_id,
                    owner_id=1,
                    scope=CollectionScope.PERSONAL,
                    collection_name=collection,
                    status=status,
                ),
                "r",
            )
        await s.commit()


async def test_c8_find_deleted_and_shared_collection_count(factory):
    await _seed(
        factory,
        [
            ("kb-a", "kb-aaaaaaaa", "deleted"),
            ("kb-b", "shared", "deleted"),
            ("kb-c", "shared", "active"),
            ("kb-d", "shared", "active"),
            ("kb-e", "kb-eeeeeeee", "active"),
        ],
    )
    async with factory() as s:
        repo = KnowledgeBaseRepository(s, MagicMock())
        deleted = await repo.find_deleted("r")
        assert sorted(k.id for k in deleted) == ["kb-a", "kb-b"]
        assert all(k.status == "deleted" for k in deleted)
        only = await repo.find_deleted("r", kb_ids=["kb-b", "kb-c"])
        assert [k.id for k in only] == ["kb-b"]
        assert await repo.count_active_by_collection("shared", "kb-c", "r") == 1
        assert await repo.count_active_by_collection("shared", "kb-b", "r") == 2
        assert await repo.count_active_by_collection("kb-aaaaaaaa", "kb-a", "r") == 0
