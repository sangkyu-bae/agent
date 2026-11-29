"""CreateDocumentThemeUseCase: 테마 생성 (Design §4.2)."""
import uuid
from datetime import datetime, timezone

from src.application.document_theme.schemas import (
    CreateDocumentThemeRequest,
    DocumentThemeDetail,
    access_input,
    to_detail,
)
from src.application.document_theme.viewer import ensure_owner_department
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.policies import (
    ThemeLogoPolicy,
    ThemeMetaPolicy,
    ThemeSpecPolicy,
)
from src.domain.document_theme.schemas import (
    THEME_STATUS_ACTIVE,
    DocumentTheme,
    ThemeSpec,
    ThemeVisibility,
)
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class CreateDocumentThemeUseCase:
    def __init__(
        self,
        repository: DocumentThemeRepositoryInterface,
        logger: LoggerInterface,
        logo_max_kb: int = 200,
        dept_repo: DepartmentRepositoryInterface | None = None,
    ) -> None:
        self._repo = repository
        self._dept_repo = dept_repo
        self._logger = logger
        self._logo_max_kb = logo_max_kb

    async def execute(
        self, request: CreateDocumentThemeRequest, viewer_user_id: str, request_id: str
    ) -> DocumentThemeDetail:
        self._logger.info("CreateDocumentThemeUseCase start", request_id=request_id)
        ThemeMetaPolicy.validate_name(request.name)
        ThemeMetaPolicy.validate_description(request.description)
        ThemeMetaPolicy.validate_visibility(request.visibility, request.department_id)
        spec = ThemeSpecPolicy.clean(ThemeSpec.from_dict(request.spec))
        await ensure_owner_department(
            self._dept_repo, viewer_user_id, request.visibility, request.department_id,
            request_id,
        )
        logo, mime = (
            ThemeLogoPolicy.parse_data_url(request.logo_data_url, self._logo_max_kb)
            if request.logo_data_url
            else (None, None)
        )

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        theme = DocumentTheme(
            id=str(uuid.uuid4()),
            user_id=viewer_user_id,
            name=request.name.strip(),
            description=request.description,
            spec=spec,
            logo=logo,
            logo_mime=mime,
            visibility=ThemeVisibility(request.visibility),
            department_id=request.department_id,
            status=THEME_STATUS_ACTIVE,
            created_at=now,
            updated_at=now,
        )
        saved = await self._repo.save(theme, request_id)
        self._logger.info(
            "CreateDocumentThemeUseCase done", request_id=request_id, theme_id=saved.id
        )
        return to_detail(saved, access_input(saved, viewer_user_id, "user", []), usage_count=0)
