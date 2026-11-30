"""AgentFavoriteRepository — SQLite 실세션. Design §4.2 (멱등)."""

from __future__ import annotations

from src.infrastructure.agent_folder.favorite_repository import AgentFavoriteRepository


class TestFavoriteRepository:
    async def test_add_is_idempotent(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "agent-1", "r")
            await repo.add("7", "agent-1", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == {
                "agent-1"
            }

    async def test_remove_is_idempotent(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "agent-1", "r")
            await repo.remove("7", "agent-1", "r")
            await repo.remove("7", "agent-1", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == set()

    async def test_list_is_scoped_to_user(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "agent-1", "r")
            await repo.add("9", "agent-2", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == {
                "agent-1"
            }

    async def test_delete_for_agent_one_user_or_all(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "agent-1", "r")
            await repo.add("9", "agent-1", "r")
            assert await repo.delete_for_agent("agent-1", "r", user_id="7") == 1
            assert await repo.list_agent_ids("9", "r") == {"agent-1"}
            assert await repo.delete_for_agent("agent-1", "r") == 1
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("9", "r") == set()

    async def test_move_to_new_agent(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "old", "r")
            await repo.move("7", "old", "new", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == {
                "new"
            }

    async def test_move_when_new_already_favorite(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.add("7", "old", "r")
            await repo.add("7", "new", "r")
            await repo.move("7", "old", "new", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == {
                "new"
            }

    async def test_move_without_old_favorite_is_noop(self, factory, logger):
        async with factory() as s:
            repo = AgentFavoriteRepository(s, logger)
            await repo.move("7", "old", "new", "r")
            await s.commit()
        async with factory() as s:
            assert await AgentFavoriteRepository(s, logger).list_agent_ids("7", "r") == set()
