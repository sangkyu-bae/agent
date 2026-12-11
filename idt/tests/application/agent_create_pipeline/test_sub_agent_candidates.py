"""기존 에이전트 후보 리더 — wizard-existing-subagent-recommend Design §2.3."""

from src.application.agent_builder.schemas import (
    AvailableSubAgentsResponse,
    SubAgentCandidate,
)
from src.application.agent_create_pipeline.sub_agent_candidates import (
    AvailableSubAgentCandidateReader,
)
from src.domain.agent_create_pipeline.sub_agent_match import SubAgentCandidateRef

from tests.application.agent_create_pipeline.test_use_case import FakeLogger


class FakeListUC:
    def __init__(self, agents=(), error=None) -> None:
        self.agents, self.error = list(agents), error
        self.calls: list[tuple[str, str]] = []

    async def execute(self, user_id, request_id):
        self.calls.append((user_id, request_id))
        if self.error:
            raise self.error
        return AvailableSubAgentsResponse(agents=self.agents)


def _agent(agent_id, source="owned"):
    return SubAgentCandidate(
        agent_id=agent_id, name=f"{agent_id} 이름", description="설명",
        source_type=source, tool_ids=["internal:a"],
    )


async def test_maps_available_sub_agents_to_refs() -> None:
    uc = FakeListUC([_agent("a1"), _agent("p1", "public")])
    reader = AvailableSubAgentCandidateReader(list_use_case=uc, logger=FakeLogger())
    refs = await reader.list_for_user(user_id="u1", request_id="r1")
    assert refs == (
        SubAgentCandidateRef("a1", "a1 이름", "설명", "owned"),
        SubAgentCandidateRef("p1", "p1 이름", "설명", "public"),
    )
    assert uc.calls == [("u1", "r1")]


async def test_lookup_failure_returns_empty() -> None:
    logger = FakeLogger()
    reader = AvailableSubAgentCandidateReader(
        list_use_case=FakeListUC(error=RuntimeError("db")), logger=logger
    )
    assert await reader.list_for_user(user_id="u1", request_id="r1") == ()
