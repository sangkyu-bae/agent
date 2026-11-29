"""구독 해지·고정·자동 포크·삭제의 즐겨찾기·폴더 정리 연결 — sidebar-agent-folders §8.2 B12~B17."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

from src.application.agent_builder.auto_fork_service import AutoForkService
from src.application.agent_builder.delete_agent_use_case import DeleteAgentUseCase
from src.application.agent_builder.subscribe_use_case import SubscribeUseCase
from src.domain.agent_builder.schemas import AgentDefinition
from src.domain.agent_builder.subscription import Subscription


def _agent(agent_id="agent-1", user_id="owner-1", forked_from=None, visibility="public"):
    now = datetime.now(timezone.utc)
    return AgentDefinition(
        id=agent_id,
        user_id=user_id,
        name="Agent",
        description="d",
        system_prompt="p",
        flow_hint="h",
        workers=[],
        llm_model_id="m-1",
        status="active",
        visibility=visibility,
        forked_from=forked_from,
        created_at=now,
        updated_at=now,
    )


def _sub(user_id, agent_id="agent-1", is_pinned=False):
    return Subscription(
        id=f"sub-{user_id}",
        user_id=user_id,
        agent_id=agent_id,
        is_pinned=is_pinned,
        subscribed_at=datetime.now(timezone.utc),
    )


class TestSubscribeUseCaseHooks:
    def _uc(self, placement=None):
        agent_repo, sub_repo = AsyncMock(), AsyncMock()
        uc = SubscribeUseCase(
            agent_repo=agent_repo,
            subscription_repo=sub_repo,
            logger=MagicMock(),
            placement_service=placement,
        )
        return uc, agent_repo, sub_repo

    async def test_unsubscribe_removes_user_placement(self):
        placement = AsyncMock()
        uc, _, sub_repo = self._uc(placement)
        sub_repo.find_by_user_and_agent.return_value = _sub("user-A")
        await uc.unsubscribe("agent-1", "user-A", "r")
        sub_repo.delete.assert_awaited_once_with("user-A", "agent-1", "r")
        placement.remove_for_user_agent.assert_awaited_once_with("user-A", "agent-1", "r")

    async def test_unsubscribe_without_placement_service_still_works(self):
        uc, _, sub_repo = self._uc(None)
        sub_repo.find_by_user_and_agent.return_value = _sub("user-A")
        await uc.unsubscribe("agent-1", "user-A", "r")
        sub_repo.delete.assert_awaited_once()

    async def test_update_pin_sets_favorite(self):
        placement = AsyncMock()
        uc, agent_repo, sub_repo = self._uc(placement)
        sub_repo.find_by_user_and_agent.return_value = _sub("user-A")
        sub_repo.update_pin.return_value = _sub("user-A", is_pinned=True)
        agent_repo.find_by_id.return_value = _agent()
        res = await uc.update_pin("agent-1", "user-A", True, "r")
        placement.set_favorite.assert_awaited_once_with("user-A", "agent-1", True, "r")
        sub_repo.update_pin.assert_awaited_once()  # 컬럼도 같이 쓴다 (롤백 대비)
        assert res.is_pinned is True

    async def test_update_pin_off_clears_favorite(self):
        placement = AsyncMock()
        uc, agent_repo, sub_repo = self._uc(placement)
        sub_repo.find_by_user_and_agent.return_value = _sub("user-A", is_pinned=True)
        sub_repo.update_pin.return_value = _sub("user-A", is_pinned=False)
        agent_repo.find_by_id.return_value = _agent()
        res = await uc.update_pin("agent-1", "user-A", False, "r")
        placement.set_favorite.assert_awaited_once_with("user-A", "agent-1", False, "r")
        assert res.is_pinned is False


class TestAutoForkServiceHooks:
    def _svc(self, placement=None):
        agent_repo, sub_repo = AsyncMock(), AsyncMock()
        svc = AutoForkService(
            agent_repo=agent_repo,
            subscription_repo=sub_repo,
            logger=MagicMock(),
            placement_service=placement,
        )
        return svc, agent_repo, sub_repo

    async def test_moves_placement_to_new_fork(self):
        """B14: 새 포크 ID로 이동."""
        placement = AsyncMock()
        svc, agent_repo, sub_repo = self._svc(placement)
        sub_repo.find_subscribers_by_agent.return_value = [_sub("user-A"), _sub("user-B")]
        agent_repo.list_by_user.return_value = []

        await svc.fork_for_subscribers(_agent(), "r")

        saved_ids = {
            call.args[0].user_id: call.args[0].id for call in agent_repo.save.await_args_list
        }
        placement.move_to_agent.assert_any_await("user-A", "agent-1", saved_ids["user-A"], "r")
        placement.move_to_agent.assert_any_await("user-B", "agent-1", saved_ids["user-B"], "r")
        assert placement.move_to_agent.await_count == 2

    async def test_moves_placement_to_existing_fork(self):
        """B15: 이미 포크를 가진 구독자는 그 포크로 이동."""
        placement = AsyncMock()
        svc, agent_repo, sub_repo = self._svc(placement)
        sub_repo.find_subscribers_by_agent.return_value = [_sub("user-A")]
        agent_repo.list_by_user.return_value = [
            _agent("existing-fork", "user-A", forked_from="agent-1", visibility="private")
        ]

        count = await svc.fork_for_subscribers(_agent(), "r")

        assert count == 0
        agent_repo.save.assert_not_awaited()
        placement.move_to_agent.assert_awaited_once_with(
            "user-A", "agent-1", "existing-fork", "r"
        )

    async def test_without_placement_service_still_forks(self):
        svc, agent_repo, sub_repo = self._svc(None)
        sub_repo.find_subscribers_by_agent.return_value = [_sub("user-A")]
        agent_repo.list_by_user.return_value = []
        assert await svc.fork_for_subscribers(_agent(), "r") == 1


class TestDeleteAgentUseCaseHooks:
    async def test_removes_remaining_placement_after_soft_delete(self):
        """B16."""
        repo, placement = AsyncMock(), AsyncMock()
        repo.find_by_id.return_value = _agent(user_id="user-1", visibility="private")
        order: list[str] = []
        repo.soft_delete.side_effect = lambda *a, **k: order.append("soft_delete")
        placement.remove_for_agent.side_effect = lambda *a, **k: order.append("cleanup")
        uc = DeleteAgentUseCase(repository=repo, logger=MagicMock(), placement_service=placement)

        await uc.execute("agent-1", "user-1", "user", "r")

        placement.remove_for_agent.assert_awaited_once_with("agent-1", "r")
        assert order == ["soft_delete", "cleanup"]

    async def test_auto_fork_runs_before_cleanup(self):
        repo, placement, auto_fork = AsyncMock(), AsyncMock(), AsyncMock()
        repo.find_by_id.return_value = _agent(user_id="user-1", visibility="public")
        order: list[str] = []
        auto_fork.fork_for_subscribers.side_effect = lambda *a, **k: order.append("fork") or 1
        placement.remove_for_agent.side_effect = lambda *a, **k: order.append("cleanup")
        uc = DeleteAgentUseCase(
            repository=repo,
            logger=MagicMock(),
            auto_fork_service=auto_fork,
            placement_service=placement,
        )

        await uc.execute("agent-1", "user-1", "user", "r")

        assert order == ["fork", "cleanup"]
