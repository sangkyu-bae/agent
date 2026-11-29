"""UpdateDocumentThemeUseCase: 테마 부분 수정 (소유자만, Design §4.2).

- 없음·삭제됨·열람 불가 → DocumentThemeNotFoundError (존재 비노출)
- 열람 가능하지만 소유자 아님 → PermissionError
- spec은 받은 dict를 기본값 기준으로 복원한다(화면은 항상 전체 spec을 보낸다).
"""
from datetime import datetime, timezone

from src.application.document_theme.schemas import (
    DocumentThemeDetail,
    UpdateDocumentThemeRequest,
    access_input,
    to_detail,
)
from src.application.document_theme.viewer import (
    ensure_owner_department,
    resolve_department_ids,
)
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.exceptions import DocumentThemeNotFoundError
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.policies import (
    ThemeLogoPolicy,
    ThemeMetaPolicy,
    ThemeSpecPolicy,
    ThemeVisibilityPolicy,
)
from src.domain.document_theme.schemas import ThemeSpec, ThemeVisibility
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class UpdateDocumentThemeUseCase:
    def __init__(
        self,
        repository: DocumentThemeRepositoryInterface,
        dept_repo: DepartmentRepositoryInterface | None,
        logger: LoggerInterface,
        logo_max_kb: int = 200,
    ) -> None:
        self._repo = repository
        self._dept_repo = dept_repo
        self._logger = logger
        self._logo_max_kb = logo_max_kb

    async def execute(
        self,
        theme_id: str,
        request: UpdateDocumentThemeRequest,
        viewer_user_id: str,
        viewer_role: str,
        request_id: str,
    ) -> DocumentThemeDetail:
        self._logger.info(
            "UpdateDocumentThemeUseCase start", request_id=request_id, theme_id=theme_id
        )
        theme = await self._repo.find_by_id(theme_id, request_id)
        if theme is None or not theme.is_active:
            raise DocumentThemeNotFoundError(theme_id)
        dept_ids = await resolve_department_ids(self._dept_repo, viewer_user_id, request_id)
        ctx = access_input(theme, viewer_user_id, viewer_role, dept_ids)
        if not ThemeVisibilityPolicy.can_edit(ctx):
            if not ThemeVisibilityPolicy.can_access(ctx):
                raise DocumentThemeNotFoundError(theme_id)
            raise PermissionError("테마 수정 권한이 없습니다.")

        if request.name is not None:
            ThemeMetaPolicy.validate_name(request.name)
        if request.description is not None:
            ThemeMetaPolicy.validate_description(request.description)
        if request.visibility is not None:
            ThemeMetaPolicy.validate_visibility(
                request.visibility, request.department_id or theme.department_id
            )
        await ensure_owner_department(
            self._dept_repo,
            theme.user_id,
            request.visibility or theme.visibility.value,
            request.department_id,
            request_id,
        )
        spec = (
            ThemeSpecPolicy.clean(ThemeSpec.from_dict(request.spec))
            if request.spec is not None
            else None
        )
        if request.logo_specified:
            if request.logo_data_url:
                theme.set_logo(
                    *ThemeLogoPolicy.parse_data_url(request.logo_data_url, self._logo_max_kb)
                )
            else:
                theme.set_logo(None, None)

        theme.apply_update(
            name=request.name.strip() if request.name is not None else None,
            description=request.description,
            spec=spec,
            visibility=ThemeVisibility(request.visibility) if request.visibility else None,
            department_id=request.department_id,
        )
        theme.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)
        updated = await self._repo.update(theme, request_id)
        usage = await self._repo.count_usage(theme_id, request_id)
        self._logger.info("UpdateDocumentThemeUseCase done", request_id=request_id)
        return to_detail(updated, ctx, usage)
