"""ExcelAnalysisWorkflow 다중 첨부 (excel-multi-source-join Design §3.2·§6.2, module-4).

- excel_data 에 files 가 있으면 파일마다 파싱해 원천 1건으로 병합한다
- 실패한 파일은 metadata.skipped 에 남기고 나머지로 계속, 전부 실패면 예외
- 병합 원천이 예산을 넘으면 분석·평가 프롬프트에 요약본만 싣는다
- files 가 없으면(파일 1개) 기존 경로 그대로
"""
from unittest.mock import AsyncMock, Mock

import pytest

from src.application.workflows.excel_analysis_workflow import ExcelAnalysisWorkflow
from src.domain.hallucination.value_objects import HallucinationEvaluationResult
from src.domain.policies.analysis_policy import (
    AnalysisQualityThreshold,
    AnalysisRetryPolicy,
)
from src.domain.search_decision.schemas import WebSearchDecision
from tests.application.test_excel_analysis_workflow import _base_state
from tests.support.fake_utility_llm import FakeUtilityLLM


def _parsed(sheets: dict) -> Mock:
    data = Mock()
    data.to_dict.return_value = {"file_id": "f", "filename": "x", "sheets": sheets,
                                 "metadata": {}}
    return data


def _sheet(rows: int) -> dict:
    data = [{"코드": str(i), "메모": "가" * 50} for i in range(rows)]
    return {"columns": ["코드", "메모"], "dtypes": {}, "row_count": rows, "data": data}


def _workflow(parser=None, llm=None, evaluator=None, **kw) -> ExcelAnalysisWorkflow:
    decision = Mock()
    decision.decide = AsyncMock(return_value=WebSearchDecision(needs_web_search=False))
    return ExcelAnalysisWorkflow(
        excel_parser=parser or Mock(),
        llm_provider=llm or FakeUtilityLLM("분석"),
        tavily_search=Mock(),
        hallucination_evaluator=evaluator or Mock(),
        search_decision=decision,
        logger=Mock(),
        retry_policy=AnalysisRetryPolicy(max_retries=3),
        quality_threshold=AnalysisQualityThreshold(
            min_confidence_score=0.7, max_hallucination_score=0.3,
        ),
        **kw,
    )


def _files_state(*names: str):
    return _base_state(excel_data={
        "file_path": "/x/a", "user_id": "u1",
        "files": [
            {"file_path": f"/x/{n}", "user_id": "u1", "file_name": n} for n in names
        ],
    })


class TestParseMultiple:
    @pytest.mark.asyncio
    async def test_parses_each_file_and_merges(self):
        parser = Mock()
        parser.parse.side_effect = [_parsed({"S": _sheet(1)}), _parsed({"S": _sheet(2)})]
        wf = _workflow(parser)
        result = await wf._parse_excel_node(_files_state("1월.xlsx", "2월.xlsx"))
        assert [c.args for c in parser.parse.call_args_list] == [
            ("/x/1월.xlsx", "u1"), ("/x/2월.xlsx", "u1"),
        ]
        excel = result["excel_data"]
        assert list(excel["sheets"]) == ["1월.xlsx / S", "2월.xlsx / S"]
        assert excel["metadata"]["files"] == ["1월.xlsx", "2월.xlsx"]
        assert excel["metadata"]["skipped"] == []

    @pytest.mark.asyncio
    async def test_failed_file_is_skipped_and_logged(self):
        parser = Mock()
        parser.parse.side_effect = [_parsed({"S": _sheet(1)}), ValueError("손상")]
        wf = _workflow(parser)
        result = await wf._parse_excel_node(_files_state("a.xlsx", "b.xlsx"))
        excel = result["excel_data"]
        assert excel["metadata"]["skipped"] == [{"file": "b.xlsx", "reason": "손상"}]
        assert list(excel["sheets"]) == ["a.xlsx / S"]
        warning = wf._logger.warning.call_args
        assert isinstance(warning.kwargs["exception"], ValueError)

    @pytest.mark.asyncio
    async def test_all_failed_raises(self):
        parser = Mock()
        parser.parse.side_effect = ValueError("손상")
        wf = _workflow(parser)
        with pytest.raises(ValueError):
            await wf._parse_excel_node(_files_state("a.xlsx", "b.xlsx"))

    @pytest.mark.asyncio
    async def test_single_file_path_unchanged(self):
        parser = Mock()
        parsed = _parsed({"S": _sheet(1)})
        parser.parse.return_value = parsed
        wf = _workflow(parser)
        result = await wf._parse_excel_node(_base_state())
        parser.parse.assert_called_once_with("/tmp/test.xlsx", "user-1")
        assert result["excel_data"] == parsed.to_dict.return_value


def _merged(rows: int) -> dict:
    return {
        "file_id": "", "filename": "a.xlsx 외 1개",
        "sheets": {"a.xlsx / S": _sheet(rows), "b.xlsx / S": _sheet(rows)},
        "metadata": {"files": ["a.xlsx", "b.xlsx"], "skipped": []},
    }


class TestPromptBudget:
    @pytest.mark.asyncio
    async def test_large_merged_source_is_summarized_in_analysis(self):
        llm = FakeUtilityLLM("분석")
        wf = _workflow(llm=llm, analysis_input_max_chars=2000)
        await wf._analyze_node(_base_state(excel_data=_merged(100)))
        prompt = llm.prompt()
        assert "'row_count': 100" in prompt
        assert "'코드': '99'" not in prompt  # 앞 20행만
        assert "'코드': '19'" in prompt

    @pytest.mark.asyncio
    async def test_small_merged_source_is_full(self):
        llm = FakeUtilityLLM("분석")
        wf = _workflow(llm=llm, analysis_input_max_chars=1_000_000)
        await wf._analyze_node(_base_state(excel_data=_merged(30)))
        assert "'코드': '29'" in llm.prompt()

    @pytest.mark.asyncio
    async def test_evaluate_uses_same_view(self):
        evaluator = Mock()
        evaluator.evaluate = AsyncMock(
            return_value=HallucinationEvaluationResult(is_hallucinated=False)
        )
        wf = _workflow(evaluator=evaluator, analysis_input_max_chars=2000)
        state = _base_state(excel_data=_merged(100), analysis_text="분석")
        await wf._evaluate_node(state)
        documents = evaluator.evaluate.call_args.kwargs["documents"]
        assert "'코드': '99'" not in documents[0]
        assert "'row_count': 100" in documents[0]
