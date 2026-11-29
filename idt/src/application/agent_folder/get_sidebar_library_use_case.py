"""GetSidebarLibraryUseCase: 사이드바 라이브러리 전체 조회.

Design Ref: sidebar-agent-folders §1.1, §2.2 — 조회 5회 고정(reader·즐겨찾기·폴더·소속·오프너).
라이브러리 밖 agent_id의 즐겨찾기·소속 행은 응답에서 버린다(정리 누락 1차 방어).
"""

from src.application.agent_folder.schemas import (
    SidebarAgentSummary,
    SidebarFolder,
    SidebarLibraryResponse,
)
from src.domain.agent_folder.interfaces import (
    AgentFavoriteRepositoryInterface,
    AgentFolderRepositoryInterface,
    AgentLibraryReaderInterface,
)
from src.domain.agent_folder.policies import SidebarLibraryPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class GetSidebarLibraryUseCase:
    def __init__(
        self,
        reader: AgentLibraryReaderInterface,
        favorite_repo: AgentFavoriteRepositoryInterface,
        folder_repo: AgentFolderRepositoryInterface,
        logger: LoggerInterface,
        opener_repo=None,
    ) -> None:
        self._reader = reader
        self._favorite_repo = favorite_repo
        self._folder_repo = folder_repo
        self._logger = logger
        # agent-opener: ListMyAgentsUseCase와 같은 배치 조회 포트 (list_by_agent_ids)
        self._opener_repo = opener_repo

    async def execute(self, user_id: str, request_id: str) -> SidebarLibraryResponse:
        self._logger.info(
            "GetSidebarLibraryUseCase start", request_id=request_id, user_id=user_id
        )
        try:
            limit = SidebarLibraryPolicy.MAX_AGENTS
            rows = await self._reader.list_library(user_id, limit + 1, request_id)
            truncated = len(rows) > limit
            rows = rows[:limit]

            favorite_ids = await self._favorite_repo.list_agent_ids(user_id, request_id)
            folders = await self._folder_repo.list_by_user(user_id, request_id)
            items = await self._folder_repo.list_items_by_user(user_id, request_id)
            agent_ids = [r.agent_id for r in rows]
            openers: dict[str, list[str]] = {}
            if self._opener_repo is not None and agent_ids:
                openers = await self._opener_repo.list_by_agent_ids(agent_ids, request_id)

            folder_order = {f.id: i for i, f in enumerate(folders)}
            agents = []
            for row in rows:
                is_favorite = row.agent_id in favorite_ids
                folder_ids = sorted(
                    (fid for fid in items.get(row.agent_id, []) if fid in folder_order),
                    key=folder_order.__getitem__,
                )
                agents.append(
                    SidebarAgentSummary(
                        agent_id=row.agent_id,
                        name=row.name,
                        description=row.description,
                        source_type=row.source_type,
                        visibility=row.visibility,
                        temperature=row.temperature,
                        owner_user_id=row.owner_user_id,
                        forked_from=row.forked_from,
                        is_pinned=is_favorite,
                        openers=openers.get(row.agent_id, []),
                        llm_model_id=row.llm_model_id,
                        created_at=row.created_at.isoformat(),
                        is_favorite=is_favorite,
                        folder_ids=folder_ids,
                    )
                )

            self._logger.info(
                "GetSidebarLibraryUseCase done",
                request_id=request_id,
                agent_count=len(agents),
                folder_count=len(folders),
                truncated=truncated,
            )
            return SidebarLibraryResponse(
                agents=agents,
                folders=[
                    SidebarFolder(
                        folder_id=f.id, name=f.name, created_at=f.created_at.isoformat()
                    )
                    for f in folders
                ],
                total=len(agents),
                truncated=truncated,
            )
        except Exception as e:
            self._logger.error(
                "GetSidebarLibraryUseCase failed", exception=e, request_id=request_id
            )
            raise
