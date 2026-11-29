"""AgentFolderRepository — SQLite 실세션. Design §3.3, §4.2."""

from __future__ import annotations

from datetime import timedelta

import pytest

from src.domain.agent_folder.entities import AgentFolder
from src.domain.agent_folder.errors import FolderNameDuplicateError
from src.infrastructure.agent_folder.folder_repository import AgentFolderRepository
from tests.infrastructure.agent_folder.conftest import NOW


def _folder(fid: str, name: str, user_id: str = "7", offset: int = 0) -> AgentFolder:
    at = NOW + timedelta(seconds=offset)
    return AgentFolder(
        id=fid, user_id=user_id, name=name, sort_order=0, created_at=at, updated_at=at
    )


async def _seed(factory, logger, *folders: AgentFolder) -> None:
    async with factory() as s:
        repo = AgentFolderRepository(s, logger)
        for f in folders:
            await repo.create(f, "r")
        await s.commit()


class TestFolderCrud:
    async def test_list_by_user_sorted_by_name_and_scoped(self, factory, logger):
        await _seed(
            factory,
            logger,
            _folder("f1", "심사"),
            _folder("f2", "마케팅"),
            _folder("f3", "남의 폴더", user_id="9"),
        )
        async with factory() as s:
            folders = await AgentFolderRepository(s, logger).list_by_user("7", "r")
        assert [f.name for f in folders] == ["마케팅", "심사"]

    async def test_count_by_user(self, factory, logger):
        await _seed(factory, logger, _folder("f1", "a"), _folder("f2", "b"),
                    _folder("f3", "c", user_id="9"))
        async with factory() as s:
            assert await AgentFolderRepository(s, logger).count_by_user("7", "r") == 2

    async def test_find_by_id_hides_other_users_folder(self, factory, logger):
        await _seed(factory, logger, _folder("f1", "a", user_id="9"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.find_by_id("7", "f1", "r") is None
            assert (await repo.find_by_id("9", "f1", "r")).name == "a"

    async def test_name_exists_is_case_insensitive(self, factory, logger):
        await _seed(factory, logger, _folder("f1", "Work"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.name_exists("7", "work", "r") is True
            assert await repo.name_exists("9", "work", "r") is False
            assert await repo.name_exists("7", "work", "r", exclude_folder_id="f1") is False

    async def test_create_duplicate_raises_domain_error_and_session_stays_usable(
        self, factory, logger
    ):
        await _seed(factory, logger, _folder("f1", "심사"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            with pytest.raises(FolderNameDuplicateError):
                await repo.create(_folder("f2", "심사"), "r")
            # savepoint 덕분에 같은 세션으로 이어서 쓸 수 있다
            await repo.create(_folder("f3", "다른 이름"), "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFolderRepository(s, logger).count_by_user("7", "r") == 2

    async def test_rename(self, factory, logger):
        await _seed(factory, logger, _folder("f1", "심사"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            folder = await repo.find_by_id("7", "f1", "r")
            folder.name = "심사 2팀"
            folder.updated_at = NOW + timedelta(hours=1)
            await repo.rename(folder, "r")
            await s.commit()
        async with factory() as s:
            renamed = await AgentFolderRepository(s, logger).find_by_id("7", "f1", "r")
        assert renamed.name == "심사 2팀"

    async def test_delete_removes_folder_and_items_only_for_owner(self, factory, logger):
        await _seed(factory, logger, _folder("f1", "a"), _folder("f9", "b", user_id="9"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            await repo.replace_agent_folders("7", "agent-1", ["f1"], "r")
            await s.commit()
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.delete("7", "f9", "r") is False  # 남의 폴더
            assert await repo.delete("7", "f1", "r") is True
            await s.commit()
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.find_by_id("7", "f1", "r") is None
            assert await repo.list_items_by_user("7", "r") == {}
            assert await repo.find_by_id("9", "f9", "r") is not None


class TestFolderItems:
    async def test_replace_agent_folders_sets_exact_set(self, factory, logger):
        await _seed(factory, logger, _folder("A", "a"), _folder("B", "b"), _folder("C", "c"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            await repo.replace_agent_folders("7", "agent-1", ["A", "B"], "r")
            await repo.replace_agent_folders("7", "agent-1", ["B", "C"], "r")
            await s.commit()
        async with factory() as s:
            items = await AgentFolderRepository(s, logger).list_items_by_user("7", "r")
        assert sorted(items["agent-1"]) == ["B", "C"]

    async def test_replace_does_not_touch_other_users_items(self, factory, logger):
        await _seed(factory, logger, _folder("A", "a"), _folder("Z", "z", user_id="9"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            await repo.replace_agent_folders("9", "agent-1", ["Z"], "r")
            await repo.replace_agent_folders("7", "agent-1", ["A"], "r")
            await repo.replace_agent_folders("7", "agent-1", [], "r")
            await s.commit()
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.list_items_by_user("7", "r") == {}
            assert await repo.list_items_by_user("9", "r") == {"agent-1": ["Z"]}

    async def test_delete_items_for_agent_all_users_or_one_user(self, factory, logger):
        await _seed(factory, logger, _folder("A", "a"), _folder("Z", "z", user_id="9"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            await repo.replace_agent_folders("7", "agent-1", ["A"], "r")
            await repo.replace_agent_folders("9", "agent-1", ["Z"], "r")
            await s.commit()
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.delete_items_for_agent("agent-1", "r", user_id="7") == 1
            await s.commit()
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            assert await repo.list_items_by_user("9", "r") == {"agent-1": ["Z"]}
            assert await repo.delete_items_for_agent("agent-1", "r") == 1
            await s.commit()
        async with factory() as s:
            assert await AgentFolderRepository(s, logger).list_items_by_user("9", "r") == {}

    async def test_move_agent_items_merges_duplicates(self, factory, logger):
        await _seed(factory, logger, _folder("A", "a"), _folder("B", "b"))
        async with factory() as s:
            repo = AgentFolderRepository(s, logger)
            await repo.replace_agent_folders("7", "old", ["A", "B"], "r")
            await repo.replace_agent_folders("7", "new", ["A"], "r")
            await repo.move_agent_items("7", "old", "new", "r")
            await s.commit()
        async with factory() as s:
            items = await AgentFolderRepository(s, logger).list_items_by_user("7", "r")
        assert "old" not in items
        assert sorted(items["new"]) == ["A", "B"]
