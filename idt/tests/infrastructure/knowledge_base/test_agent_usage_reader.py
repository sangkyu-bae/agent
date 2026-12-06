"""KB 사용 에이전트 조회 (kb-scope-publish-sync design §3.2, T-9) — SQLite 실세션."""

from __future__ import annotations

import os
import tempfile
from collections.abc import AsyncGenerator
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.domain.knowledge_base.interfaces import KbAgentRef
from src.infrastructure.agent_builder.models import AgentDefinitionModel, AgentToolModel
from src.infrastructure.department import models as _department_models  # noqa: F401
from src.infrastructure.knowledge_base.agent_usage_reader import KbAgentUsageReader
from src.infrastructure.llm_model import models as _llm_models  # noqa: F401
from src.infrastructure.persistence.models.base import Base

NOW = datetime(2026, 12, 5, 9, 0, 0)


@pytest.fixture
async def factory() -> AsyncGenerator[async_sessionmaker, None]:
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    tables = [AgentDefinitionModel.__table__, AgentToolModel.__table__]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    try:
        yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    finally:
        await engine.dispose()
        os.unlink(tmp.name)


def _agent(
    agent_id: str, visibility: str, status: str = "active"
) -> AgentDefinitionModel:
    return AgentDefinitionModel(
        id=agent_id,
        user_id="7",
        name=f"에이전트{agent_id}",
        system_prompt="p",
        llm_model_id="m1",
        status=status,
        visibility=visibility,
        created_at=NOW,
        updated_at=NOW,
    )


def _tool(agent_id: str, worker_id: str, kb_id: str | None) -> AgentToolModel:
    config = {"collection_name": "c"} | ({"kb_id": kb_id} if kb_id else {})
    return AgentToolModel(
        id=f"{agent_id}-{worker_id}",
        agent_id=agent_id,
        tool_id="internal:rag",
        worker_id=worker_id,
        sort_order=0,
        tool_config=config,
    )


async def test_t9_finds_active_agents_using_the_kb_once(factory):
    async with factory() as s, s.begin():
        s.add_all(
            [
                _agent("a1", "department"),
                _agent("a2", "private"),
                _agent("a3", "public", status="deleted"),
                _agent("a4", "public"),
            ]
        )
        await s.flush()
        s.add_all(
            [
                _tool("a1", "w1", "kb-1"),
                _tool("a1", "w2", "kb-1"),  # 같은 에이전트 두 워커
                _tool("a2", "w1", "kb-1"),
                _tool("a3", "w1", "kb-1"),  # 삭제된 에이전트
                _tool("a4", "w1", "kb-2"),  # 다른 KB
                _tool("a4", "w2", None),
            ]
        )
    async with factory() as s:
        got = await KbAgentUsageReader(s, MagicMock()).find_agents_using_kb("kb-1", "r")
    assert sorted(got, key=lambda a: a.agent_id) == [
        KbAgentRef("a1", "에이전트a1", "department", "7"),
        KbAgentRef("a2", "에이전트a2", "private", "7"),
    ]


async def test_no_agents_returns_empty(factory):
    async with factory() as s:
        assert (
            await KbAgentUsageReader(s, MagicMock()).find_agents_using_kb("kb-x", "r")
            == []
        )
