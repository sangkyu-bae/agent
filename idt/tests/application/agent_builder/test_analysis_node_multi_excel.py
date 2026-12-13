"""analysis_node 다중 엑셀 전달 (excel-multi-source-join Design §3.2, module-4).

- 엑셀 첨부가 2개 이상이면 excel_data.files 로 전부 넘긴다
- 1개면 기존 초기 상태 그대로(files 키 없음, FR-13)
- 분석 단계에서 제외된 파일은 분석 답변 끝에 알린다
"""
from unittest.mock import AsyncMock, MagicMock

import pytest
from langchain_core.messages import HumanMessage

from src.application.agent_builder.workflow_compiler import WorkflowCompiler
from src.infrastructure.agent_builder.tool_factory import ToolFactory


def _compiler(wf) -> WorkflowCompiler:
    return WorkflowCompiler(
        tool_factory=MagicMock(spec=ToolFactory),
        llm_factory=MagicMock(),
        logger=MagicMock(),
        excel_analysis_workflow_getter=lambda: wf,
    )


def _state(attachments):
    return {
        "messages": [HumanMessage(content="합쳐서 분석해줘")],
        "token_usage": 0, "attachments": attachments,
    }


def _excel(name: str) -> dict:
    return {"type": "excel", "file_path": f"/x/{name}", "user_id": "u1", "file_name": name}


def _wf(result: dict) -> MagicMock:
    wf = MagicMock()
    wf.run = AsyncMock(return_value=result)
    return wf


_MERGED = {
    "file_id": "", "filename": "a.xlsx 외 1개",
    "sheets": {"a.xlsx / S": {"columns": ["c"], "data": [{"c": 1}]}},
    "metadata": {"files": ["a.xlsx"], "skipped": [{"file": "b.xlsx", "reason": "손상"}]},
}


class TestAnalysisNodeMultiExcel:
    @pytest.mark.asyncio
    async def test_all_excels_passed_as_files(self):
        wf = _wf({"analysis_text": "분석", "excel_data": _MERGED})
        node = _compiler(wf)._create_analysis_node(MagicMock(), "w1", "")
        attachments = [_excel("a.xlsx"), {"type": "image"}, _excel("b.xlsx")]
        await node(_state(attachments))
        excel_data = wf.run.call_args.args[0]["excel_data"]
        assert excel_data["files"] == [
            {"file_path": "/x/a.xlsx", "user_id": "u1", "file_name": "a.xlsx"},
            {"file_path": "/x/b.xlsx", "user_id": "u1", "file_name": "b.xlsx"},
        ]

    @pytest.mark.asyncio
    async def test_single_excel_initial_state_unchanged(self):
        wf = _wf({"analysis_text": "분석", "excel_data": {"sheets": {}}})
        node = _compiler(wf)._create_analysis_node(MagicMock(), "w1", "")
        await node(_state([_excel("a.xlsx")]))
        excel_data = wf.run.call_args.args[0]["excel_data"]
        assert excel_data == {"file_path": "/x/a.xlsx", "user_id": "u1"}

    @pytest.mark.asyncio
    async def test_skipped_files_appended_to_analysis(self):
        wf = _wf({"analysis_text": "분석", "excel_data": _MERGED})
        node = _compiler(wf)._create_analysis_node(MagicMock(), "w1", "")
        result = await node(_state([_excel("a.xlsx"), _excel("b.xlsx")]))
        text = result["messages"][0].content
        assert text.startswith("분석")
        assert "⚠️ 「b.xlsx」은 읽지 못해 제외했습니다: 손상" in text
        assert result["analysis_source"][0]["excel"] is _MERGED
