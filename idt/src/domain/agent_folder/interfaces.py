"""agent_folder 저장소·조회 포트 — Design §2.3, §9."""

from abc import ABC, abstractmethod

from src.domain.agent_folder.entities import AgentFolder, LibraryAgent


class AgentFolderRepositoryInterface(ABC):
    """폴더와 폴더 소속(agent_folder_item). 모든 조회·변경은 user_id로 범위를 제한한다."""

    @abstractmethod
    async def list_by_user(self, user_id: str, request_id: str) -> list[AgentFolder]:
        """사용자 폴더 전체, 이름 오름차순."""

    @abstractmethod
    async def count_by_user(self, user_id: str, request_id: str) -> int:
        """사용자 폴더 수."""

    @abstractmethod
    async def find_by_id(
        self, user_id: str, folder_id: str, request_id: str
    ) -> AgentFolder | None:
        """본인 폴더만 반환. 타 사용자 폴더는 None."""

    @abstractmethod
    async def name_exists(
        self,
        user_id: str,
        name: str,
        request_id: str,
        exclude_folder_id: str | None = None,
    ) -> bool:
        """대소문자 구분 없이 같은 이름 폴더가 있는지."""

    @abstractmethod
    async def create(self, folder: AgentFolder, request_id: str) -> AgentFolder:
        """INSERT. 같은 이름 UQ 위반은 FolderNameDuplicateError."""

    @abstractmethod
    async def rename(
        self, folder: AgentFolder, request_id: str
    ) -> AgentFolder:
        """name·updated_at UPDATE. 같은 이름 UQ 위반은 FolderNameDuplicateError."""

    @abstractmethod
    async def delete(self, user_id: str, folder_id: str, request_id: str) -> bool:
        """폴더와 소속 행 삭제. 본인 폴더가 아니면 False."""

    @abstractmethod
    async def list_items_by_user(
        self, user_id: str, request_id: str
    ) -> dict[str, list[str]]:
        """사용자 폴더의 소속 행 → {agent_id: [folder_id, ...]}."""

    @abstractmethod
    async def replace_agent_folders(
        self, user_id: str, agent_id: str, folder_ids: list[str], request_id: str
    ) -> None:
        """사용자 폴더 범위에서 agent_id의 소속을 folder_ids로 교체한다."""

    @abstractmethod
    async def delete_items_for_agent(
        self, agent_id: str, request_id: str, user_id: str | None = None
    ) -> int:
        """agent_id 소속 행 삭제. user_id가 있으면 그 사용자 폴더 범위만."""

    @abstractmethod
    async def move_agent_items(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        """사용자 폴더 범위에서 old → new로 소속을 옮긴다 (중복은 합친다)."""


class AgentFavoriteRepositoryInterface(ABC):
    @abstractmethod
    async def list_agent_ids(self, user_id: str, request_id: str) -> set[str]:
        """사용자 즐겨찾기 agent_id 집합."""

    @abstractmethod
    async def add(self, user_id: str, agent_id: str, request_id: str) -> None:
        """멱등 추가."""

    @abstractmethod
    async def remove(self, user_id: str, agent_id: str, request_id: str) -> None:
        """멱등 삭제."""

    @abstractmethod
    async def delete_for_agent(
        self, agent_id: str, request_id: str, user_id: str | None = None
    ) -> int:
        """agent_id 즐겨찾기 삭제. user_id가 있으면 그 사용자만."""

    @abstractmethod
    async def move(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        """old 즐겨찾기를 new로 옮긴다 (이미 있으면 old만 지운다)."""


class AgentLibraryReaderInterface(ABC):
    """사이드바용 요약 조회 — 소유·포크·구독 중이며 삭제되지 않은 에이전트."""

    @abstractmethod
    async def list_library(
        self, user_id: str, limit: int, request_id: str
    ) -> list[LibraryAgent]:
        """created_at 내림차순, 최대 limit건. 1쿼리."""

    @abstractmethod
    async def is_in_library(
        self, user_id: str, agent_id: str, request_id: str
    ) -> bool:
        """agent_id가 사용자 라이브러리 안에 있는지."""
