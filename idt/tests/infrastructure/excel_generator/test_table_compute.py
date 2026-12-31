"""파일 없는 표 계산 — table-compute-worker Design §3.2, T-4~T-7."""
from unittest.mock import MagicMock

import pytest
from src.domain.excel_generator.exceptions import ExcelGenerateError, NoExcelDataError
from src.infrastructure.excel.preview_reader import ExcelPreviewReader
from src.infrastructure.excel_export.styled_excel_exporter import StyledExcelExporter
from src.infrastructure.excel_generator.generator import ExcelGenerator

from tests.infrastructure.excel_generator.test_generator import (
    _FakeLLM,
    _plan,
    _raw_source,
)


def _gen(reader=True):
    store = MagicMock()
    gen = ExcelGenerator(
        exporter=StyledExcelExporter(MagicMock()),
        attachment_store=store,
        logger=MagicMock(),
        preview_reader=ExcelPreviewReader() if reader else None,
    )
    return gen, store


async def _compute(gen, llm, analysis_source, max_rows=50, max_cols=10):
    return await gen.compute(
        llm=llm, analysis_source=analysis_source, attachments=[],
        evidence_block="", conversation_block="합계는?",
        request_id="r", max_rows=max_rows, max_cols=max_cols,
    )


def _sum_plan(n_top: int) -> str:
    return _plan([{
        "source": "raw:0", "sheet_name": "합계",
        "ops": [{"op": "groupby", "by": ["이름"],
                 "agg": [{"col": "값", "fn": "sum", "as": "합계"}]},
                {"op": "top", "n": n_top}],
        "column_types": {"합계": "integer"},
        "totals": {"row": {"label": "합계"}},
    }])


class TestCompute:
    @pytest.mark.asyncio
    async def test_values_with_total_and_no_save(self):  # T-4
        gen, store = _gen()
        result = await _compute(gen, _FakeLLM(_sum_plan(3)), _raw_source(10))
        sheet = result.sheets[0]
        assert sheet.name == "합계" and list(sheet.columns) == ["이름", "합계"]
        assert [r[0] for r in sheet.rows] == ["n0", "n1", "n2", "합계"]
        assert sheet.rows[-1][1].replace(",", "") == "3"
        assert result.cut_sheets == ()
        store.save.assert_not_called()

    @pytest.mark.asyncio
    async def test_large_sheet_cut(self):  # T-5
        gen, _ = _gen()
        llm = _FakeLLM(_plan([{"source": "raw:0", "sheet_name": "원본"}]))
        result = await _compute(gen, llm, _raw_source(60), max_rows=50)
        assert len(result.sheets[0].rows) == 50
        assert result.cut_sheets == ("원본",)
        assert result.total_rows["원본"] == 60

    @pytest.mark.asyncio
    async def test_no_source_raises(self):  # T-6
        gen, _ = _gen()
        with pytest.raises(NoExcelDataError):
            await _compute(gen, _FakeLLM(_plan([])), [])

    @pytest.mark.asyncio
    async def test_no_reader_raises(self):  # T-6
        gen, _ = _gen(reader=False)
        with pytest.raises(ExcelGenerateError):
            await _compute(gen, _FakeLLM(_sum_plan(3)), _raw_source(10))


class TestComputeNotes:
    """excel-join-reject-surface §3.6 (T8): 표 계산 결과도 메모를 싣는다."""

    def _gen_ratio1(self):
        gen = ExcelGenerator(
            exporter=StyledExcelExporter(MagicMock()), attachment_store=MagicMock(),
            logger=MagicMock(), preview_reader=ExcelPreviewReader(),
            join_max_row_ratio=1,
        )
        return gen

    @pytest.mark.asyncio
    async def test_rejection_and_skipped_file_in_notes(self):
        from tests.infrastructure.excel_generator.test_generator_multi_source import (
            _JOIN_PLAN,
            _PREFIX,
            _SPLIT_PLAN,
            _dup_source,
        )
        from tests.infrastructure.excel_generator.test_generator_multi_source import (
            _FakeLLM as _SeqLLM,
        )

        source = _dup_source()
        source[0]["excel"]["metadata"]["skipped"] = [
            {"file": "b.xlsx", "reason": "손상"},
        ]
        result = await _compute(
            self._gen_ratio1(), _SeqLLM(_JOIN_PLAN, _SPLIT_PLAN), source,
        )
        assert any("b.xlsx" in n for n in result.notes)
        assert any(n.startswith(_PREFIX) for n in result.notes)

    @pytest.mark.asyncio
    async def test_no_notes_by_default(self):
        gen, _ = _gen()
        result = await _compute(gen, _FakeLLM(_sum_plan(3)), _raw_source(10))
        assert result.notes == ()
