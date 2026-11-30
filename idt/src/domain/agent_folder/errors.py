"""agent_folder 도메인 오류 — Design §6.1. 라우터가 HTTP 상태로 바꾼다."""


class AgentFolderError(Exception):
    """agent_folder 도메인 오류 기반 클래스."""


class AgentNotInLibraryError(AgentFolderError):
    """라이브러리(소유·포크·구독 중) 밖이거나 삭제된 에이전트 → 404."""

    def __init__(self) -> None:
        super().__init__("에이전트를 찾을 수 없습니다")


class FolderNotFoundError(AgentFolderError):
    """없는 폴더·타 사용자 폴더 → 404 (존재 여부를 노출하지 않는다)."""

    def __init__(self) -> None:
        super().__init__("폴더를 찾을 수 없습니다")


class FolderNameInvalidError(AgentFolderError):
    """빈 이름·30자 초과 → 422."""

    def __init__(self) -> None:
        super().__init__("폴더 이름은 1~30자로 입력하세요")


class FolderNameDuplicateError(AgentFolderError):
    """같은 사용자 안 같은 이름 → 422."""

    def __init__(self) -> None:
        super().__init__("같은 이름의 폴더가 이미 있습니다")


class FolderLimitExceededError(AgentFolderError):
    """사용자당 폴더 상한 초과 → 422."""

    def __init__(self) -> None:
        super().__init__("폴더는 50개까지 만들 수 있습니다")
