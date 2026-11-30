"""AgentLibraryReader — SQLite 실세션. Design §2.2 (요약 컬럼 1쿼리, source_type 계산)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import event

from src.infrastructure.agent_builder.models import AgentDefinitionModel
from src.infrastructure.agent_builder.subscription_model import UserAgentSubscriptionModel
from src.infrastructure.agent_folder.library_reader import AgentLibraryReader
from tests.infrastructure.agent_folder.conftest import NOW


def _agent(aid: str, owner: str, offset: int, *, forked_from=None, status="active"):
    at = NOW + timedelta(minutes=offset)
    return AgentDefinitionModel(
        id=aid,
        user_id=owner,
        name=f"name-{aid}",
        description=None,
        system_prompt="p",
        llm_model_id="m-1",
        status=status,
        visibility="public",
        temperature=0.3,
        forked_from=forked_from,
        created_at=at,
        updated_at=at,
    )


def _sub(user_id: str, agent_id: str):
    return UserAgentSubscriptionModel(
        id=f"s-{user_id}-{agent_id}",
        user_id=user_id,
        agent_id=agent_id,
        is_pinned=False,
        subscribed_at=NOW,
    )


async def _seed(factory, *rows) -> None:
    async with factory() as s:
        s.add_all(list(rows))
        await s.commit()


class TestListLibrary:
    async def test_owned_forked_subscribed_sorted_newest_first(self, factory, logger):
        await _seed(
            factory,
            _agent("own", "7", 1),
            _agent("fork", "7", 2, forked_from="src"),
            _agent("pub", "9", 3),
            _agent("other", "9", 4),  # 구독 안 함
        )
        await _seed(factory, _sub("7", "pub"))
        async with factory() as s:
            rows = await AgentLibraryReader(s, logger).list_library("7", 501, "r")
        assert [(r.agent_id, r.source_type) for r in rows] == [
            ("pub", "subscribed"),
            ("fork", "forked"),
            ("own", "owned"),
        ]
        pub = rows[0]
        assert pub.owner_user_id == "9"
        assert pub.description == ""  # NULL → 빈 문자열
        assert pub.llm_model_id == "m-1"

    async def test_excludes_deleted_agents(self, factory, logger):
        await _seed(
            factory,
            _agent("own-del", "7", 1, status="deleted"),
            _agent("pub-del", "9", 2, status="deleted"),
            _agent("own", "7", 3),
        )
        await _seed(factory, _sub("7", "pub-del"))
        async with factory() as s:
            rows = await AgentLibraryReader(s, logger).list_library("7", 501, "r")
        assert [r.agent_id for r in rows] == ["own"]

    async def test_applies_limit(self, factory, logger):
        await _seed(factory, *[_agent(f"a{i}", "7", i) for i in range(5)])
        async with factory() as s:
            rows = await AgentLibraryReader(s, logger).list_library("7", 3, "r")
        assert [r.agent_id for r in rows] == ["a4", "a3", "a2"]

    async def test_single_query(self, factory, logger):
        await _seed(factory, _agent("own", "7", 1), _agent("pub", "9", 2))
        await _seed(factory, _sub("7", "pub"))
        async with factory() as s:
            count = 0

            def _count(*_args, **_kw):
                nonlocal count
                count += 1

            sync_engine = s.bind.sync_engine
            event.listen(sync_engine, "before_cursor_execute", _count)
            try:
                await AgentLibraryReader(s, logger).list_library("7", 501, "r")
            finally:
                event.remove(sync_engine, "before_cursor_execute", _count)
        assert count == 1


class TestIsInLibrary:
    async def test_membership(self, factory, logger):
        await _seed(
            factory,
            _agent("own", "7", 1),
            _agent("pub", "9", 2),
            _agent("other", "9", 3),
            _agent("own-del", "7", 4, status="deleted"),
        )
        await _seed(factory, _sub("7", "pub"))
        async with factory() as s:
            reader = AgentLibraryReader(s, logger)
            assert await reader.is_in_library("7", "own", "r") is True
            assert await reader.is_in_library("7", "pub", "r") is True
            assert await reader.is_in_library("7", "other", "r") is False
            assert await reader.is_in_library("7", "own-del", "r") is False
            assert await reader.is_in_library("7", "missing", "r") is False
