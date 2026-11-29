"""GetSidebarLibraryUseCase — Design §4.2, §8.2 B9~B11."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.application.agent_folder.get_sidebar_library_use_case import (
    GetSidebarLibraryUseCase,
)
from tests.application.agent_folder.fakes import (
    FakeFavoriteRepo,
    FakeFolderRepo,
    FakeOpenerRepo,
    FakeReader,
    library_agent,
)


def _uc(reader, favs=None, folders=None, openers=None):
    return GetSidebarLibraryUseCase(
        reader=reader,
        favorite_repo=favs or FakeFavoriteRepo(),
        folder_repo=folders or FakeFolderRepo(),
        logger=MagicMock(),
        opener_repo=openers,
    )


async def test_returns_all_sources_with_fixed_query_count():
    agents = (
        [library_agent(f"o{i}", "owned") for i in range(10)]
        + [library_agent(f"f{i}", "forked") for i in range(5)]
        + [library_agent(f"s{i}", "subscribed") for i in range(10)]
    )
    reader, favs, folders, openers = FakeReader(agents), FakeFavoriteRepo(), FakeFolderRepo(), FakeOpenerRepo()
    result = await _uc(reader, favs, folders, openers).execute("7", "r")

    assert len(result.agents) == 25
    assert result.total == 25
    assert result.truncated is False
    assert {a.source_type for a in result.agents} == {"owned", "forked", "subscribed"}
    # Design §1.1: 에이전트 수와 관계없이 조회 5회
    total_calls = (
        sum(reader.calls.values())
        + sum(favs.calls.values())
        + sum(folders.calls.values())
        + sum(openers.calls.values())
    )
    assert total_calls == 5


async def test_attaches_favorite_folders_openers_and_pinned_compat():
    reader = FakeReader([library_agent("a1"), library_agent("a2", "subscribed")])
    favs, folders = FakeFavoriteRepo(), FakeFolderRepo()
    folders.seed("F2", "심사")
    folders.seed("F1", "마케팅")
    favs.rows.add(("7", "a1"))
    folders.items |= {("F1", "a1"), ("F2", "a1"), ("F1", "a2")}
    openers = FakeOpenerRepo({"a2": ["무엇을 도와드릴까요?"]})

    result = await _uc(reader, favs, folders, openers).execute("7", "r")
    by_id = {a.agent_id: a for a in result.agents}

    assert by_id["a1"].is_favorite is True
    assert by_id["a1"].is_pinned is True
    assert sorted(by_id["a1"].folder_ids) == ["F1", "F2"]
    assert by_id["a2"].is_favorite is False
    assert by_id["a2"].is_pinned is False
    assert by_id["a2"].folder_ids == ["F1"]
    assert by_id["a2"].openers == ["무엇을 도와드릴까요?"]
    assert [f.name for f in result.folders] == ["마케팅", "심사"]
    assert result.folders[0].folder_id == "F1"


async def test_ignores_rows_for_agents_outside_library():
    """B10: 해지·삭제 후 남은 행은 응답에 나오지 않는다."""
    reader = FakeReader([library_agent("a1")])
    favs, folders = FakeFavoriteRepo(), FakeFolderRepo()
    folders.seed("F1", "a")
    favs.rows |= {("7", "gone")}
    folders.items |= {("F1", "gone")}

    result = await _uc(reader, favs, folders).execute("7", "r")

    assert [a.agent_id for a in result.agents] == ["a1"]
    assert result.agents[0].is_favorite is False
    assert result.agents[0].folder_ids == []


async def test_truncates_at_500():
    """B11: 501건이면 500건 + truncated."""
    reader = FakeReader([library_agent(f"a{i}") for i in range(501)])
    result = await _uc(reader).execute("7", "r")

    assert reader.last_limit == 501
    assert len(result.agents) == 500
    assert result.total == 500
    assert result.truncated is True


async def test_empty_library_skips_opener_query():
    openers = FakeOpenerRepo()
    result = await _uc(FakeReader([]), openers=openers).execute("7", "r")
    assert result.agents == []
    assert openers.calls["list_by_agent_ids"] == 0


async def test_created_at_is_iso_string():
    result = await _uc(FakeReader([library_agent("a1", minute=5)])).execute("7", "r")
    assert result.agents[0].created_at == "2026-11-30T09:05:00"
