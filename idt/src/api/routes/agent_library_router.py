"""사이드바 즐겨찾기·폴더 API — sidebar-agent-folders Design §4.

main.py 에서 agent_builder_router 보다 먼저 include 한다. `GET /agents/my/sidebar` 는 2단 경로라
`GET /agents/{agent_id}` 와 겹치지 않지만 등록 순서로 한 번 더 막는다.
도메인 오류 → HTTP 매핑은 Design §6.1 (타 사용자 자원은 404로 존재 여부를 숨긴다).
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status

from src.application.agent_folder.schemas import (
    AgentFoldersResponse,
    CreateFolderRequest,
    FavoriteResponse,
    FolderResponse,
    RenameFolderRequest,
    SetAgentFoldersRequest,
    SidebarLibraryResponse,
)
from src.domain.agent_folder.errors import (
    AgentFolderError,
    AgentNotInLibraryError,
    FolderNotFoundError,
)
from src.domain.auth.entities import User
from src.interfaces.dependencies.auth import get_current_user

router = APIRouter(tags=["Agent Library"])


def get_sidebar_library_use_case():
    raise NotImplementedError


def get_favorite_use_case():
    raise NotImplementedError


def get_folder_use_case():
    raise NotImplementedError


def get_set_agent_folders_use_case():
    raise NotImplementedError


def _http_error(e: AgentFolderError) -> HTTPException:
    if isinstance(e, (AgentNotInLibraryError, FolderNotFoundError)):
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    return HTTPException(status_code=422, detail=str(e))


@router.get("/api/v1/agents/my/sidebar", response_model=SidebarLibraryResponse)
async def get_sidebar_library(
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_sidebar_library_use_case),
):
    """사이드바 라이브러리 전체 (에이전트 500개 상한 + 폴더)."""
    return await use_case.execute(str(current_user.id), str(uuid.uuid4()))


async def _set_favorite(use_case, user: User, agent_id: str, on: bool):
    try:
        return await use_case.set_favorite(
            str(user.id), agent_id, on, str(uuid.uuid4())
        )
    except AgentFolderError as e:
        raise _http_error(e)


@router.put("/api/v1/agents/{agent_id}/favorite", response_model=FavoriteResponse)
async def add_favorite(
    agent_id: str,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_favorite_use_case),
):
    """즐겨찾기 켜기 (멱등)."""
    return await _set_favorite(use_case, current_user, agent_id, True)


@router.delete("/api/v1/agents/{agent_id}/favorite", response_model=FavoriteResponse)
async def remove_favorite(
    agent_id: str,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_favorite_use_case),
):
    """즐겨찾기 끄기 (멱등)."""
    return await _set_favorite(use_case, current_user, agent_id, False)


@router.put("/api/v1/agents/{agent_id}/folders", response_model=AgentFoldersResponse)
async def set_agent_folders(
    agent_id: str,
    body: SetAgentFoldersRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_set_agent_folders_use_case),
):
    """에이전트의 폴더 소속 집합 교체 (남의 폴더가 섞이면 전체 거절)."""
    try:
        return await use_case.execute(
            str(current_user.id), agent_id, body.folder_ids, str(uuid.uuid4())
        )
    except AgentFolderError as e:
        raise _http_error(e)


@router.post(
    "/api/v1/agent-folders",
    response_model=FolderResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_folder(
    body: CreateFolderRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_folder_use_case),
):
    """폴더 생성."""
    try:
        return await use_case.create(str(current_user.id), body.name, str(uuid.uuid4()))
    except AgentFolderError as e:
        raise _http_error(e)


@router.patch("/api/v1/agent-folders/{folder_id}", response_model=FolderResponse)
async def rename_folder(
    folder_id: str,
    body: RenameFolderRequest,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_folder_use_case),
):
    """폴더 이름 변경."""
    try:
        return await use_case.rename(
            str(current_user.id), folder_id, body.name, str(uuid.uuid4())
        )
    except AgentFolderError as e:
        raise _http_error(e)


@router.delete(
    "/api/v1/agent-folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def delete_folder(
    folder_id: str,
    current_user: User = Depends(get_current_user),
    use_case=Depends(get_folder_use_case),
):
    """폴더 삭제 — 소속만 정리하고 에이전트·즐겨찾기는 그대로 둔다."""
    try:
        await use_case.delete(str(current_user.id), folder_id, str(uuid.uuid4()))
    except AgentFolderError as e:
        raise _http_error(e)
