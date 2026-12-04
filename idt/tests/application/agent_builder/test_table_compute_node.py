"""표 계산 노드 — table-compute-worker Design §3.3, T-8~T-10."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from src.domain.agent_builder.schemas import WorkflowDefinition
from src.domain.agent_builder.table_compute_policy import (
    TABLE_COMPUTE_WORKER_ID,
    attach_table_compute,
)
from src.domain.excel_generator.exceptions import ExcelGenerateError, NoExcelDataError
from src.domain.excel_generator.schemas import SmallSheet, TableComputeResult

from tests.application.agent_builder.test_workflow_compiler_excelgen import (
    _compiler,
    _llm_model,
    _state,
    _worker,
)


def _compute_worker():
    return [w for w in attach_table_compute([_worker()]) if w.worker_id
            == TABLE_COMPUTE_WORKER_ID][0]


def _node(generator):
    return _compiler(generator=generator)._create_table_compute_node(
        MagicMock(), _compute_worker(), auth_ctx=None, request_id="req",
    )


def _result(cut=()) -> TableComputeResult:
    return TableComputeResult(
        sheets=(SmallSheet(
            name="강남 예금", columns=("월", "실적"),
            rows=(("2026-01", "1,237"), ("상반기 합계", "7,367")),
        ),),
        cut_sheets=cut,
        total_rows={"강남 예금": 7},
    )


class TestNode:
    @pytest.mark.asyncio
    async def test_values_without_link(self):  # T-8
        gen = MagicMock()
        gen.compute = AsyncMock(return_value=_result())
        out = await _node(gen)(_state())
        content = out["messages"][0].content
        assert "[표 계산 결과]" in content
        assert "시트 「강남 예금」" in content and "상반기 합계 | 7,367" in content
        assert "/api/v1/document-extractor/files/" not in content
        assert out["last_worker_id"] == TABLE_COMPUTE_WORKER_ID
        gen.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_cut_sheet_notice(self):  # T-9
        gen = MagicMock()
        gen.compute = AsyncMock(return_value=_result(cut=("강남 예금",)))
        content = (await _node(gen)(_state()))["messages"][0].content
        assert "전체 7행 중 앞 2행" in content
        assert "엑셀 생성 워커" in content

    @pytest.mark.asyncio
    async def test_no_source_notice(self):  # T-9
        gen = MagicMock()
        gen.compute = AsyncMock(side_effect=NoExcelDataError("x"))
        content = (await _node(gen)(_state()))["messages"][0].content
        assert "계산할 표를 찾지 못했습니다" in content

    @pytest.mark.asyncio
    async def test_failure_notice(self):  # T-9
        gen = MagicMock()
        gen.compute = AsyncMock(side_effect=ExcelGenerateError("boom"))
        content = (await _node(gen)(_state()))["messages"][0].content
        assert content.startswith("표 계산 실패")


class TestCompile:  # T-10
    @pytest.mark.asyncio
    async def test_both_nodes_compiled(self):
        compiler = _compiler(generator=MagicMock())
        workflow = WorkflowDefinition(
            supervisor_prompt="p", workers=attach_table_compute([_worker()]),
            flow_hint="f",
        )
        with patch("src.application.agent_builder.workflow_compiler.create_agent"):
            graph = await compiler.compile(workflow, _llm_model(), "req")
        nodes = set(graph.get_graph().nodes.keys())
        assert {"excel_worker", TABLE_COMPUTE_WORKER_ID} <= nodes
