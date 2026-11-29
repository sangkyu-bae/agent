"""FavoriteUseCase: 즐겨찾기 켜기·끄기 (멱등) — Design §4.2, Plan FR-02."""

from src.application.agent_folder.schemas import FavoriteResponse
from src.domain.agent_folder.errors import AgentNotInLibraryError
from src.domain.agent_folder.interfaces import (
    AgentFavoriteRepositoryInterface,
    AgentLibraryReaderInterface,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class FavoriteUseCase:
    def __init__(
        self,
        reader: AgentLibraryReaderInterface,
        favorite_repo: AgentFavoriteRepositoryInterface,
        logger: LoggerInterface,
    ) -> None:
        self._reader = reader
        self._favorite_repo = favorite_repo
        self._logger = logger

    async def set_favorite(
        self, user_id: str, agent_id: str, is_favorite: bool, request_id: str
    ) -> FavoriteResponse:
        self._logger.info(
            "FavoriteUseCase.set_favorite start",
            request_id=request_id,
            agent_id=agent_id,
            is_favorite=is_favorite,
        )
        try:
            # Design §7: 볼 권한 없는 에이전트 ID는 저장하지 않는다.
            if not await self._reader.is_in_library(user_id, agent_id, request_id):
                raise AgentNotInLibraryError()
            if is_favorite:
                await self._favorite_repo.add(user_id, agent_id, request_id)
            else:
                await self._favorite_repo.remove(user_id, agent_id, request_id)
            self._logger.info("FavoriteUseCase.set_favorite done", request_id=request_id)
            return FavoriteResponse(agent_id=agent_id, is_favorite=is_favorite)
        except Exception as e:
            self._logger.error(
                "FavoriteUseCase.set_favorite failed", exception=e, request_id=request_id
            )
            raise
