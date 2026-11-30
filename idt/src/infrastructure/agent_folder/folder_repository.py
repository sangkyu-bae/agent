"""AgentFolderRepository: agent_folder · agent_folder_item MySQL CRUD.

Design Ref: sidebar-agent-folders §3.3, §4.2, §7 — 모든 쿼리는 user_id로 범위를 제한한다.
"""

from datetime import datetime, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.agent_folder.entities import AgentFolder
from src.domain.agent_folder.errors import FolderNameDuplicateError
from src.domain.agent_folder.interfaces import AgentFolderRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_folder.models import AgentFolderItemModel, AgentFolderModel


def _to_domain(model: AgentFolderModel) -> AgentFolder:
    return AgentFolder(
        id=model.id,
        user_id=model.user_id,
        name=model.name,
        sort_order=model.sort_order,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class AgentFolderRepository(AgentFolderRepositoryInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    def _user_folder_ids(self, user_id: str):
        return select(AgentFolderModel.id).where(AgentFolderModel.user_id == user_id)

    async def list_by_user(self, user_id: str, request_id: str) -> list[AgentFolder]:
        stmt = (
            select(AgentFolderModel)
            .where(AgentFolderModel.user_id == user_id)
            .order_by(AgentFolderModel.name.asc(), AgentFolderModel.created_at.asc())
        )
        result = await self._session.execute(stmt)
        return [_to_domain(m) for m in result.scalars().all()]

    async def count_by_user(self, user_id: str, request_id: str) -> int:
        stmt = select(func.count()).select_from(AgentFolderModel).where(
            AgentFolderModel.user_id == user_id
        )
        return int((await self._session.execute(stmt)).scalar_one())

    async def find_by_id(
        self, user_id: str, folder_id: str, request_id: str
    ) -> AgentFolder | None:
        stmt = select(AgentFolderModel).where(
            AgentFolderModel.id == folder_id, AgentFolderModel.user_id == user_id
        )
        model = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_domain(model) if model is not None else None

    async def name_exists(
        self,
        user_id: str,
        name: str,
        request_id: str,
        exclude_folder_id: str | None = None,
    ) -> bool:
        # MySQL 기본 콜레이션(대소문자 무시)과 같은 판정을 SQLite에서도 내도록 lower 비교.
        stmt = select(AgentFolderModel.id).where(
            AgentFolderModel.user_id == user_id,
            func.lower(AgentFolderModel.name) == name.lower(),
        )
        if exclude_folder_id is not None:
            stmt = stmt.where(AgentFolderModel.id != exclude_folder_id)
        return (await self._session.execute(stmt.limit(1))).first() is not None

    async def create(self, folder: AgentFolder, request_id: str) -> AgentFolder:
        self._logger.info(
            "AgentFolder create", request_id=request_id, folder_id=folder.id
        )
        model = AgentFolderModel(
            id=folder.id,
            user_id=folder.user_id,
            name=folder.name,
            sort_order=folder.sort_order,
            created_at=folder.created_at,
            updated_at=folder.updated_at,
        )
        try:
            # 동시 생성 UQ 위반을 도메인 오류로 바꾸고 바깥 트랜잭션은 살려 둔다.
            async with self._session.begin_nested():
                self._session.add(model)
        except IntegrityError as e:
            self._logger.warning(
                "AgentFolder create duplicate", request_id=request_id, exception=e
            )
            raise FolderNameDuplicateError() from e
        return folder

    async def rename(self, folder: AgentFolder, request_id: str) -> AgentFolder:
        self._logger.info(
            "AgentFolder rename", request_id=request_id, folder_id=folder.id
        )
        try:
            async with self._session.begin_nested():
                model = (
                    await self._session.execute(
                        select(AgentFolderModel).where(
                            AgentFolderModel.id == folder.id,
                            AgentFolderModel.user_id == folder.user_id,
                        )
                    )
                ).scalar_one()
                model.name = folder.name
                model.updated_at = folder.updated_at
        except IntegrityError as e:
            self._logger.warning(
                "AgentFolder rename duplicate", request_id=request_id, exception=e
            )
            raise FolderNameDuplicateError() from e
        return folder

    async def delete(self, user_id: str, folder_id: str, request_id: str) -> bool:
        self._logger.info(
            "AgentFolder delete", request_id=request_id, folder_id=folder_id
        )
        if await self.find_by_id(user_id, folder_id, request_id) is None:
            return False
        await self._session.execute(
            delete(AgentFolderItemModel).where(AgentFolderItemModel.folder_id == folder_id)
        )
        await self._session.execute(
            delete(AgentFolderModel).where(
                AgentFolderModel.id == folder_id, AgentFolderModel.user_id == user_id
            )
        )
        return True

    async def list_items_by_user(
        self, user_id: str, request_id: str
    ) -> dict[str, list[str]]:
        stmt = (
            select(AgentFolderItemModel.agent_id, AgentFolderItemModel.folder_id)
            .join(AgentFolderModel, AgentFolderModel.id == AgentFolderItemModel.folder_id)
            .where(AgentFolderModel.user_id == user_id)
        )
        items: dict[str, list[str]] = {}
        for agent_id, folder_id in (await self._session.execute(stmt)).all():
            items.setdefault(agent_id, []).append(folder_id)
        return items

    async def replace_agent_folders(
        self, user_id: str, agent_id: str, folder_ids: list[str], request_id: str
    ) -> None:
        self._logger.info(
            "AgentFolder replace_agent_folders",
            request_id=request_id,
            agent_id=agent_id,
            folder_count=len(folder_ids),
        )
        await self._session.execute(
            delete(AgentFolderItemModel).where(
                AgentFolderItemModel.agent_id == agent_id,
                AgentFolderItemModel.folder_id.in_(self._user_folder_ids(user_id)),
            )
        )
        now = _now()
        for folder_id in dict.fromkeys(folder_ids):
            self._session.add(
                AgentFolderItemModel(folder_id=folder_id, agent_id=agent_id, created_at=now)
            )
        await self._session.flush()

    async def delete_items_for_agent(
        self, agent_id: str, request_id: str, user_id: str | None = None
    ) -> int:
        stmt = delete(AgentFolderItemModel).where(AgentFolderItemModel.agent_id == agent_id)
        if user_id is not None:
            stmt = stmt.where(
                AgentFolderItemModel.folder_id.in_(self._user_folder_ids(user_id))
            )
        result = await self._session.execute(stmt)
        return int(result.rowcount or 0)

    async def move_agent_items(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        items = await self.list_items_by_user(user_id, request_id)
        old_folders = items.get(old_agent_id, [])
        if not old_folders:
            return
        merged = list(dict.fromkeys(items.get(new_agent_id, []) + old_folders))
        await self.delete_items_for_agent(old_agent_id, request_id, user_id=user_id)
        await self.replace_agent_folders(user_id, new_agent_id, merged, request_id)
