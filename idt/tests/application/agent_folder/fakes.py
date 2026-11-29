"""agent_folder 유스케이스 테스트용 메모리 저장소 — 호출 수를 센다 (Design §8.2 B9)."""

from __future__ import annotations

from collections import Counter
from datetime import datetime

from src.domain.agent_folder.entities import AgentFolder, LibraryAgent
from src.domain.agent_folder.interfaces import (
    AgentFavoriteRepositoryInterface,
    AgentFolderRepositoryInterface,
    AgentLibraryReaderInterface,
)

NOW = datetime(2026, 11, 30, 9, 0, 0)


def library_agent(aid: str, source_type: str = "owned", minute: int = 0) -> LibraryAgent:
    return LibraryAgent(
        agent_id=aid,
        name=f"name-{aid}",
        description="",
        source_type=source_type,
        visibility="private",
        temperature=0.3,
        owner_user_id="7" if source_type != "subscribed" else "9",
        forked_from="src" if source_type == "forked" else None,
        llm_model_id="m-1",
        created_at=NOW.replace(minute=minute),
    )


class FakeReader(AgentLibraryReaderInterface):
    def __init__(self, agents: list[LibraryAgent] | None = None) -> None:
        self.agents = agents or []
        self.calls: Counter[str] = Counter()
        self.last_limit: int | None = None

    async def list_library(self, user_id, limit, request_id):
        self.calls["list_library"] += 1
        self.last_limit = limit
        return self.agents[:limit]

    async def is_in_library(self, user_id, agent_id, request_id):
        self.calls["is_in_library"] += 1
        return any(a.agent_id == agent_id for a in self.agents)


class FakeFavoriteRepo(AgentFavoriteRepositoryInterface):
    def __init__(self) -> None:
        self.rows: set[tuple[str, str]] = set()
        self.calls: Counter[str] = Counter()

    async def list_agent_ids(self, user_id, request_id):
        self.calls["list_agent_ids"] += 1
        return {a for u, a in self.rows if u == user_id}

    async def add(self, user_id, agent_id, request_id):
        self.calls["add"] += 1
        self.rows.add((user_id, agent_id))

    async def remove(self, user_id, agent_id, request_id):
        self.calls["remove"] += 1
        self.rows.discard((user_id, agent_id))

    async def delete_for_agent(self, agent_id, request_id, user_id=None):
        self.calls["delete_for_agent"] += 1
        hit = {(u, a) for u, a in self.rows if a == agent_id and (user_id is None or u == user_id)}
        self.rows -= hit
        return len(hit)

    async def move(self, user_id, old_agent_id, new_agent_id, request_id):
        self.calls["move"] += 1
        if (user_id, old_agent_id) in self.rows:
            self.rows.discard((user_id, old_agent_id))
            self.rows.add((user_id, new_agent_id))


class FakeFolderRepo(AgentFolderRepositoryInterface):
    def __init__(self) -> None:
        self.folders: dict[str, AgentFolder] = {}
        self.items: set[tuple[str, str]] = set()  # (folder_id, agent_id)
        self.calls: Counter[str] = Counter()

    def seed(self, fid: str, name: str, user_id: str = "7") -> AgentFolder:
        folder = AgentFolder(fid, user_id, name, 0, NOW, NOW)
        self.folders[fid] = folder
        return folder

    def _user_ids(self, user_id: str) -> set[str]:
        return {f.id for f in self.folders.values() if f.user_id == user_id}

    async def list_by_user(self, user_id, request_id):
        self.calls["list_by_user"] += 1
        return sorted(
            (f for f in self.folders.values() if f.user_id == user_id), key=lambda f: f.name
        )

    async def count_by_user(self, user_id, request_id):
        self.calls["count_by_user"] += 1
        return len(self._user_ids(user_id))

    async def find_by_id(self, user_id, folder_id, request_id):
        self.calls["find_by_id"] += 1
        f = self.folders.get(folder_id)
        return f if f is not None and f.user_id == user_id else None

    async def name_exists(self, user_id, name, request_id, exclude_folder_id=None):
        self.calls["name_exists"] += 1
        return any(
            f.user_id == user_id and f.name.lower() == name.lower() and f.id != exclude_folder_id
            for f in self.folders.values()
        )

    async def create(self, folder, request_id):
        self.calls["create"] += 1
        self.folders[folder.id] = folder
        return folder

    async def rename(self, folder, request_id):
        self.calls["rename"] += 1
        self.folders[folder.id] = folder
        return folder

    async def delete(self, user_id, folder_id, request_id):
        self.calls["delete"] += 1
        if folder_id not in self._user_ids(user_id):
            return False
        del self.folders[folder_id]
        self.items = {(f, a) for f, a in self.items if f != folder_id}
        return True

    async def list_items_by_user(self, user_id, request_id):
        self.calls["list_items_by_user"] += 1
        ids = self._user_ids(user_id)
        out: dict[str, list[str]] = {}
        for f, a in sorted(self.items):
            if f in ids:
                out.setdefault(a, []).append(f)
        return out

    async def replace_agent_folders(self, user_id, agent_id, folder_ids, request_id):
        self.calls["replace_agent_folders"] += 1
        ids = self._user_ids(user_id)
        self.items = {(f, a) for f, a in self.items if not (a == agent_id and f in ids)}
        self.items |= {(f, agent_id) for f in folder_ids}

    async def delete_items_for_agent(self, agent_id, request_id, user_id=None):
        self.calls["delete_items_for_agent"] += 1
        ids = self._user_ids(user_id) if user_id is not None else None
        hit = {(f, a) for f, a in self.items if a == agent_id and (ids is None or f in ids)}
        self.items -= hit
        return len(hit)

    async def move_agent_items(self, user_id, old_agent_id, new_agent_id, request_id):
        self.calls["move_agent_items"] += 1
        ids = self._user_ids(user_id)
        moved = {f for f, a in self.items if a == old_agent_id and f in ids}
        self.items = {(f, a) for f, a in self.items if not (a == old_agent_id and f in ids)}
        self.items |= {(f, new_agent_id) for f in moved}


class FakeOpenerRepo:
    def __init__(self, by_id: dict[str, list[str]] | None = None) -> None:
        self.by_id = by_id or {}
        self.calls: Counter[str] = Counter()

    async def list_by_agent_ids(self, agent_ids, request_id):
        self.calls["list_by_agent_ids"] += 1
        return {a: self.by_id[a] for a in agent_ids if a in self.by_id}
