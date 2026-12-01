"""도구 결과 표 추출 정책 테스트 (excel-report-pivot-sources Design §3.7, §8.2 U8).

표준 JSON 표({"columns", "rows"}: 전체·1단계 중첩·코드펜스)와 마크다운 표를 찾는다.
설명문 속 `|` 한 줄, 행 폭이 어긋난 JSON 표는 표가 아니다.
상한을 넘으면 절단 + truncated.
"""

import json

from src.domain.tabular_source.table_extract_policy import (
    MAX_ROWS_PER_TABLE,
    MAX_TABLES_PER_MESSAGE,
    extract_tables,
    extract_tables_with_rejects,
)

STANDARD = {
    "columns": ["부서", "기간", "금액"],
    "rows": [["A", "2026-01", 100], ["B", "2026-01", 200]],
    "total": 2,
    "truncated": False,
}


class TestStandardJson:
    def test_whole_text(self):
        tables = extract_tables(json.dumps(STANDARD, ensure_ascii=False))
        assert len(tables) == 1
        t = tables[0]
        assert t.columns == ["부서", "기간", "금액"]
        assert t.rows == [["A", "2026-01", 100], ["B", "2026-01", 200]]
        assert t.truncated is False and t.total == 2

    def test_one_level_nested(self):
        text = json.dumps({"status": "ok", "result": STANDARD}, ensure_ascii=False)
        assert len(extract_tables(text)) == 1

    def test_list_of_tables(self):
        text = json.dumps([STANDARD, STANDARD], ensure_ascii=False)
        assert len(extract_tables(text)) == 2

    def test_fenced_json_block(self):
        text = "조회 결과입니다.\n```json\n" + json.dumps(STANDARD) + "\n```\n끝."
        assert len(extract_tables(text)) == 1

    def test_source_truncated_flag_kept(self):
        payload = dict(STANDARD, truncated=True, total=5000)
        t = extract_tables(json.dumps(payload))[0]
        assert t.truncated is True and t.total == 5000

    def test_row_width_mismatch_is_not_a_table(self):
        payload = dict(STANDARD, rows=[["A", "2026-01"]])
        assert extract_tables(json.dumps(payload)) == []

    def test_empty_rows_or_bad_columns_not_table(self):
        assert extract_tables(json.dumps(dict(STANDARD, rows=[]))) == []
        assert extract_tables(json.dumps(dict(STANDARD, columns=["a", "a", "b"]))) == []
        assert extract_tables(json.dumps(dict(STANDARD, columns=[1, 2, 3]))) == []

    def test_records_list_not_extracted(self):  # list[dict] 레코드는 범위 밖
        assert extract_tables(json.dumps([{"a": 1}, {"a": 2}])) == []

    def test_deeper_nesting_ignored(self):
        text = json.dumps({"a": {"b": STANDARD}})
        assert extract_tables(text) == []


class TestMarkdown:
    MD = (
        "[위키 문서: 원장]\n\n설명 문단입니다.\n\n"
        "| 부서 | 기간 | 금액 |\n"
        "|:---|:---:|---:|\n"
        "| A | 2026-01 | 52,000,000 |\n"
        "| B | 2026-01 |  |\n"
        "\n뒤 문단."
    )

    def test_basic_table(self):
        t = extract_tables(self.MD)[0]
        assert t.columns == ["부서", "기간", "금액"]
        assert t.rows == [["A", "2026-01", "52,000,000"], ["B", "2026-01", None]]
        assert t.truncated is False

    def test_escaped_pipe_and_width_padding(self):
        md = "| a | b |\n|---|---|\n| x \\| y | 1 | extra |\n| z |\n"
        t = extract_tables(md)[0]
        assert t.rows == [["x | y", "1"], ["z", None]]

    def test_without_outer_pipes(self):
        md = "a | b\n--- | ---\n1 | 2\n"
        assert extract_tables(md)[0].rows == [["1", "2"]]

    def test_single_pipe_line_not_table(self):
        assert extract_tables("선택지는 A | B 입니다.") == []

    def test_header_without_separator_not_table(self):
        assert extract_tables("| a | b |\n| 1 | 2 |\n") == []

    def test_single_column_not_table(self):
        assert extract_tables("| a |\n|---|\n| 1 |\n") == []

    def test_two_tables(self):
        md = (
            "| a | b |\n|---|---|\n| 1 | 2 |\n\n글\n\n| c | d |\n|---|---|\n| 3 | 4 |\n"
        )
        assert [t.columns for t in extract_tables(md)] == [["a", "b"], ["c", "d"]]


class TestLimits:
    def test_rows_truncated(self):
        payload = {
            "columns": ["a", "b"],
            "rows": [[i, i] for i in range(MAX_ROWS_PER_TABLE + 5)],
        }
        t = extract_tables(json.dumps(payload))[0]
        assert len(t.rows) == MAX_ROWS_PER_TABLE and t.truncated is True

    def test_tables_per_message_capped(self):
        text = json.dumps([STANDARD] * (MAX_TABLES_PER_MESSAGE + 2))
        assert len(extract_tables(text)) == MAX_TABLES_PER_MESSAGE

    def test_non_text_and_plain_text(self):
        assert extract_tables("") == []
        assert extract_tables("표가 없는 평범한 답변입니다.") == []
        assert extract_tables("{not json") == []


class TestRejectedCount:  # Analysis G-7 — 버린 JSON 표 개수를 알려 application이 경고
    def test_counts_malformed_json_tables(self):
        bad = dict(STANDARD, rows=[["A", "2026-01"]])  # 행 폭 불일치
        text = json.dumps([STANDARD, bad])
        tables, rejected = extract_tables_with_rejects(text)
        assert len(tables) == 1 and rejected == 1

    def test_non_table_json_not_counted(self):
        tables, rejected = extract_tables_with_rejects(json.dumps({"status": "ok"}))
        assert tables == [] and rejected == 0
