"""하위 에이전트 사용처 조회 — SubAgentUsageReaderInterface 구현 (읽기 전용).

Design Ref: sub-agent-reference-integrity §3.6 — 직접 참조하는 에이전트만 찾는다.
agent_tool.ref_agent_id 색인(idx_agent_tool_ref_agent)을 쓴다.
"""
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.agent_builder.interfaces import SubAgentUsageReaderInterface
from src.domain.agent_builder.sub_agent_reference import AgentUsageRef
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_builder.models import AgentDefinitionModel, AgentToolModel


class SubAgentUsageReader(SubAgentUsageReaderInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def find_parents(
        self, agent_id: str, request_id: str
    ) -> list[AgentUsageRef]:
        parent = AgentDefinitionModel
        stmt = (
            select(parent.id, parent.name, parent.user_id)
            .join(AgentToolModel, AgentToolModel.agent_id == parent.id)
            .where(
                AgentToolModel.ref_agent_id == agent_id,
                AgentToolModel.worker_type == "sub_agent",
                parent.status != "deleted",
            )
            .distinct()
            .order_by(parent.name, parent.id)
        )
        rows = (await self._session.execute(stmt)).all()
        self._logger.info(
            "Sub agent usage lookup",
            request_id=request_id, agent_id=agent_id, count=len(rows),
        )
        return [AgentUsageRef(r[0], r[1], r[2]) for r in rows]
