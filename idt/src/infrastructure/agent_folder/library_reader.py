"""AgentLibraryReader: 사이드바용 에이전트 요약 조회.

Design Ref: sidebar-agent-folders §2.2 — agent_definition LEFT JOIN user_agent_subscription
1쿼리로 요약 컬럼만 읽는다. 기존 `/agents/my` 경로의 구독별 find_by_id(워커·미들웨어
포함 조회)를 쓰지 않는다.
"""

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.domain.agent_folder.entities import LibraryAgent
from src.domain.agent_folder.interfaces import AgentLibraryReaderInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.agent_builder.models import AgentDefinitionModel
from src.infrastructure.agent_builder.subscription_model import UserAgentSubscriptionModel

_DELETED = "deleted"


class AgentLibraryReader(AgentLibraryReaderInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    @staticmethod
    def _library_filter(user_id: str):
        return and_(
            AgentDefinitionModel.status != _DELETED,
            or_(
                AgentDefinitionModel.user_id == user_id,
                UserAgentSubscriptionModel.id.is_not(None),
            ),
        )

    @staticmethod
    def _join(stmt, user_id: str):
        return stmt.outerjoin(
            UserAgentSubscriptionModel,
            and_(
                UserAgentSubscriptionModel.agent_id == AgentDefinitionModel.id,
                UserAgentSubscriptionModel.user_id == user_id,
            ),
        )

    async def list_library(
        self, user_id: str, limit: int, request_id: str
    ) -> list[LibraryAgent]:
        a = AgentDefinitionModel
        stmt = select(
            a.id,
            a.name,
            a.description,
            a.visibility,
            a.temperature,
            a.user_id,
            a.forked_from,
            a.llm_model_id,
            a.created_at,
        )
        stmt = (
            self._join(stmt, user_id)
            .where(self._library_filter(user_id))
            .order_by(a.created_at.desc(), a.id.asc())
            .limit(limit)
        )
        rows = (await self._session.execute(stmt)).all()
        agents: list[LibraryAgent] = []
        for row in rows:
            if row.user_id == user_id:
                source_type = "forked" if row.forked_from else "owned"
            else:
                source_type = "subscribed"
            agents.append(
                LibraryAgent(
                    agent_id=row.id,
                    name=row.name,
                    description=row.description or "",
                    source_type=source_type,
                    visibility=row.visibility,
                    temperature=float(row.temperature),
                    owner_user_id=row.user_id,
                    forked_from=row.forked_from,
                    llm_model_id=row.llm_model_id,
                    created_at=row.created_at,
                )
            )
        self._logger.info(
            "AgentLibraryReader list_library",
            request_id=request_id,
            count=len(agents),
        )
        return agents

    async def is_in_library(
        self, user_id: str, agent_id: str, request_id: str
    ) -> bool:
        stmt = self._join(select(AgentDefinitionModel.id), user_id).where(
            AgentDefinitionModel.id == agent_id, self._library_filter(user_id)
        )
        return (await self._session.execute(stmt.limit(1))).first() is not None
