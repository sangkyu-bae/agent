"""미리보기 셀 서식 표시 규칙 (excel-number-format Design §3.2, T-8)."""
import datetime

import pytest
from src.domain.excel_preview.number_format_policy import format_for_display


@pytest.mark.parametrize(
    "value, fmt, expected",
    [
        (14440, "#,##0", "14,440"),
        (126032, "#,##0", "126,032"),
        (-4115, "#,##0", "-4,115"),
        (1234.5, "#,##0", "1,235"),
        (107.7046783625731, "#,##0.0", "107.7"),
        (107.7046783625731, "#,##0.00", "107.70"),
        (0.05, "0.0", "0.1"),  # half-up (엑셀과 같음)
        (2.5, "0", "3"),
        (-0.04, "0.0", "0.0"),  # -0.0 은 0.0
        (1234.5678, "0.000", "1234.568"),
        (1000000, "#,##0.0", "1,000,000.0"),
        (0.105, "0.0%", "10.5%"),
        (0.5, "0%", "50%"),
        (1.2345, "0.00%", "123.45%"),
        (-1234, "#,##0;-#,##0", "-1,234"),  # 첫 구역만
        (datetime.date(2026, 7, 5), "yyyy-mm-dd", "2026-07-05"),
        (datetime.datetime(2026, 7, 5, 13, 0), "yyyy-mm-dd", "2026-07-05"),
        (datetime.date(2026, 7, 5), "yyyy/mm/dd", "2026/07/05"),
        (datetime.date(2026, 7, 5), "yyyy.mm.dd", "2026.07.05"),
    ],
)
def test_supported_formats(value, fmt, expected):
    assert format_for_display(value, fmt) == expected


@pytest.mark.parametrize(
    "value, fmt",
    [
        (1.5, "General"),
        (1.5, None),
        (1.5, ""),
        (1.5, '"$"#,##0'),
        (1.5, "@"),
        (1.5, "hh:mm"),
        (1.5, "# ?/?"),
        ("1,234", "#,##0"),
        (True, "#,##0"),
        (None, "#,##0"),
        (float("nan"), "#,##0"),
        (float("inf"), "0.0"),
        ("2026-07-05", "yyyy-mm-dd"),
        (12345, "yyyy-mm-dd"),  # 날짜 서식인데 숫자(직렬값) — 원값
        (1.5, "0" * 70),  # 64자 초과
    ],
)
def test_unsupported_returns_none(value, fmt):
    assert format_for_display(value, fmt) is None


def test_first_section_with_colored_negative_section():
    assert format_for_display(-1.5, "#,##0;[Red]-#,##0.0") == "-2"


def test_int_subclass_bool_never_formatted():
    assert format_for_display(False, "0") is None


# ── Analysis Act-1 (G-1·G-3·G-4) ────────────────────────────────────────────
def test_huge_number_returns_none_instead_of_raising():  # G-1 / Design §6 E-2
    assert format_for_display(1e30, "#,##0.00") is None
    assert format_for_display(10**40, "0.0%") is None


def test_length_limit_applies_to_otherwise_valid_format():  # G-3
    valid_but_long = "0." + "0" * 70
    assert len(valid_but_long) > 64
    assert format_for_display(1.5, valid_but_long) is None
    assert format_for_display(1.5, "0." + "0" * 10) == "1.5000000000"


def test_colored_first_section_unsupported():  # G-4
    assert format_for_display(1.5, "[Red]#,##0") is None
