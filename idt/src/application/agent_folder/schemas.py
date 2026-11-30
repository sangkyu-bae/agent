"""agent_folder 요청·응답 스키마 — Design §4.2."""

from pydantic import BaseModel, Field

from src.application.agent_builder.schemas import MyAgentSummary
from src.domain.agent_folder.policies import FolderLimitPolicy


class SidebarAgentSummary(MyAgentSummary):
    """채팅 헤더의 toAgentSummary()가 그대로 동작하도록 MyAgentSummary를 상속한다.

    is_pinned는 호환용으로 is_favorite와 같은 값을 넣는다.
    """

    is_favorite: bool = False
    folder_ids: list[str] = []


class SidebarFolder(BaseModel):
    folder_id: str
    name: str
    created_at: str


class SidebarLibraryResponse(BaseModel):
    agents: list[SidebarAgentSummary]
    folders: list[SidebarFolder]
    total: int
    truncated: bool


class FavoriteResponse(BaseModel):
    agent_id: str
    is_favorite: bool


class AgentFoldersResponse(BaseModel):
    agent_id: str
    folder_ids: list[str]


class FolderResponse(BaseModel):
    folder_id: str
    name: str
    created_at: str


class CreateFolderRequest(BaseModel):
    # 길이·공백 검사는 도메인 정책이 맡아 422 사유 문구를 통일한다.
    name: str = Field(..., max_length=200)


class RenameFolderRequest(BaseModel):
    name: str = Field(..., max_length=200)


class SetAgentFoldersRequest(BaseModel):
    folder_ids: list[str] = Field(
        default_factory=list, max_length=FolderLimitPolicy.MAX_FOLDERS_PER_USER
    )
