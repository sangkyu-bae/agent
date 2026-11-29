"""API 테스트: 사이드바 즐겨찾기·폴더 라우터 — sidebar-agent-folders Design §4, §6.1 (B18)."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.routes.agent_library_router import (
    get_favorite_use_case,
    get_folder_use_case,
    get_set_agent_folders_use_case,
    get_sidebar_library_use_case,
)
from src.api.routes.agent_library_router import router
from src.application.agent_folder.schemas import (
    AgentFoldersResponse,
    FavoriteResponse,
    FolderResponse,
    SidebarAgentSummary,
    SidebarFolder,
    SidebarLibraryResponse,
)
from src.domain.agent_folder.errors import (
    AgentNotInLibraryError,
    FolderLimitExceededError,
    FolderNameDuplicateError,
    FolderNameInvalidError,
    FolderNotFoundError,
)
from src.interfaces.dependencies.auth import get_current_user

FOLDER = FolderResponse(folder_id="f-1", name="심사", created_at="2026-11-30T09:00:00")


@pytest.fixture
def ucs():
    sidebar = MagicMock()
    sidebar.execute = AsyncMock(
        return_value=SidebarLibraryResponse(
            agents=[
                SidebarAgentSummary(
                    agent_id="a-1",
                    name="여신 심사 보조",
                    description="",
                    source_type="subscribed",
                    visibility="public",
                    temperature=0.3,
                    owner_user_id="9",
                    is_pinned=True,
                    created_at="2026-11-30T09:00:00",
                    is_favorite=True,
                    folder_ids=["f-1"],
                )
            ],
            folders=[SidebarFolder(folder_id="f-1", name="심사", created_at="2026-11-30T09:00:00")],
            total=1,
            truncated=False,
        )
    )
    favorite = MagicMock()
    favorite.set_favorite = AsyncMock(
        side_effect=lambda user_id, agent_id, on, rid: FavoriteResponse(
            agent_id=agent_id, is_favorite=on
        )
    )
    folder = MagicMock()
    folder.create = AsyncMock(return_value=FOLDER)
    folder.rename = AsyncMock(return_value=FOLDER)
    folder.delete = AsyncMock(return_value=None)
    set_folders = MagicMock()
    set_folders.execute = AsyncMock(
        side_effect=lambda user_id, agent_id, ids, rid: AgentFoldersResponse(
            agent_id=agent_id, folder_ids=ids
        )
    )
    return {"sidebar": sidebar, "favorite": favorite, "folder": folder, "set": set_folders}


@pytest.fixture
def client(ucs):
    app = FastAPI()
    app.include_router(router)
    user = MagicMock()
    user.id = 7
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_sidebar_library_use_case] = lambda: ucs["sidebar"]
    app.dependency_overrides[get_favorite_use_case] = lambda: ucs["favorite"]
    app.dependency_overrides[get_folder_use_case] = lambda: ucs["folder"]
    app.dependency_overrides[get_set_agent_folders_use_case] = lambda: ucs["set"]
    return TestClient(app)


class TestSidebar:
    def test_returns_library(self, client, ucs):
        res = client.get("/api/v1/agents/my/sidebar")
        assert res.status_code == 200
        body = res.json()
        assert set(body) == {"agents", "folders", "total", "truncated"}
        agent = body["agents"][0]
        assert agent["is_favorite"] is True
        assert agent["is_pinned"] is True
        assert agent["folder_ids"] == ["f-1"]
        assert agent["openers"] == []
        assert body["folders"][0] == {
            "folder_id": "f-1",
            "name": "심사",
            "created_at": "2026-11-30T09:00:00",
        }
        assert ucs["sidebar"].execute.await_args.args[0] == "7"

    def test_requires_auth(self, ucs):
        app = FastAPI()
        app.include_router(router)
        app.dependency_overrides[get_sidebar_library_use_case] = lambda: ucs["sidebar"]
        res = TestClient(app).get("/api/v1/agents/my/sidebar")
        assert res.status_code in (401, 403)


class TestFavorite:
    def test_put_turns_on(self, client, ucs):
        res = client.put("/api/v1/agents/a-1/favorite")
        assert res.status_code == 200
        assert res.json() == {"agent_id": "a-1", "is_favorite": True}
        assert ucs["favorite"].set_favorite.await_args.args[:3] == ("7", "a-1", True)

    def test_delete_turns_off(self, client, ucs):
        res = client.delete("/api/v1/agents/a-1/favorite")
        assert res.status_code == 200
        assert res.json() == {"agent_id": "a-1", "is_favorite": False}

    def test_not_in_library_is_404(self, client, ucs):
        ucs["favorite"].set_favorite.side_effect = AgentNotInLibraryError()
        res = client.put("/api/v1/agents/a-1/favorite")
        assert res.status_code == 404
        assert res.json()["detail"] == "에이전트를 찾을 수 없습니다"


class TestAgentFolders:
    def test_put_replaces(self, client, ucs):
        res = client.put("/api/v1/agents/a-1/folders", json={"folder_ids": ["f-1", "f-2"]})
        assert res.status_code == 200
        assert res.json() == {"agent_id": "a-1", "folder_ids": ["f-1", "f-2"]}

    def test_foreign_folder_is_404(self, client, ucs):
        ucs["set"].execute.side_effect = FolderNotFoundError()
        res = client.put("/api/v1/agents/a-1/folders", json={"folder_ids": ["x"]})
        assert res.status_code == 404
        assert res.json()["detail"] == "폴더를 찾을 수 없습니다"

    def test_agent_not_in_library_is_404(self, client, ucs):
        ucs["set"].execute.side_effect = AgentNotInLibraryError()
        res = client.put("/api/v1/agents/a-1/folders", json={"folder_ids": []})
        assert res.status_code == 404

    def test_more_than_50_ids_is_422(self, client):
        res = client.put(
            "/api/v1/agents/a-1/folders", json={"folder_ids": [f"f{i}" for i in range(51)]}
        )
        assert res.status_code == 422


class TestFolders:
    def test_create_201(self, client, ucs):
        res = client.post("/api/v1/agent-folders", json={"name": "심사"})
        assert res.status_code == 201
        assert res.json()["folder_id"] == "f-1"
        assert ucs["folder"].create.await_args.args[:2] == ("7", "심사")

    @pytest.mark.parametrize(
        "error, detail",
        [
            (FolderNameInvalidError(), "폴더 이름은 1~30자로 입력하세요"),
            (FolderNameDuplicateError(), "같은 이름의 폴더가 이미 있습니다"),
            (FolderLimitExceededError(), "폴더는 50개까지 만들 수 있습니다"),
        ],
    )
    def test_create_422(self, client, ucs, error, detail):
        ucs["folder"].create.side_effect = error
        res = client.post("/api/v1/agent-folders", json={"name": "x"})
        assert res.status_code == 422
        assert res.json()["detail"] == detail

    def test_rename_200(self, client, ucs):
        res = client.patch("/api/v1/agent-folders/f-1", json={"name": "심사 2팀"})
        assert res.status_code == 200
        assert ucs["folder"].rename.await_args.args[:3] == ("7", "f-1", "심사 2팀")

    def test_rename_other_users_folder_404(self, client, ucs):
        ucs["folder"].rename.side_effect = FolderNotFoundError()
        res = client.patch("/api/v1/agent-folders/f-1", json={"name": "x"})
        assert res.status_code == 404

    def test_rename_duplicate_422(self, client, ucs):
        ucs["folder"].rename.side_effect = FolderNameDuplicateError()
        res = client.patch("/api/v1/agent-folders/f-1", json={"name": "x"})
        assert res.status_code == 422

    def test_delete_204(self, client, ucs):
        res = client.delete("/api/v1/agent-folders/f-1")
        assert res.status_code == 204
        assert ucs["folder"].delete.await_args.args[:2] == ("7", "f-1")

    def test_delete_404(self, client, ucs):
        ucs["folder"].delete.side_effect = FolderNotFoundError()
        res = client.delete("/api/v1/agent-folders/f-1")
        assert res.status_code == 404
