"""agent_folder 인프라 테스트 공용 픽스처 — SQLite 실세션 (agent_alert 선례)."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from src.infrastructure.agent_builder.models import AgentDefinitionModel
from src.infrastructure.agent_builder.subscription_model import UserAgentSubscriptionModel
from src.infrastructure.agent_folder.models import (
    AgentFolderItemModel,
    AgentFolderModel,
    UserAgentFavoriteModel,
)
from src.infrastructure.department import models as _department_models  # noqa: F401
from src.infrastructure.llm_model import models as _llm_models  # noqa: F401
from src.infrastructure.persistence.models.base import Base

NOW = datetime(2026, 11, 30, 9, 0, 0)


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
                    AgentDefinitionModel.__table__,
                    UserAgentSubscriptionModel.__table__,
                    UserAgentFavoriteModel.__table__,
                    AgentFolderModel.__table__,
                    AgentFolderItemModel.__table__,
                ],
            )
        )
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


@pytest.fixture
def logger() -> MagicMock:
    return MagicMock()
