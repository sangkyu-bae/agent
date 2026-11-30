"""DeleteAgentUseCase: 에이전트 소프트 삭제 + 자동 포크."""
from __future__ import annotations

from typing import TYPE_CHECKING

from src.domain.agent_builder.interfaces import AgentDefinitionRepositoryInterface
from src.domain.agent_builder.policies import AccessCheckInput, VisibilityPolicy
from src.domain.logging.interfaces.logger_interface import LoggerInterface

if TYPE_CHECKING:
    from src.application.agent_builder.auto_fork_service import AutoForkService
    from src.application.agent_folder.placement_service import AgentPlacementService


class DeleteAgentUseCase:
    def __init__(
        self,
        repository: AgentDefinitionRepositoryInterface,
        logger: LoggerInterface,
        auto_fork_service: AutoForkService | None = None,
        document_template_repo=None,
        document_generation_type_repo=None,
        placement_service: AgentPlacementService | None = None,
    ) -> None:
        self._repository = repository
        self._logger = logger
        self._auto_fork_service = auto_fork_service
        # document-template-extractor: 종속 템플릿 soft-delete (원본 파일은 보관)
        self._document_template_repo = document_template_repo
        # doc-generator: 종속 문서 유형 soft-delete
        self._document_generation_type_repo = document_generation_type_repo
        # sidebar-agent-folders §2.3: 자동 포크로 옮기고 남은 즐겨찾기·폴더 소속 정리
        self._placement_service = placement_service

    async def execute(
        self,
        agent_id: str,
        viewer_user_id: str,
        viewer_role: str,
        request_id: str,
    ) -> None:
        self._logger.info(
            "DeleteAgentUseCase start",
            request_id=request_id,
            agent_id=agent_id,
        )
        try:
            agent = await self._repository.find_by_id(agent_id, request_id)
            if agent is None:
                raise ValueError(f"에이전트를 찾을 수 없습니다: {agent_id}")

            ctx = AccessCheckInput(
                agent_owner_id=agent.user_id,
                agent_visibility=agent.visibility,
                agent_department_id=agent.department_id,
                viewer_user_id=viewer_user_id,
                viewer_department_ids=[],
                viewer_role=viewer_role,
            )
            if not VisibilityPolicy.can_delete(ctx):
                raise PermissionError("삭제 권한이 없습니다")

            if (
                self._auto_fork_service is not None
                and agent.visibility != "private"
            ):
                fork_count = await self._auto_fork_service.fork_for_subscribers(
                    agent, request_id
                )
                self._logger.info(
                    "AutoFork completed",
                    request_id=request_id,
                    fork_count=fork_count,
                )

            await self._repository.soft_delete(agent_id, request_id)

            if self._placement_service is not None:
                await self._placement_service.remove_for_agent(agent_id, request_id)

            # 종속 문서 템플릿 soft-delete (Plan 결정 7 — 원본 파일 보관).
            if self._document_template_repo is not None:
                deleted = await self._document_template_repo.soft_delete_by_agent(
                    agent_id, request_id
                )
                self._logger.info(
                    "DeleteAgentUseCase templates soft-deleted",
                    request_id=request_id,
                    agent_id=agent_id,
                    template_count=deleted,
                )

            # 종속 문서 유형 soft-delete (doc-generator — 추출기 캐스케이드 동형).
            if self._document_generation_type_repo is not None:
                deleted_types = (
                    await self._document_generation_type_repo.soft_delete_by_agent(
                        agent_id, request_id
                    )
                )
                self._logger.info(
                    "DeleteAgentUseCase generation types soft-deleted",
                    request_id=request_id,
                    agent_id=agent_id,
                    type_count=deleted_types,
                )
            self._logger.info(
                "DeleteAgentUseCase done",
                request_id=request_id,
                agent_id=agent_id,
            )
        except Exception as e:
            self._logger.error(
                "DeleteAgentUseCase failed", exception=e, request_id=request_id
            )
            raise
