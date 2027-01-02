"""조립 전에 하위 에이전트 참조를 확인한다 (sub-agent-reference-integrity).

Design Ref: §3.2 — 지침이 워커 조립보다 먼저 만들어지므로, 삭제된 하위를 지침에
알리려면 조회를 앞으로 옮겨야 한다. 조회한 정의는 조립이 그대로 써서 DB 호출이
늘지 않는다.
"""
from collections.abc import Iterable
from dataclasses import dataclass

from src.domain.agent_builder.interfaces import AgentDefinitionRepositoryInterface
from src.domain.agent_builder.policies import CircularReferencePolicy
from src.domain.agent_builder.schemas import AgentDefinition, WorkerDefinition
from src.domain.agent_builder.sub_agent_reference import (
    MissingSubAgent,
    hides_name,
    is_missing,
)

_NOTICE_NAME_LIMIT = 100


@dataclass(frozen=True)
class SubAgentResolution:
    # 삭제된 하위를 뺀 워커 목록 (순서 유지)
    workers: list[WorkerDefinition]
    # worker_id → 조회한 하위 정의
    definitions: dict[str, AgentDefinition]
    missing: list[MissingSubAgent]


async def resolve_sub_agents(
    repository: AgentDefinitionRepositoryInterface,
    workers: Iterable[WorkerDefinition],
    *,
    depth: int,
    visited: set[str],
    request_id: str,
    viewer_user_id: str | None = None,
    viewer_department_ids: Iterable[str] = (),
) -> SubAgentResolution:
    """하위를 한 번씩 조회해 살아 있는 것과 삭제된 것으로 나눈다.

    저장소 예외는 그대로 올린다 — DB 오류를 '삭제됨'으로 바꾸지 않는다.
    """
    kept: list[WorkerDefinition] = []
    definitions: dict[str, AgentDefinition] = {}
    missing: list[MissingSubAgent] = []
    for worker in workers:
        if worker.worker_type != "sub_agent":
            kept.append(worker)
            continue
        CircularReferencePolicy.validate_no_cycle(worker.ref_agent_id, visited)
        agent = await repository.find_by_id(worker.ref_agent_id, request_id)
        if is_missing(agent):
            missing.append(MissingSubAgent(
                worker_id=worker.worker_id,
                ref_agent_id=worker.ref_agent_id,
                name=agent.name if agent is not None else worker.worker_id,
                depth=depth,
                hidden=hides_name(
                    agent, depth=depth, viewer_user_id=viewer_user_id,
                    viewer_department_ids=viewer_department_ids,
                ),
            ))
            continue
        kept.append(worker)
        definitions[worker.worker_id] = agent
    return SubAgentResolution(kept, definitions, missing)


def missing_names(missing: Iterable[MissingSubAgent]) -> list[str]:
    """화면에 보여 줄 이름 — 중복을 없애고 순서를 지킨다. ID 는 싣지 않는다.

    실행자가 볼 수 없는 하위는 마지막 항목에 개수로만 넣는다 (Design §7).
    """
    found = list(missing)
    names = list(dict.fromkeys(m.name for m in found if not m.hidden))
    hidden_count = len({m.ref_agent_id for m in found if m.hidden})
    if hidden_count:
        names.append(f"비공개 하위 에이전트 {hidden_count}개")
    return names


def missing_sub_agents_notice(missing: Iterable[MissingSubAgent]) -> str:
    """supervisor·최종 답변 지침 앞에 붙는 안내. 빠진 하위가 없으면 빈 문자열."""
    names = [_prompt_safe(name) for name in missing_names(missing)]
    if not names:
        return ""
    return (
        "## 사용할 수 없는 하위 에이전트\n"
        f"다음 하위 에이전트는 삭제되어 이번 실행에서 제외되었다: {', '.join(names)}.\n"
        "아래 지침이 이 에이전트에 일을 맡기라고 해도 맡길 수 없다. "
        "이 에이전트가 필요한 요청이면 해당 부분을 수행할 수 없다고 사용자에게 "
        "안내하고, 결과를 추측해서 채우지 마라.\n\n"
    )


def _prompt_safe(name: str) -> str:
    # Design §7: 이름은 사용자가 지은 값이다. 줄바꿈으로 지침 문단을
    # 끼워 넣지 못하게 한다.
    return " ".join(name.split())[:_NOTICE_NAME_LIMIT]
