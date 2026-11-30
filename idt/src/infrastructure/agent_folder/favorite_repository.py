"""AgentFavoriteRepository: user_agent_favorite MySQL CRUD.

Design Ref: sidebar-agent-folders §4.2 — 켜기·끄기는 멱등이다.
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.agent_folder.interfaces import AgentFavoriteRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_folder.models import UserAgentFavoriteModel


class AgentFavoriteRepository(AgentFavoriteRepositoryInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def _exists(self, user_id: str, agent_id: str) -> bool:
        stmt = select(UserAgentFavoriteModel.id).where(
            UserAgentFavoriteModel.user_id == user_id,
            UserAgentFavoriteModel.agent_id == agent_id,
        )
        return (await self._session.execute(stmt)).first() is not None

    async def list_agent_ids(self, user_id: str, request_id: str) -> set[str]:
        stmt = select(UserAgentFavoriteModel.agent_id).where(
            UserAgentFavoriteModel.user_id == user_id
        )
        return set((await self._session.execute(stmt)).scalars().all())

    async def add(self, user_id: str, agent_id: str, request_id: str) -> None:
        self._logger.info("AgentFavorite add", request_id=request_id, agent_id=agent_id)
        if await self._exists(user_id, agent_id):
            return
        self._session.add(
            UserAgentFavoriteModel(
                id=str(uuid.uuid4()),
                user_id=user_id,
                agent_id=agent_id,
                created_at=datetime.now(timezone.utc).replace(tzinfo=None),
            )
        )
        await self._session.flush()

    async def remove(self, user_id: str, agent_id: str, request_id: str) -> None:
        self._logger.info(
            "AgentFavorite remove", request_id=request_id, agent_id=agent_id
        )
        await self.delete_for_agent(agent_id, request_id, user_id=user_id)

    async def delete_for_agent(
        self, agent_id: str, request_id: str, user_id: str | None = None
    ) -> int:
        stmt = delete(UserAgentFavoriteModel).where(
            UserAgentFavoriteModel.agent_id == agent_id
        )
        if user_id is not None:
            stmt = stmt.where(UserAgentFavoriteModel.user_id == user_id)
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

    async def move(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        if not await self._exists(user_id, old_agent_id):
            return
        await self.delete_for_agent(old_agent_id, request_id, user_id=user_id)
        await self.add(user_id, new_agent_id, request_id)
