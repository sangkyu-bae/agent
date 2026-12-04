"""작은 결과 시트의 계산된 값을 생성 결과에 담는다.

followup-reinjection-trim Act-1 (Check G-1): 값 질문을 엑셀로 계산했을 때
셀 값(합계 수식 계산값 포함)이 답변 단계에 전달되게 한다.
"""
from unittest.mock import MagicMock

import pytest
from src.domain.excel_generator.policies import SMALL_SHEET_MAX_ROWS
from src.infrastructure.agent_attachment.store import AgentAttachmentStore
from src.infrastructure.excel.preview_reader import ExcelPreviewReader
from src.infrastructure.excel_export.styled_excel_exporter import StyledExcelExporter
from src.infrastructure.excel_generator.generator import ExcelGenerator

from tests.infrastructure.excel_generator.test_generator import (
    _FakeLLM,
    _generate,
    _plan,
    _raw_source,
)


def _gen(tmp_path, reader=True) -> ExcelGenerator:
    return ExcelGenerator(
        exporter=StyledExcelExporter(MagicMock()),
        attachment_store=AgentAttachmentStore(str(tmp_path / "attachments")),
        logger=MagicMock(),
        preview_reader=ExcelPreviewReader() if reader else None,
    )


def _sum_sheet(n_top: int) -> str:
    return _plan([{
        "source": "raw:0", "sheet_name": "합계",
        "ops": [{"op": "groupby", "by": ["이름"],
                 "agg": [{"col": "값", "fn": "sum", "as": "합계"}]},
                {"op": "top", "n": n_top}],
        "column_types": {"합계": "integer"},
        "totals": {"row": {"label": "합계"}},
    }])


class TestSmallSheets:
    @pytest.mark.asyncio
    async def test_small_sheet_values_include_formula_total(self, tmp_path):
        result = await _generate(
            _gen(tmp_path), _FakeLLM(_sum_sheet(3)), analysis_source=_raw_source(10)
        )
        assert len(result.small_sheets) == 1
        sheet = result.small_sheets[0]
        assert sheet.name == "합계" and list(sheet.columns) == ["이름", "합계"]
        assert sheet.rows[-1][0] == "합계"
        # top 은 정렬 없이 앞 3행(n0~n2) — 합계 행은 SUM 수식의 계산값
        assert [r[0] for r in sheet.rows] == ["n0", "n1", "n2", "합계"]
        assert sheet.rows[-1][1].replace(",", "") == str(0 + 1 + 2)

    @pytest.mark.asyncio
    async def test_large_sheet_excluded(self, tmp_path):
        result = await _generate(
            _gen(tmp_path),
            _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "원본"}])),
            analysis_source=_raw_source(SMALL_SHEET_MAX_ROWS + 1),
        )
        assert result.small_sheets == ()

    @pytest.mark.asyncio
    async def test_no_reader_no_values(self, tmp_path):
        result = await _generate(
            _gen(tmp_path, reader=False), _FakeLLM(_sum_sheet(3)),
            analysis_source=_raw_source(10),
        )
        assert result.small_sheets == ()

    @pytest.mark.asyncio
    async def test_reader_failure_keeps_result(self, tmp_path):
        gen = _gen(tmp_path)
        gen._preview_reader = MagicMock()
        gen._preview_reader.read.side_effect = RuntimeError("boom")
        result = await _generate(
            gen, _FakeLLM(_sum_sheet(3)), analysis_source=_raw_source(10)
        )
        assert result.file_id and result.small_sheets == ()
