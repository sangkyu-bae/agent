"""AgentPlacementService — Design §2.3 정리·이동."""

from __future__ import annotations

from unittest.mock import MagicMock

from src.application.agent_folder.placement_service import AgentPlacementService
from tests.application.agent_folder.fakes import FakeFavoriteRepo, FakeFolderRepo


def _svc():
    favs, folders = FakeFavoriteRepo(), FakeFolderRepo()
    folders.seed("A", "a")
    folders.seed("B", "b")
    folders.seed("Z", "z", user_id="9")
    return AgentPlacementService(favorite_repo=favs, folder_repo=folders, logger=MagicMock()), favs, folders


async def test_remove_for_user_agent_only_touches_that_user():
    svc, favs, folders = _svc()
    favs.rows |= {("7", "x"), ("9", "x")}
    folders.items |= {("A", "x"), ("Z", "x")}
    await svc.remove_for_user_agent("7", "x", "r")
    assert favs.rows == {("9", "x")}
    assert folders.items == {("Z", "x")}


async def test_remove_for_agent_touches_all_users():
    svc, favs, folders = _svc()
    favs.rows |= {("7", "x"), ("9", "x"), ("7", "y")}
    folders.items |= {("A", "x"), ("Z", "x"), ("A", "y")}
    await svc.remove_for_agent("x", "r")
    assert favs.rows == {("7", "y")}
    assert folders.items == {("A", "y")}


async def test_move_to_agent():
    svc, favs, folders = _svc()
    favs.rows.add(("7", "old"))
    folders.items |= {("A", "old"), ("B", "old")}
    await svc.move_to_agent("7", "old", "new", "r")
    assert favs.rows == {("7", "new")}
    assert folders.items == {("A", "new"), ("B", "new")}


async def test_set_favorite():
    svc, favs, _ = _svc()
    await svc.set_favorite("7", "x", True, "r")
    assert favs.rows == {("7", "x")}
    await svc.set_favorite("7", "x", False, "r")
    assert favs.rows == set()
