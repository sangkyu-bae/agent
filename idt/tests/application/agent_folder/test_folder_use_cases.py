"""FolderUseCase · SetAgentFoldersUseCase · FavoriteUseCase — Design §4.2, §8.2 B2~B8."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from src.application.agent_folder.favorite_use_case import FavoriteUseCase
from src.application.agent_folder.folder_use_case import FolderUseCase
from src.application.agent_folder.set_agent_folders_use_case import SetAgentFoldersUseCase
from src.domain.agent_folder.errors import (
    AgentNotInLibraryError,
    FolderLimitExceededError,
    FolderNameDuplicateError,
    FolderNameInvalidError,
    FolderNotFoundError,
)
from tests.application.agent_folder.fakes import (
    FakeFavoriteRepo,
    FakeFolderRepo,
    FakeReader,
    library_agent,
)


class TestFolderUseCase:
    def _uc(self, repo):
        return FolderUseCase(folder_repo=repo, logger=MagicMock())

    async def test_create_normalizes_name(self):
        repo = FakeFolderRepo()
        res = await self._uc(repo).create("7", "  심사  ", "r")
        assert res.name == "심사"
        assert repo.folders[res.folder_id].user_id == "7"

    async def test_create_rejects_invalid_name(self):
        with pytest.raises(FolderNameInvalidError):
            await self._uc(FakeFolderRepo()).create("7", "", "r")

    async def test_create_blocks_51st_folder(self):
        repo = FakeFolderRepo()
        for i in range(50):
            repo.seed(f"f{i}", f"n{i}")
        with pytest.raises(FolderLimitExceededError):
            await self._uc(repo).create("7", "new", "r")

    async def test_other_users_folders_do_not_count_toward_limit(self):
        repo = FakeFolderRepo()
        for i in range(50):
            repo.seed(f"f{i}", f"n{i}", user_id="9")
        res = await self._uc(repo).create("7", "new", "r")
        assert res.name == "new"

    async def test_create_rejects_duplicate_name_case_insensitive(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "Work")
        with pytest.raises(FolderNameDuplicateError):
            await self._uc(repo).create("7", "work", "r")

    async def test_rename(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "심사")
        res = await self._uc(repo).rename("7", "f1", " 심사 2팀 ", "r")
        assert res.name == "심사 2팀"
        assert repo.folders["f1"].name == "심사 2팀"

    async def test_rename_to_same_name_is_allowed(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "심사")
        res = await self._uc(repo).rename("7", "f1", "심사", "r")
        assert res.name == "심사"

    async def test_rename_to_other_folders_name_is_duplicate(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "a")
        repo.seed("f2", "b")
        with pytest.raises(FolderNameDuplicateError):
            await self._uc(repo).rename("7", "f1", "B", "r")

    async def test_rename_other_users_folder_is_not_found(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "a", user_id="9")
        with pytest.raises(FolderNotFoundError):
            await self._uc(repo).rename("7", "f1", "x", "r")

    async def test_delete(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "a")
        repo.items.add(("f1", "agent-1"))
        await self._uc(repo).delete("7", "f1", "r")
        assert "f1" not in repo.folders
        assert repo.items == set()

    async def test_delete_other_users_folder_is_not_found(self):
        repo = FakeFolderRepo()
        repo.seed("f1", "a", user_id="9")
        with pytest.raises(FolderNotFoundError):
            await self._uc(repo).delete("7", "f1", "r")
        assert "f1" in repo.folders


class TestSetAgentFoldersUseCase:
    def _uc(self, reader, repo):
        return SetAgentFoldersUseCase(reader=reader, folder_repo=repo, logger=MagicMock())

    async def test_replaces_set(self):
        repo = FakeFolderRepo()
        for f in ("A", "B", "C"):
            repo.seed(f, f.lower())
        uc = self._uc(FakeReader([library_agent("agent-1")]), repo)
        await uc.execute("7", "agent-1", ["A", "B"], "r")
        res = await uc.execute("7", "agent-1", ["B", "C", "C"], "r")
        assert res.folder_ids == ["B", "C"]
        assert {f for f, a in repo.items if a == "agent-1"} == {"B", "C"}

    async def test_empty_list_removes_from_all_folders(self):
        repo = FakeFolderRepo()
        repo.seed("A", "a")
        repo.items.add(("A", "agent-1"))
        res = await self._uc(FakeReader([library_agent("agent-1")]), repo).execute(
            "7", "agent-1", [], "r"
        )
        assert res.folder_ids == []
        assert repo.items == set()

    async def test_rejects_whole_request_when_any_folder_is_foreign(self):
        """B5: 본인 폴더 + 타인 폴더 → 전체 거절, 기존 소속 유지."""
        repo = FakeFolderRepo()
        repo.seed("A", "a")
        repo.seed("Z", "z", user_id="9")
        repo.items.add(("A", "agent-1"))
        with pytest.raises(FolderNotFoundError):
            await self._uc(FakeReader([library_agent("agent-1")]), repo).execute(
                "7", "agent-1", ["A", "Z"], "r"
            )
        assert repo.items == {("A", "agent-1")}
        assert repo.calls["replace_agent_folders"] == 0

    async def test_rejects_agent_outside_library(self):
        repo = FakeFolderRepo()
        repo.seed("A", "a")
        with pytest.raises(AgentNotInLibraryError):
            await self._uc(FakeReader([]), repo).execute("7", "agent-1", ["A"], "r")


class TestFavoriteUseCase:
    def _uc(self, reader, favs):
        return FavoriteUseCase(reader=reader, favorite_repo=favs, logger=MagicMock())

    async def test_turn_on_twice_keeps_one_row(self):
        favs = FakeFavoriteRepo()
        uc = self._uc(FakeReader([library_agent("agent-1")]), favs)
        await uc.set_favorite("7", "agent-1", True, "r")
        res = await uc.set_favorite("7", "agent-1", True, "r")
        assert res.is_favorite is True
        assert favs.rows == {("7", "agent-1")}

    async def test_turn_off(self):
        favs = FakeFavoriteRepo()
        favs.rows.add(("7", "agent-1"))
        res = await self._uc(FakeReader([library_agent("agent-1")]), favs).set_favorite(
            "7", "agent-1", False, "r"
        )
        assert res.agent_id == "agent-1"
        assert res.is_favorite is False
        assert favs.rows == set()

    async def test_rejects_agent_outside_library(self):
        favs = FakeFavoriteRepo()
        with pytest.raises(AgentNotInLibraryError):
            await self._uc(FakeReader([]), favs).set_favorite("7", "agent-1", True, "r")
        assert favs.rows == set()
