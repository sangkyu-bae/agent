"""new_sub_agents 트랜잭션 롤백 — wizard-role-subagents Design §8.3 T-1 (SC-2).

`get_session` 과 같은 경계(`async with session.begin()`)에서 실제 저장소·sqlite 로
하위 2개 저장 뒤 부모가 실패하면 에이전트가 하나도 남지 않는지 확인한다.
라우터는 모든 예외를 HTTPException 으로 다시 던지므로(agent_builder_router.create_agent)
같은 경계로 전파된다.
"""

import tempfile
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from src.application.agent_builder.create_agent_use_case import CreateAgentUseCase
from src.application.agent_builder.schemas import CreateAgentRequest, NewSubAgentRequest
from src.infrastructure.agent_builder.agent_definition_repository import (
    AgentDefinitionRepository,
)
from src.infrastructure.agent_builder.models import AgentDefinitionModel, AgentToolModel
from src.infrastructure.department.models import DepartmentModel
from src.infrastructure.llm_model.models import LlmModelModel
from src.infrastructure.persistence.models.base import Base

from tests.application.agent_builder.test_create_agent_use_case import (
    PROMPT,
    _make_default_llm_model,
)


@pytest.fixture
async def session_factory():
    tmp = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
    tmp.close()
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp.name}", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            lambda c: Base.metadata.create_all(
                c,
                tables=[
                    LlmModelModel.__table__,
                    DepartmentModel.__table__,
                    AgentDefinitionModel.__table__,
                    AgentToolModel.__table__,
                ],
            )
        )
    yield async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    await engine.dispose()


def _use_case(session: AsyncSession) -> CreateAgentUseCase:
    llm_repo = MagicMock()
    model = _make_default_llm_model()
    llm_repo.find_by_id = AsyncMock(return_value=model)
    llm_repo.find_default = AsyncMock(return_value=model)
    perm_repo = MagicMock()
    perm_repo.find_by_collection_name = AsyncMock(return_value=None)
    return CreateAgentUseCase(
        repository=AgentDefinitionRepository(session=session, logger=MagicMock()),
        llm_model_repository=llm_repo,
        perm_repo=perm_repo,
        logger=MagicMock(),
        subscription_repo=MagicMock(),
    )


def _request(parent_tools) -> CreateAgentRequest:
    child = dict(system_prompt="하위 지침", tool_ids=["internal:tavily_search"])
    return CreateAgentRequest(
        user_request="보고서",
        name="투자 보고서",
        user_id="user-1",
        system_prompt=PROMPT,
        tool_ids=parent_tools,
        new_sub_agents=[
            NewSubAgentRequest(name="공시 담당", **child),
            NewSubAgentRequest(name="시세 담당", **child),
        ],
    )


async def _count(session_factory) -> int:
    async with session_factory() as s:
        return (await s.execute(select(func.count(AgentDefinitionModel.id)))).scalar()


@pytest.mark.asyncio
async def test_t1_parent_failure_rolls_back_children(session_factory):
    with pytest.raises(ValueError):
        async with session_factory() as session:
            async with session.begin():  # = get_session 경계
                await _use_case(session).execute(
                    _request(["internal:no_such_tool"]),
                    "req",
                )
    assert await _count(session_factory) == 0


@pytest.mark.asyncio
async def test_t1_success_commits_parent_and_children(session_factory):
    async with session_factory() as session:
        async with session.begin():
            result = await _use_case(session).execute(
                _request(["internal:excel_export"]),
                "req",
            )
    assert await _count(session_factory) == 3
    assert len([w for w in result.workers if w.worker_type == "sub_agent"]) == 2
