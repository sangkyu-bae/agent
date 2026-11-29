"""ListDocumentThemesUseCase: 목록 (scope=mine|accessible, Design §4.1·D16)."""
from src.application.document_theme.schemas import (
    THEME_LIST_SCOPES,
    ListDocumentThemesResponse,
    access_input,
    to_summary,
)
from src.application.document_theme.viewer import resolve_department_ids
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class ListDocumentThemesUseCase:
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
        self,
        viewer_user_id: str,
        viewer_role: str,
        scope: str,
        search: str | None,
        page: int,
        size: int,
        request_id: str,
    ) -> ListDocumentThemesResponse:
        if scope not in THEME_LIST_SCOPES:
            raise ValueError(f"scope: {', '.join(THEME_LIST_SCOPES)} 중 하나여야 합니다")
        dept_ids = await resolve_department_ids(self._dept_repo, viewer_user_id, request_id)
        themes, total = await self._repo.list_accessible(
            viewer_user_id=viewer_user_id,
            viewer_department_ids=dept_ids,
            scope=scope,
            search=search or None,
            page=page,
            size=size,
            request_id=request_id,
        )
        usage = await self._repo.count_usage_bulk([t.id for t in themes], request_id)
        summaries = [
            to_summary(
                t, access_input(t, viewer_user_id, viewer_role, dept_ids), usage.get(t.id, 0)
            )
            for t in themes
        ]
        return ListDocumentThemesResponse(themes=summaries, total=total, page=page, size=size)
