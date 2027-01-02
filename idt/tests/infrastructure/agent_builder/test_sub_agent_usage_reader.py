"""하위 에이전트 사용처 조회 — SQLite 실세션.

Design Ref: sub-agent-reference-integrity §3.6
"""
from datetime import datetime
from unittest.mock import MagicMock

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from src.domain.agent_builder.sub_agent_reference import AgentUsageRef
from src.infrastructure.agent_builder.models import AgentDefinitionModel, AgentToolModel
from src.infrastructure.agent_builder.sub_agent_usage_reader import SubAgentUsageReader
from src.infrastructure.department import models as _department_models  # noqa: F401
from src.infrastructure.llm_model import models as _llm_models  # noqa: F401
from src.infrastructure.persistence.models.base import Base

NOW = datetime(2026, 12, 30, 9, 0, 0)


@pytest.fixture
async def factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    tables = [AgentDefinitionModel.__table__, AgentToolModel.__table__]
    async with engine.begin() as conn:
        await conn.run_sync(lambda c: Base.metadata.create_all(c, tables=tables))
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _agent(agent_id, name, owner="1", status="active"):
    return AgentDefinitionModel(
        id=agent_id, user_id=owner, name=name, system_prompt="p", llm_model_id="m",
        status=status, visibility="private", created_at=NOW, updated_at=NOW,
    )


def _worker(agent_id, worker_id, ref=None):
    return AgentToolModel(
        id=f"{agent_id}-{worker_id}", agent_id=agent_id, tool_id="t",
        worker_id=worker_id, sort_order=0,
        worker_type="sub_agent" if ref else "tool", ref_agent_id=ref,
    )


async def test_finds_direct_active_parents_once(factory):
    async with factory() as s, s.begin():
        s.add_all([
            _agent("b", "B"), _agent("other", "다른 하위"),
            _agent("p1", "나"), _agent("p2", "가", owner="2"),
            _agent("p3", "삭제된 상위", status="deleted"),
            _agent("p4", "무관"), _agent("top", "상위의 상위"),
        ])
        await s.flush()
        s.add_all([
            _worker("p1", "w1", "b"), _worker("p1", "w2", "b"),
            _worker("p2", "w1", "b"), _worker("p3", "w1", "b"),
            _worker("p4", "w1", "other"), _worker("p4", "w2"),
            _worker("top", "w1", "p1"),
        ])
    async with factory() as s:
        got = await SubAgentUsageReader(s, MagicMock()).find_parents("b", "r")
    assert got == [AgentUsageRef("p2", "가", "2"), AgentUsageRef("p1", "나", "1")]


async def test_unused_agent_returns_empty(factory):
    async with factory() as s:
        assert await SubAgentUsageReader(s, MagicMock()).find_parents("x", "r") == []
