"""하위 에이전트 참조 상태 (sub-agent-reference-integrity).

Design Ref: §3.1 — 참조하던 하위가 삭제됐는지에 대한 판정을 한 곳에 둔다.
"""
from collections.abc import Iterable
from dataclasses import dataclass

from src.domain.agent_builder.policies import AccessCheckInput, VisibilityPolicy
from src.domain.agent_builder.schemas import AgentDefinition


@dataclass(frozen=True)
class MissingSubAgent:
    """삭제되어 이번 실행에서 뺀 하위 에이전트."""

    worker_id: str
    ref_agent_id: str
    name: str
    # 0 = 최상위 에이전트가 직접 참조, 1 이상 = 하위 에이전트가 참조
    depth: int
    # 실행자가 볼 수 없는 에이전트 — 이름 대신 개수로만 알린다 (§7)
    hidden: bool = False


@dataclass(frozen=True)
class AgentUsageRef:
    """어떤 에이전트를 하위로 쓰는 활성 에이전트."""

    agent_id: str
    name: str
    owner_id: str


def split_usages(
    refs: Iterable[AgentUsageRef], viewer_user_id: str
) -> tuple[list[AgentUsageRef], int]:
    """(내 에이전트, 다른 사람의 에이전트 수)."""
    all_refs = list(refs)
    owned = [r for r in all_refs if r.owner_id == viewer_user_id]
    return owned, len(all_refs) - len(owned)


def hides_name(
    agent: AgentDefinition | None,
    *,
    depth: int,
    viewer_user_id: str | None,
    viewer_department_ids: Iterable[str],
) -> bool:
    """빠진 하위의 이름을 실행자에게 숨겨야 하는가.

    상위가 직접 붙인 하위의 이름은 실행 단계 표시에 이미 나온다. 그 아래 단계는
    나오지 않으므로 볼 수 있는 에이전트만 이름을 밝히고, 판단할 정보가 없으면 숨긴다.
    """
    if depth == 0:
        return False
    if agent is None or viewer_user_id is None:
        return True
    return not VisibilityPolicy.can_access(AccessCheckInput(
        agent_owner_id=agent.user_id,
        agent_visibility=agent.visibility,
        agent_department_id=agent.department_id,
        viewer_user_id=viewer_user_id,
        viewer_department_ids=list(viewer_department_ids),
        viewer_role="user",
    ))


def is_missing(agent: AgentDefinition | None) -> bool:
    return agent is None or agent.status == "deleted"
