"""여러 첨부 엑셀 병합·분석 프롬프트 요약 테스트 (excel-multi-source-join Design §3.2·§6.2).

파일이 여러 개면 원천 1건으로 묶고 시트 키를 "파일명 / 시트명"으로 바꾼다.
파일 1개(제외 파일 없음)는 손대지 않는다 — 기존 경로 바이트 동일(FR-13).
"""
import pytest

from src.domain.excel.services.excel_merge import (
    is_merged,
    merge_excel_data,
    select_prompt_view,
    summarize_for_prompt,
)


def _sheet(name: str, columns: list[str], rows: list[dict]) -> dict:
    return {
        "sheet_name": name,
        "data": rows,
        "columns": columns,
        "dtypes": {c: "object" for c in columns},
        "row_count": len(rows),
        "column_count": len(columns),
    }


def _excel(filename: str, sheets: dict) -> dict:
    return {
        "file_id": f"id-{filename}",
        "filename": filename,
        "sheets": sheets,
        "metadata": {"file_id": f"id-{filename}", "filename": filename},
    }


JAN = _excel("1월.xlsx", {"Sheet1": _sheet("Sheet1", ["a"], [{"a": 1}])})
FEB = _excel("2월.xlsx", {"Sheet1": _sheet("Sheet1", ["a"], [{"a": 2}])})


class TestMergeSingle:
    def test_single_file_returned_as_is(self):
        assert merge_excel_data([("1월.xlsx", JAN)]) is JAN

    def test_single_file_not_marked_merged(self):
        assert not is_merged(merge_excel_data([("1월.xlsx", JAN)]))

    def test_empty_parts_raise(self):
        with pytest.raises(ValueError):
            merge_excel_data([])


class TestMergeMany:
    def test_sheet_keys_are_prefixed_by_file(self):
        merged = merge_excel_data([("1월.xlsx", JAN), ("2월.xlsx", FEB)])
        assert list(merged["sheets"]) == ["1월.xlsx / Sheet1", "2월.xlsx / Sheet1"]
        assert merged["sheets"]["2월.xlsx / Sheet1"]["data"] == [{"a": 2}]

    def test_filename_and_metadata(self):
        merged = merge_excel_data([("1월.xlsx", JAN), ("2월.xlsx", FEB)])
        assert merged["filename"] == "1월.xlsx 외 1개"
        assert merged["file_id"] == ""
        assert merged["metadata"]["files"] == ["1월.xlsx", "2월.xlsx"]
        assert merged["metadata"]["skipped"] == []
        assert is_merged(merged)

    def test_inputs_are_not_mutated(self):
        merge_excel_data([("1월.xlsx", JAN), ("2월.xlsx", FEB)])
        assert list(JAN["sheets"]) == ["Sheet1"]
        assert "files" not in JAN["metadata"]

    def test_duplicate_file_names_get_number(self):
        merged = merge_excel_data([("a.xlsx", JAN), ("a.xlsx", FEB), ("a.xlsx", JAN)])
        assert list(merged["sheets"]) == [
            "a.xlsx / Sheet1", "a (2).xlsx / Sheet1", "a (3).xlsx / Sheet1",
        ]
        assert merged["metadata"]["files"] == ["a.xlsx", "a (2).xlsx", "a (3).xlsx"]

    def test_one_success_with_skipped_is_still_merged(self):
        # Design §8.2 U12 — 첨부가 2개 이상이면 하나만 읽혀도 제외 사유를 남긴다
        skipped = [{"file": "2월.xlsx", "reason": "파싱 실패"}]
        merged = merge_excel_data([("1월.xlsx", JAN)], skipped=skipped)
        assert list(merged["sheets"]) == ["1월.xlsx / Sheet1"]
        assert merged["filename"] == "1월.xlsx"
        assert merged["metadata"]["skipped"] == skipped
        assert is_merged(merged)


class TestPromptView:
    def _big_merged(self) -> dict:
        rows = [{"a": i, "b": "x" * 50} for i in range(500)]
        big = _excel("big.xlsx", {"S": _sheet("S", ["a", "b"], rows)})
        return merge_excel_data([("big.xlsx", big), ("1월.xlsx", JAN)])

    def test_summary_keeps_shape_and_head(self):
        summary = summarize_for_prompt(self._big_merged(), head_rows=3)
        sheet = summary["sheets"]["big.xlsx / S"]
        assert sheet["columns"] == ["a", "b"]
        assert sheet["row_count"] == 500
        assert sheet["head"] == [{"a": i, "b": "x" * 50} for i in range(3)]
        assert "data" not in sheet
        assert summary["metadata"]["files"] == ["big.xlsx", "1월.xlsx"]

    def test_unmerged_always_full(self):
        assert select_prompt_view(JAN, max_chars=10, head_rows=3) is JAN

    def test_merged_under_budget_is_full(self):
        merged = merge_excel_data([("1월.xlsx", JAN), ("2월.xlsx", FEB)])
        assert select_prompt_view(merged, max_chars=100_000, head_rows=3) is merged

    def test_merged_over_budget_is_summary(self):
        merged = self._big_merged()
        view = select_prompt_view(merged, max_chars=1_000, head_rows=3)
        assert view is not merged
        assert "head" in view["sheets"]["big.xlsx / S"]


class TestSkippedNotes:
    def test_note_text(self):
        from src.domain.excel.services.excel_merge import skipped_note
        assert skipped_note("b.xlsx", "손상") == "⚠️ 「b.xlsx」은 읽지 못해 제외했습니다: 손상"

    def test_notes_from_merged_metadata(self):
        from src.domain.excel.services.excel_merge import skipped_notes
        excel = {"metadata": {"skipped": [{"file": "b.xlsx", "reason": "손상"}]}}
        assert skipped_notes(excel) == ["⚠️ 「b.xlsx」은 읽지 못해 제외했습니다: 손상"]

    def test_no_metadata_is_empty(self):
        from src.domain.excel.services.excel_merge import skipped_notes
        assert skipped_notes(None) == []
        assert skipped_notes({"sheets": {}}) == []
