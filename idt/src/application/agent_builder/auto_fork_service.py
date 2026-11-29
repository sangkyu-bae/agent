"""AutoForkService: 원본 에이전트 삭제 시 구독자를 위한 자동 포크."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING

from src.domain.agent_builder.interfaces import (
    AgentDefinitionRepositoryInterface,
    SubscriptionRepositoryInterface,
)
from src.domain.agent_builder.schemas import AgentDefinition
from src.domain.logging.interfaces.logger_interface import LoggerInterface

if TYPE_CHECKING:
    from src.application.agent_folder.placement_service import AgentPlacementService


class AutoForkService:
    """원본 에이전트 삭제/비공개 시 구독자를 위한 자동 포크 서비스."""

    def __init__(
        self,
        agent_repo: AgentDefinitionRepositoryInterface,
        subscription_repo: SubscriptionRepositoryInterface,
        logger: LoggerInterface,
        placement_service: AgentPlacementService | None = None,
    ) -> None:
        self._agent_repo = agent_repo
        self._subscription_repo = subscription_repo
        self._logger = logger
        # sidebar-agent-folders §2.3: 구독자의 즐겨찾기·폴더를 포크로 옮긴다
        self._placement_service = placement_service

    async def _move_placement(
        self, user_id: str, old_agent_id: str, new_agent_id: str, request_id: str
    ) -> None:
        if self._placement_service is not None:
            await self._placement_service.move_to_agent(
                user_id, old_agent_id, new_agent_id, request_id
            )

    async def fork_for_subscribers(
        self, agent: AgentDefinition, request_id: str
    ) -> int:
        """삭제 직전, 구독자들에게 자동 포크 생성. 생성 건수 반환."""
        self._logger.info(
            "AutoForkService.fork_for_subscribers start",
            request_id=request_id,
            agent_id=agent.id,
        )
        try:
            subscribers = await self._subscription_repo.find_subscribers_by_agent(
                agent.id, request_id
            )
            if not subscribers:
                return 0

            fork_count = 0
            now = datetime.now(timezone.utc)

            for sub in subscribers:
                user_agents = await self._agent_repo.list_by_user(
                    sub.user_id, request_id
                )
                existing_fork = next(
                    (a for a in user_agents if a.forked_from == agent.id), None
                )
                if existing_fork is not None:
                    # 이미 포크를 가진 구독자는 그 포크로 즐겨찾기·폴더를 옮긴다.
                    await self._move_placement(
                        sub.user_id, agent.id, existing_fork.id, request_id
                    )
                    continue

                forked = AgentDefinition(
                    id=str(uuid.uuid4()),
                    user_id=sub.user_id,
                    name=f"{agent.name} (자동 보존)",
                    description=agent.description,
                    system_prompt=agent.system_prompt,
                    flow_hint=agent.flow_hint,
                    workers=agent.workers,
                    llm_model_id=agent.llm_model_id,
                    status="active",
                    visibility="private",
                    department_id=None,
                    temperature=agent.temperature,
                    reasoning_effort=agent.reasoning_effort,
                    max_iterations=agent.max_iterations,
                    token_limit=agent.token_limit,
                    forked_from=agent.id,
                    forked_at=now,
                    created_at=now,
                    updated_at=now,
                )
                await self._agent_repo.save(forked, request_id)
                await self._move_placement(sub.user_id, agent.id, forked.id, request_id)
                fork_count += 1

            await self._subscription_repo.delete_by_agent(agent.id, request_id)

            self._logger.info(
                "AutoForkService.fork_for_subscribers done",
                request_id=request_id,
                fork_count=fork_count,
            )
            return fork_count
        except Exception as e:
            self._logger.error(
                "AutoForkService.fork_for_subscribers failed",
                exception=e,
                request_id=request_id,
            )
            raise
