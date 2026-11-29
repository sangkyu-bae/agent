"""ThemeAccessChecker: 문서 유형 ↔ 테마 연결 시 권한 검사 (Design §1.2·D12).

권한은 연결할 때만 검사한다. 실행 시점에는 status='active' 여부만 본다(스킬 부착 선례).
"""
from dataclasses import dataclass

from src.application.document_theme.schemas import access_input
from src.application.document_theme.viewer import resolve_department_ids
from src.domain.department.interfaces import DepartmentRepositoryInterface
from src.domain.document_theme.exceptions import ThemeNotUsableError
from src.domain.document_theme.interfaces import DocumentThemeRepositoryInterface
from src.domain.document_theme.policies import ThemeVisibilityPolicy
from src.domain.document_theme.schemas import DocumentTheme
from src.domain.logging.interfaces.logger_interface import LoggerInterface


@dataclass(frozen=True)
class ThemeLinkInfo:
    """에이전트 조회 화면용 연결 상태. 열람 권한이 없으면 이름도 숨긴다."""

    name: str | None
    available: bool


class ThemeAccessChecker:
    def __init__(
        self,
        repository: DocumentThemeRepositoryInterface,
        dept_repo: DepartmentRepositoryInterface | None,
        logger: LoggerInterface,
    ) -> None:
        self._repo = repository
        self._dept_repo = dept_repo
        self._logger = logger

    async def ensure_usable(
        self, theme_id: str, viewer_user_id: str, request_id: str
    ) -> DocumentTheme:
        theme = await self._repo.find_by_id(theme_id, request_id)
        if theme is None or not theme.is_active or not await self._can_access(
            theme, viewer_user_id, request_id
        ):
            self._logger.warning(
                "document theme not usable", request_id=request_id, theme_id=theme_id
            )
            raise ThemeNotUsableError(
                "theme_id: 사용할 수 없는 테마입니다(삭제되었거나 열람 권한이 없음)"
            )
        return theme

    async def describe(
        self, theme_id: str, viewer_user_id: str, request_id: str
    ) -> ThemeLinkInfo:
        theme = await self._repo.find_by_id(theme_id, request_id)
        if theme is None or not await self._can_access(theme, viewer_user_id, request_id):
            return ThemeLinkInfo(name=None, available=False)
        return ThemeLinkInfo(name=theme.name, available=theme.is_active)

    async def _can_access(
        self, theme: DocumentTheme, viewer_user_id: str, request_id: str
    ) -> bool:
        dept_ids = await resolve_department_ids(self._dept_repo, viewer_user_id, request_id)
        return ThemeVisibilityPolicy.can_access(
            access_input(theme, viewer_user_id, "user", dept_ids)
        )
