"""SetAgentFoldersUseCase: 에이전트의 폴더 소속 집합 교체 — Design §4.2, Plan FR-04.

하나라도 본인 폴더가 아니면 전체를 거절한다(부분 적용 없음).
"""

from src.application.agent_folder.schemas import AgentFoldersResponse
from src.domain.agent_folder.errors import AgentNotInLibraryError, FolderNotFoundError
from src.domain.agent_folder.interfaces import (
    AgentFolderRepositoryInterface,
    AgentLibraryReaderInterface,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class SetAgentFoldersUseCase:
    def __init__(
        self,
        reader: AgentLibraryReaderInterface,
        folder_repo: AgentFolderRepositoryInterface,
        logger: LoggerInterface,
    ) -> None:
        self._reader = reader
        self._folder_repo = folder_repo
        self._logger = logger

    async def execute(
        self, user_id: str, agent_id: str, folder_ids: list[str], request_id: str
    ) -> AgentFoldersResponse:
        self._logger.info(
            "SetAgentFoldersUseCase start",
            request_id=request_id,
            agent_id=agent_id,
            folder_count=len(folder_ids),
        )
        try:
            requested = list(dict.fromkeys(folder_ids))
            if not await self._reader.is_in_library(user_id, agent_id, request_id):
                raise AgentNotInLibraryError()
            own_ids = {
                f.id for f in await self._folder_repo.list_by_user(user_id, request_id)
            }
            if any(fid not in own_ids for fid in requested):
                raise FolderNotFoundError()
            await self._folder_repo.replace_agent_folders(
                user_id, agent_id, requested, request_id
            )
            self._logger.info("SetAgentFoldersUseCase done", request_id=request_id)
            return AgentFoldersResponse(agent_id=agent_id, folder_ids=requested)
        except Exception as e:
            self._logger.error(
                "SetAgentFoldersUseCase failed", exception=e, request_id=request_id
            )
            raise
