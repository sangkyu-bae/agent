"""GetDocumentThemeUseCase: 상세 조회 (로고·사용 수 포함, Design §4.2).

열람 권한이 없으면 존재를 숨기기 위해 404로 처리한다(Design §6.1).
"""
from src.application.document_theme.schemas import (
    DocumentThemeDetail,
    access_input,
    to_detail,
)
from src.application.document_theme.viewer import resolve_department_ids
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.exceptions import DocumentThemeNotFoundError
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.policies import ThemeVisibilityPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class GetDocumentThemeUseCase:
    def __init__(
        self,
        repository: DocumentThemeRepositoryInterface,
        dept_repo: DepartmentRepositoryInterface | None,
        logger: LoggerInterface,
    ) -> None:
        self._repo = repository
        self._dept_repo = dept_repo
        self._logger = logger

    async def execute(
        self, theme_id: str, viewer_user_id: str, viewer_role: str, request_id: str
    ) -> DocumentThemeDetail:
        theme = await self._repo.find_by_id(theme_id, request_id)
        if theme is None or not theme.is_active:
            raise DocumentThemeNotFoundError(theme_id)
        dept_ids = await resolve_department_ids(self._dept_repo, viewer_user_id, request_id)
        ctx = access_input(theme, viewer_user_id, viewer_role, dept_ids)
        if not ThemeVisibilityPolicy.can_access(ctx):
            raise DocumentThemeNotFoundError(theme_id)
        usage = await self._repo.count_usage(theme_id, request_id)
        return to_detail(theme, ctx, usage)
