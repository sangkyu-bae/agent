"""기존 에이전트 후보 리더 — wizard-existing-subagent-recommend Design §2.3.

SubAgentCandidateReaderPort 구현. 수동 하위 선택(GET /available-sub-agents)과
같은 UseCase 를 써서 후보 범위(본인·부서 공개·전체 공개, 상한 200)를 하나로
유지한다 — 권한 규칙을 새로 만들지 않는다. 포트 계약대로 예외를 던지지 않는다.
"""

from src.application.agent_builder.list_available_sub_agents_use_case import (
    ListAvailableSubAgentsUseCase,
)
from src.domain.agent_create_pipeline.interfaces import SubAgentCandidateReaderPort
from src.domain.agent_create_pipeline.sub_agent_match import SubAgentCandidateRef
from src.domain.logging.interfaces.logger_interface import LoggerInterface


class AvailableSubAgentCandidateReader(SubAgentCandidateReaderPort):
    def __init__(
        self,
        list_use_case: ListAvailableSubAgentsUseCase,
        logger: LoggerInterface,
    ) -> None:
        self._list = list_use_case
        self._logger = logger

    async def list_for_user(
        self, *, user_id: str, request_id: str
    ) -> tuple[SubAgentCandidateRef, ...]:
        try:
            response = await self._list.execute(user_id=user_id, request_id=request_id)
        except Exception as e:
            self._logger.warning(
                "sub-agent candidates lookup failed — empty",
                request_id=request_id, exception=e,
            )
            return ()
        return tuple(
            SubAgentCandidateRef(
                agent_id=a.agent_id,
                name=a.name,
                description=a.description,
                source_type=a.source_type,
            )
            for a in response.agents
        )
