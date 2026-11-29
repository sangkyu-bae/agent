"""AgentPlacementService: 구독 해지·에이전트 삭제·자동 포크 시 즐겨찾기·폴더 소속 정리.

Design Ref: sidebar-agent-folders §1.2, §2.3 — agent_builder 유스케이스에 선택 주입된다.
agent_id는 소프트 참조라 DB CASCADE가 없으므로 이 서비스가 정리를 맡는다.
"""

from src.domain.agent_folder.interfaces import (
    AgentFavoriteRepositoryInterface,
    AgentFolderRepositoryInterface,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class AgentPlacementService:
    def __init__(
        self,
        favorite_repo: AgentFavoriteRepositoryInterface,
        folder_repo: AgentFolderRepositoryInterface,
        logger: LoggerInterface,
    ) -> None:
        self._favorite_repo = favorite_repo
        self._folder_repo = folder_repo
        self._logger = logger

    async def remove_for_user_agent(
        self, user_id: str, agent_id: str, request_id: str
    ) -> None:
        """구독 해지: 그 사용자의 즐겨찾기·소속만 지운다 (Plan FR-09)."""
        favorites = await self._favorite_repo.delete_for_agent(
            agent_id, request_id, user_id=user_id
        )
        items = await self._folder_repo.delete_items_for_agent(
            agent_id, request_id, user_id=user_id
        )
        self._logger.info(
            "AgentPlacementService.remove_for_user_agent",
            request_id=request_id,
            agent_id=agent_id,
            favorites=favorites,
            items=items,
        )

    async def remove_for_agent(self, agent_id: str, request_id: str) -> None:
        """에이전트 삭제: 모든 사용자의 즐겨찾기·소속을 지운다 (Plan FR-09)."""
        favorites = await self._favorite_repo.delete_for_agent(agent_id, request_id)
        items = await self._folder_repo.delete_items_for_agent(agent_id, request_id)
        self._logger.info(
            "AgentPlacementService.remove_for_agent",
            request_id=request_id,
            agent_id=agent_id,
            favorites=favorites,
            items=items,
        )

    async def move_to_agent(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        """자동 포크: 구독자의 즐겨찾기·소속을 포크로 옮긴다 (Design §2.3)."""
        await self._favorite_repo.move(user_id, old_agent_id, new_agent_id, request_id)
        await self._folder_repo.move_agent_items(
            user_id, old_agent_id, new_agent_id, request_id
        )
        self._logger.info(
            "AgentPlacementService.move_to_agent",
            request_id=request_id,
            old_agent_id=old_agent_id,
            new_agent_id=new_agent_id,
        )

    async def set_favorite(
        self, user_id: str, agent_id: str, is_favorite: bool, request_id: str
    ) -> None:
        """기존 PATCH /subscribe 의 is_pinned 를 즐겨찾기로 연결한다 (Design §4.2)."""
        if is_favorite:
            await self._favorite_repo.add(user_id, agent_id, request_id)
        else:
            await self._favorite_repo.remove(user_id, agent_id, request_id)
