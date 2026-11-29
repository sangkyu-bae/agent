"""DeleteDocumentThemeUseCase: 소프트 삭제 (소유자 또는 admin, Design §4.2·D7).

참조 중인 문서 유형은 그대로 두고, 실행 시 테마 없이 생성한다.
"""
from src.application.document_theme.schemas import access_input
from src.application.document_theme.viewer import resolve_department_ids
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.exceptions import DocumentThemeNotFoundError
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.policies import ThemeVisibilityPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class DeleteDocumentThemeUseCase:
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
    ) -> None:
        self._logger.info(
            "DeleteDocumentThemeUseCase start", request_id=request_id, theme_id=theme_id
        )
        theme = await self._repo.find_by_id(theme_id, request_id)
        if theme is None or not theme.is_active:
            raise DocumentThemeNotFoundError(theme_id)
        dept_ids = await resolve_department_ids(self._dept_repo, viewer_user_id, request_id)
        ctx = access_input(theme, viewer_user_id, viewer_role, dept_ids)
        if not ThemeVisibilityPolicy.can_delete(ctx):
            if not ThemeVisibilityPolicy.can_access(ctx):
                raise DocumentThemeNotFoundError(theme_id)
            raise PermissionError("테마 삭제 권한이 없습니다.")
        await self._repo.soft_delete(theme_id, request_id)
        self._logger.info("DeleteDocumentThemeUseCase done", request_id=request_id)
