"""agent_folder 정책 — Design §3.1, Plan FR-10."""

from src.domain.agent_folder.errors import FolderNameInvalidError


class FolderNamePolicy:
    MAX_LENGTH = 30

    @staticmethod
    def normalize(raw: str) -> str:
        """앞뒤 공백을 지우고 1~30자인지 검사한다. 위반 시 FolderNameInvalidError."""
        name = (raw or "").strip()
        if not name or len(name) > FolderNamePolicy.MAX_LENGTH:
            raise FolderNameInvalidError()
        return name


class FolderLimitPolicy:
    MAX_FOLDERS_PER_USER = 50

    @staticmethod
    def can_create(current_count: int) -> bool:
        return current_count < FolderLimitPolicy.MAX_FOLDERS_PER_USER


class SidebarLibraryPolicy:
    """사이드바 조회 상한 — Plan FR-01 (서버 상한 500)."""

    MAX_AGENTS = 500
