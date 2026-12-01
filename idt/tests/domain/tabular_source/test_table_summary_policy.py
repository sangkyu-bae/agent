"""큰 표 요약 정책 (agent-stream-noise-fix Design §3.1·§3.2, T-1~T-7)."""
from __future__ import annotations

import json

import pytest
from src.domain.tabular_source.table_extract_policy import extract_tables
from src.domain.tabular_source.table_summary_policy import (
    TableSummaryPolicy,
    summarize_large_tables,
)

POLICY = TableSummaryPolicy(min_rows=50, sample_rows=5)
COLUMNS = ["부서", "기간", "계정", "금액"]


def _rows(n: int) -> list[list]:
    return [
        [f"팀{i % 10}", f"2026-{i % 12 + 1:02d}", "급여", 1000 + i]
        for i in range(n)
    ]


def _table(n: int) -> dict:
    return {"columns": COLUMNS, "rows": _rows(n), "total": n, "truncated": False}


def _markdown(n: int) -> str:
    lines = ["| 부서 | 1월 | 2월 |", "|---|---|---|"]
    lines += [f"| 팀{i} | {i} | {i * 2} |" for i in range(n)]
    return "\n".join(lines)


# T-1
def test_large_json_table_is_cut_to_sample_rows():
    payload = {"query": "SELECT ...", **_table(358)}
    result = summarize_large_tables(json.dumps(payload, ensure_ascii=False), POLICY)

    assert result.summarized is True
    assert result.tables == 1
    assert result.rows_total == 358
    data = json.loads(result.text)
    assert data["rows"] == _rows(5)
    assert data["columns"] == COLUMNS
    assert data["query"] == "SELECT ..."          # 다른 키 유지
    assert data["total"] == 358 and data["truncated"] is False
    assert data["summary"]["shown_rows"] == 5
    assert data["summary"]["total_rows"] == 358
    assert "358행" in data["summary"]["note"]
    assert "원천" in data["summary"]["note"]
    assert "\\u" not in result.text and "팀1" in result.text  # ensure_ascii=False


# T-2
def test_table_at_threshold_is_untouched_same_object():
    text = json.dumps(_table(50), ensure_ascii=False)
    result = summarize_large_tables(text, POLICY)
    assert result.summarized is False
    assert result.text is text
    assert result.tables == 0 and result.rows_total == 0


# T-3
def test_nested_table_one_level_down_is_summarized():
    payload = {"result": _table(120), "meta": {"source": "ledger"}}
    text = json.dumps(payload, ensure_ascii=False)
    result = summarize_large_tables(text, POLICY)
    data = json.loads(result.text)
    assert result.summarized is True
    assert len(data["result"]["rows"]) == 5
    assert data["meta"] == {"source": "ledger"}


def test_top_level_array_of_tables_only_large_ones_cut():
    text = json.dumps([_table(10), _table(80)], ensure_ascii=False)
    result = summarize_large_tables(text, POLICY)
    data = json.loads(result.text)
    assert len(data[0]["rows"]) == 10 and "summary" not in data[0]
    assert len(data[1]["rows"]) == 5
    assert result.tables == 1 and result.rows_total == 80


def test_fenced_json_table_inside_text_is_summarized():
    fence = "```json\n" + json.dumps(_table(70), ensure_ascii=False) + "\n```"
    text = f"조회 결과입니다.\n{fence}\n끝."
    result = summarize_large_tables(text, POLICY)
    assert result.summarized is True
    assert result.text.startswith("조회 결과입니다.\n```json\n")
    assert result.text.endswith("\n```\n끝.")
    assert len(extract_tables(result.text)[0].rows) == 5


# T-4
def test_markdown_table_keeps_surrounding_text():
    text = "# 인건비 원장\n설명 문단.\n\n" + _markdown(120) + "\n\n출처: 재무팀"
    result = summarize_large_tables(text, POLICY)

    assert result.summarized is True
    assert result.rows_total == 120
    head = "# 인건비 원장\n설명 문단.\n\n| 부서 | 1월 | 2월 |\n|---|---|---|\n"
    assert result.text.startswith(head)
    assert result.text.endswith("\n\n출처: 재무팀")
    assert "| 팀4 | 4 | 8 |" in result.text
    assert "| 팀5 | 5 | 10 |" not in result.text
    assert "120행" in result.text
    # 요약본에서 표로 읽히는 것은 앞 5행뿐 (원천 추출은 원문을 써야 한다)
    assert len(extract_tables(result.text)[0].rows) == 5


def test_small_markdown_table_untouched():
    text = "앞\n" + _markdown(50) + "\n뒤"
    result = summarize_large_tables(text, POLICY)
    assert result.summarized is False and result.text is text


# T-5
@pytest.mark.parametrize(
    "value", [None, "", "   ", "표 없는 일반 문장 | 파이프 하나", 123],
)
def test_no_table_returns_input(value):
    result = summarize_large_tables(value, POLICY)
    assert result.summarized is False
    assert result.text is value


def test_invalid_json_falls_back_to_original():
    text = '{"columns": ["a"], "rows": [1, 2'
    result = summarize_large_tables(text, POLICY)
    assert result.summarized is False and result.text is text


# T-6
def test_dict_rows_are_cut_too():
    rows = [{"부서": f"팀{i}", "금액": i} for i in range(60)]
    text = json.dumps({"columns": ["부서", "금액"], "rows": rows}, ensure_ascii=False)
    data = json.loads(summarize_large_tables(text, POLICY).text)
    assert data["rows"] == rows[:5]
    assert data["summary"]["total_rows"] == 60


# T-7
@pytest.mark.parametrize(
    "min_rows, sample_rows",
    [(0, 0), (-1, 0), (10, -1), (10, 11)],
)
def test_invalid_policy_values_raise(min_rows, sample_rows):
    with pytest.raises(ValueError):
        TableSummaryPolicy(min_rows=min_rows, sample_rows=sample_rows)


def test_default_policy_values():
    policy = TableSummaryPolicy()
    assert (policy.min_rows, policy.sample_rows) == (50, 5)
