"""FolderUseCase: 폴더 생성·이름 변경·삭제 — Design §4.2, Plan FR-03·FR-08·FR-10."""

import uuid
from datetime import datetime, timezone

from src.application.agent_folder.schemas import FolderResponse
from src.domain.agent_folder.entities import AgentFolder
from src.domain.agent_folder.errors import (
    FolderLimitExceededError,
    FolderNameDuplicateError,
    FolderNotFoundError,
)
from src.domain.agent_folder.interfaces import AgentFolderRepositoryInterface
from src.domain.agent_folder.policies import FolderLimitPolicy, FolderNamePolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _response(folder: AgentFolder) -> FolderResponse:
    return FolderResponse(
        folder_id=folder.id, name=folder.name, created_at=folder.created_at.isoformat()
    )


class FolderUseCase:
    def __init__(
        self, folder_repo: AgentFolderRepositoryInterface, logger: LoggerInterface
    ) -> None:
        self._folder_repo = folder_repo
        self._logger = logger

    async def create(self, user_id: str, name: str, request_id: str) -> FolderResponse:
        self._logger.info("FolderUseCase.create start", request_id=request_id)
        try:
            normalized = FolderNamePolicy.normalize(name)
            count = await self._folder_repo.count_by_user(user_id, request_id)
            if not FolderLimitPolicy.can_create(count):
                raise FolderLimitExceededError()
            if await self._folder_repo.name_exists(user_id, normalized, request_id):
                raise FolderNameDuplicateError()
            now = _now()
            folder = AgentFolder(
                id=str(uuid.uuid4()),
                user_id=user_id,
                name=normalized,
                sort_order=0,
                created_at=now,
                updated_at=now,
            )
            # 동시 생성은 저장소가 UQ 위반을 FolderNameDuplicateError로 바꾼다.
            await self._folder_repo.create(folder, request_id)
            self._logger.info(
                "FolderUseCase.create done", request_id=request_id, folder_id=folder.id
            )
            return _response(folder)
        except Exception as e:
            self._logger.error("FolderUseCase.create failed", exception=e, request_id=request_id)
            raise

    async def rename(
        self, user_id: str, folder_id: str, name: str, request_id: str
    ) -> FolderResponse:
        self._logger.info(
            "FolderUseCase.rename start", request_id=request_id, folder_id=folder_id
        )
        try:
            folder = await self._folder_repo.find_by_id(user_id, folder_id, request_id)
            if folder is None:
                raise FolderNotFoundError()
            normalized = FolderNamePolicy.normalize(name)
            if await self._folder_repo.name_exists(
                user_id, normalized, request_id, exclude_folder_id=folder_id
            ):
                raise FolderNameDuplicateError()
            folder.name = normalized
            folder.updated_at = _now()
            await self._folder_repo.rename(folder, request_id)
            self._logger.info("FolderUseCase.rename done", request_id=request_id)
            return _response(folder)
        except Exception as e:
            self._logger.error("FolderUseCase.rename failed", exception=e, request_id=request_id)
            raise

    async def delete(self, user_id: str, folder_id: str, request_id: str) -> None:
        """폴더와 소속 행만 지운다. 에이전트·즐겨찾기는 건드리지 않는다 (FR-08)."""
        self._logger.info(
            "FolderUseCase.delete start", request_id=request_id, folder_id=folder_id
        )
        try:
            if not await self._folder_repo.delete(user_id, folder_id, request_id):
                raise FolderNotFoundError()
            self._logger.info("FolderUseCase.delete done", request_id=request_id)
        except Exception as e:
            self._logger.error("FolderUseCase.delete failed", exception=e, request_id=request_id)
            raise
