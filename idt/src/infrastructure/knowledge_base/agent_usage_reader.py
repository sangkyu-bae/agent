"""KB 사용 에이전트 조회 — KbAgentUsageReaderInterface 구현.

Design Ref: kb-scope-publish-sync §3.2 — agent_tool.tool_config(JSON) 의 kb_id 로
활성 에이전트를 찾는다. 좁히기 판정에만 쓴다(읽기 전용).
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.knowledge_base.interfaces import (
    KbAgentRef,
    KbAgentUsageReaderInterface,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_builder.models import AgentDefinitionModel, AgentToolModel

_ACTIVE = "active"


class KbAgentUsageReader(KbAgentUsageReaderInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def find_agents_using_kb(
        self, kb_id: str, request_id: str
    ) -> list[KbAgentRef]:
        agent = AgentDefinitionModel
        stmt = (
            select(agent.id, agent.name, agent.visibility, agent.user_id)
            .join(AgentToolModel, AgentToolModel.agent_id == agent.id)
            .where(
                agent.status == _ACTIVE,
                AgentToolModel.tool_config["kb_id"].as_string() == kb_id,
            )
            .distinct()
        )
        rows = (await self._session.execute(stmt)).all()
        self._logger.info(
            "KB agent usage lookup", request_id=request_id, kb_id=kb_id, count=len(rows)
        )
        return [KbAgentRef(r[0], r[1], r[2], r[3]) for r in rows]
