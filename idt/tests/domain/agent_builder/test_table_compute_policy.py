"""표 계산 워커 자동 추가 — table-compute-worker Design §3.1, T-1~T-3."""
import uuid
from datetime import UTC, datetime

from src.application.tool_access.validation import partition_tool_workers
from src.domain.agent_builder.schemas import AgentDefinition, WorkerDefinition
from src.domain.agent_builder.table_compute_policy import (
    TABLE_COMPUTE_WORKER_ID,
    attach_table_compute,
    is_table_compute,
)
from src.domain.tool_access.value_objects import ToolAccessSet


def _excel(worker_id: str = "excel_worker", order: int = 1) -> WorkerDefinition:
    return WorkerDefinition("excel_export", worker_id, "엑셀 생성", order)


def _wiki() -> WorkerDefinition:
    return WorkerDefinition("wiki_read", "wiki_read_worker", "위키 열람", 0)


class TestAttach:  # T-1
    def test_adds_one_when_excel_present(self):
        workers = attach_table_compute([_wiki(), _excel()])
        added = [w for w in workers if is_table_compute(w)]
        assert len(added) == 1
        tc = added[0]
        assert tc.worker_id == TABLE_COMPUTE_WORKER_ID
        assert tc.tool_id == "excel_export"
        assert "파일을 만들지 않" in tc.description
        assert workers[-1] is tc

    def test_no_excel_unchanged(self):
        workers = [_wiki()]
        assert attach_table_compute(workers) == workers

    def test_already_present_unchanged(self):
        once = attach_table_compute([_excel()])
        assert attach_table_compute(once) == once

    def test_two_excel_workers_one_compute(self):
        workers = attach_table_compute([_excel("a", 1), _excel("b", 2)])
        assert sum(1 for w in workers if is_table_compute(w)) == 1

    def test_plain_excel_not_compute(self):
        assert is_table_compute(_excel()) is False


def _agent(workers) -> AgentDefinition:
    now = datetime.now(UTC)
    return AgentDefinition(
        id=str(uuid.uuid4()), user_id="u", name="A", description="d",
        system_prompt="p", flow_hint="h", workers=list(workers),
        llm_model_id="m", status="active", created_at=now, updated_at=now,
    )


class TestWorkflowDefinition:  # T-2
    def test_workflow_includes_compute_but_agent_unchanged(self):
        agent = _agent([_wiki(), _excel()])
        wf = agent.to_workflow_definition()
        assert TABLE_COMPUTE_WORKER_ID in [w.worker_id for w in wf.workers]
        assert TABLE_COMPUTE_WORKER_ID not in [w.worker_id for w in agent.workers]


class TestAccess:  # T-3
    def test_excluded_with_excel(self):
        workers = attach_table_compute([_wiki(), _excel()])
        access = ToolAccessSet(
            is_admin=False, allowed=frozenset({"internal:wiki_read"}),
        )
        kept, excluded = partition_tool_workers(access, workers)
        assert [w.worker_id for w in kept] == ["wiki_read_worker"]
        assert {w.worker_id for w in excluded} == {
            "excel_worker", TABLE_COMPUTE_WORKER_ID,
        }
