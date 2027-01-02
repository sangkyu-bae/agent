"""이 에이전트를 하위로 쓰는 에이전트 조회 — 삭제 확인창용.

Design Ref: sub-agent-reference-integrity §4.2 — 삭제 권한이 있는 사람만 조회하고,
다른 사람의 에이전트는 관리자에게도 수만 준다.
"""
from src.application.agent_builder.schemas import AgentUsageItem, AgentUsagesResponse
from src.domain.agent_builder.interfaces import (
    AgentDefinitionRepositoryInterface,
    SubAgentUsageReaderInterface,
)
from src.domain.agent_builder.policies import AccessCheckInput, VisibilityPolicy
from src.domain.agent_builder.sub_agent_reference import is_missing, split_usages
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class GetAgentUsagesUseCase:
    def __init__(
        self,
        repository: AgentDefinitionRepositoryInterface,
        usage_reader: SubAgentUsageReaderInterface,
        logger: LoggerInterface,
    ) -> None:
        self._repository = repository
        self._usage_reader = usage_reader
        self._logger = logger

    async def execute(
        self,
        agent_id: str,
        viewer_user_id: str,
        viewer_role: str,
        request_id: str,
    ) -> AgentUsagesResponse:
        self._logger.info(
            "GetAgentUsagesUseCase start", request_id=request_id, agent_id=agent_id,
        )
        try:
            agent = await self._repository.find_by_id(agent_id, request_id)
            if is_missing(agent):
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
            refs = await self._usage_reader.find_parents(agent_id, request_id)
        except Exception as e:
            self._logger.error(
                "GetAgentUsagesUseCase failed", exception=e, request_id=request_id,
            )
            raise
        # Plan SC-6: 남의 이름·ID 는 여기서 버린다.
        owned, other_count = split_usages(refs, viewer_user_id)
        return AgentUsagesResponse(
            owned=[AgentUsageItem(agent_id=r.agent_id, name=r.name) for r in owned],
            other_count=other_count,
        )
