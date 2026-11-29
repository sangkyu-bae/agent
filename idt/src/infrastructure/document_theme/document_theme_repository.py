"""DocumentThemeRepository: document_theme 저장소 (document-theme Design §3.3·§9).

commit/rollback은 세션 관리자(get_session) 책임 (DB-001 §10.3).
목록 조회는 로고 BLOB을 읽지 않는다(defer) — 상세 조회에서만 로고를 싣는다.
"""
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import defer, undefer

from src.domain.document_generator.schemas import GENERATION_TYPE_STATUS_ACTIVE
from src.domain.document_theme.interfaces import (
    DocumentThemeReaderInterface,
    DocumentThemeRepositoryInterface,
)
from src.domain.document_theme.schemas import (
    THEME_STATUS_ACTIVE,
    THEME_STATUS_DELETED,
    DocumentTheme,
    ThemeSpec,
    ThemeVisibility,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.infrastructure.document_generator.models import DocumentGenerationTypeModel
from src.infrastructure.persistence.models.document_theme.models import (
    DocumentThemeModel,
)


def _to_model(theme: DocumentTheme) -> DocumentThemeModel:
    return DocumentThemeModel(
        id=theme.id,
        user_id=theme.user_id,
        name=theme.name,
        description=theme.description,
        spec=theme.spec.to_dict(),
        logo=theme.logo,
        logo_mime=theme.logo_mime,
        visibility=theme.visibility.value,
        department_id=theme.department_id,
        status=theme.status,
        created_at=theme.created_at,
        updated_at=theme.updated_at,
    )


def _to_entity(model: DocumentThemeModel, with_logo: bool = True) -> DocumentTheme:
    visibility = ThemeVisibility(model.visibility)
    if visibility == ThemeVisibility.DEPARTMENT and model.department_id is None:
        # G-2: 부서 삭제(FK ON DELETE SET NULL)로 부서가 사라진 부서 공개 테마는
        # 소유자만 보도록 private으로 읽는다 (엔티티 불변식 위반으로 조회 500 방지).
        visibility = ThemeVisibility.PRIVATE
    return DocumentTheme(
        id=model.id,
        user_id=model.user_id,
        name=model.name,
        description=model.description,
        spec=ThemeSpec.from_dict(model.spec),
        logo=model.logo if with_logo else None,
        logo_mime=model.logo_mime,
        visibility=visibility,
        department_id=model.department_id,
        status=model.status,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class DocumentThemeRepository(DocumentThemeRepositoryInterface):
    def __init__(self, session: AsyncSession, logger: LoggerInterface) -> None:
        self._session = session
        self._logger = logger

    async def save(self, theme: DocumentTheme, request_id: str) -> DocumentTheme:
        self._logger.info("DocumentTheme save", request_id=request_id, theme_id=theme.id)
        self._session.add(_to_model(theme))
        await self._session.flush()
        return theme

    async def find_by_id(self, theme_id: str, request_id: str) -> DocumentTheme | None:
        # 같은 세션에서 목록 조회(logo defer)로 올라온 객체가 있어도 로고를 확실히 싣는다.
        # (비동기 세션에서 deferred 속성 지연 로딩은 MissingGreenlet 오류)
        stmt = (
            select(DocumentThemeModel)
            .where(DocumentThemeModel.id == theme_id)
            .options(undefer(DocumentThemeModel.logo))
            .execution_options(populate_existing=True)
        )
        model = (await self._session.execute(stmt)).scalar_one_or_none()
        return _to_entity(model) if model else None

    async def update(self, theme: DocumentTheme, request_id: str) -> DocumentTheme:
        self._logger.info("DocumentTheme update", request_id=request_id, theme_id=theme.id)
        await self._session.merge(_to_model(theme))
        await self._session.flush()
        return theme

    async def list_accessible(
        self,
        viewer_user_id: str,
        viewer_department_ids: list[str],
        scope: str,
        search: str | None,
        page: int,
        size: int,
        request_id: str,
    ) -> tuple[list[DocumentTheme], int]:
        self._logger.info("DocumentTheme list", request_id=request_id, scope=scope)
        base = select(DocumentThemeModel).where(
            DocumentThemeModel.status == THEME_STATUS_ACTIVE
        )
        base = base.where(self._scope_clause(scope, viewer_user_id, viewer_department_ids))
        if search:
            like = f"%{search}%"
            base = base.where(
                or_(
                    DocumentThemeModel.name.ilike(like),
                    DocumentThemeModel.description.ilike(like),
                )
            )
        total = (
            await self._session.execute(select(func.count()).select_from(base.subquery()))
        ).scalar_one()
        stmt = (
            base.options(defer(DocumentThemeModel.logo))
            .order_by(DocumentThemeModel.created_at.desc(), DocumentThemeModel.id)
            .offset((page - 1) * size)
            .limit(size)
        )
        rows = (await self._session.execute(stmt)).scalars().all()
        return [_to_entity(m, with_logo=False) for m in rows], total

    @staticmethod
    def _scope_clause(scope: str, viewer_user_id: str, viewer_department_ids: list[str]):
        if scope == "mine":
            return DocumentThemeModel.user_id == viewer_user_id
        dept_ids = viewer_department_ids or [""]
        return or_(
            DocumentThemeModel.user_id == viewer_user_id,
            DocumentThemeModel.visibility == "public",
            and_(
                DocumentThemeModel.visibility == "department",
                DocumentThemeModel.department_id.in_(dept_ids),
            ),
        )

    async def soft_delete(self, theme_id: str, request_id: str) -> None:
        model = await self._session.get(DocumentThemeModel, theme_id)
        if model is None:
            return
        model.status = THEME_STATUS_DELETED
        await self._session.flush()
        self._logger.info("DocumentTheme soft_delete", request_id=request_id, theme_id=theme_id)

    async def count_usage(self, theme_id: str, request_id: str) -> int:
        return (await self.count_usage_bulk([theme_id], request_id))[theme_id]

    async def count_usage_bulk(
        self, theme_ids: list[str], request_id: str
    ) -> dict[str, int]:
        if not theme_ids:
            return {}
        stmt = (
            select(DocumentGenerationTypeModel.theme_id, func.count())
            .where(
                DocumentGenerationTypeModel.theme_id.in_(theme_ids),
                DocumentGenerationTypeModel.status == GENERATION_TYPE_STATUS_ACTIVE,
            )
            .group_by(DocumentGenerationTypeModel.theme_id)
        )
        counts = dict((await self._session.execute(stmt)).all())
        return {tid: int(counts.get(tid, 0)) for tid in theme_ids}


class SessionScopedDocumentThemeReader(DocumentThemeReaderInterface):
    """실행 시점 읽기 전용 조회 — 매 호출마다 새 세션 (Design §2.2·D12).

    생성 노드는 요청 세션 밖(그래프 실행)에서 돌기 때문에
    SessionScopedDocumentGenerationTypeRepository와 같은 방식으로 세션을 연다.
    """

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        logger: LoggerInterface,
    ) -> None:
        self._session_factory = session_factory
        self._logger = logger

    async def find_by_id(self, theme_id: str, request_id: str) -> DocumentTheme | None:
        async with self._session_factory() as session:
            return await DocumentThemeRepository(session, self._logger).find_by_id(
                theme_id, request_id
            )
