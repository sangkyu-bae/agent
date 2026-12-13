"""join 키 정규화 정책 테스트 (excel-multi-source-join Design §3.5·§3.6).

엑셀에서 같은 키가 숫자·문자·날짜 형식으로 섞여 들어와도 같은 값으로 연결되게 맞춘다.
빈 키는 어떤 키와도 연결하지 않는다.
"""
import datetime
import math

import pytest

from src.domain.excel_generator.join_key_policy import (
    JOIN_MAX_ROW_RATIO,
    join_row_limit,
    normalize_key,
    normalize_key_tuple,
)


class TestNormalizeKeyEmpty:
    @pytest.mark.parametrize("value", [None, "", "   ", float("nan")])
    def test_empty_values_have_no_key(self, value):
        assert normalize_key(value) is None


class TestNormalizeKeyNumbers:
    @pytest.mark.parametrize("value", [1, 1.0, "1", "001", "1.0", " 1 ", "+1"])
    def test_integer_like_values_share_one_key(self, value):
        assert normalize_key(value) == "1"

    @pytest.mark.parametrize("value", [1.5, "1.50", "01.5"])
    def test_decimal_values_drop_trailing_zeros(self, value):
        assert normalize_key(value) == "1.5"

    def test_negative_number(self):
        assert normalize_key("-007") == "-7"

    def test_comma_number_stays_text(self):
        # Design §3.5: 쉼표 숫자는 코드값일 수 있어 문자 그대로 둔다
        assert normalize_key("1,000") == "1,000"

    def test_bool_is_not_number(self):
        assert normalize_key(True) == "True"

    def test_known_limit_leading_zero_codes_collide(self):
        # Design §3.5 알려진 한계 — 테스트로 고정해 바뀌면 드러나게 한다
        assert normalize_key("001") == normalize_key("01")

    def test_infinite_float_is_text(self):
        assert normalize_key(math.inf) == "inf"


class TestNormalizeKeyDates:
    @pytest.mark.parametrize(
        "value",
        [
            datetime.datetime(2026, 1, 5),
            datetime.date(2026, 1, 5),
            "2026-01-05",
            "2026.1.5",
            "2026/01/05",
        ],
    )
    def test_dates_share_iso_key(self, value):
        assert normalize_key(value) == "2026-01-05"

    def test_datetime_with_time_keeps_time(self):
        value = datetime.datetime(2026, 1, 5, 9, 30)
        assert normalize_key(value) == "2026-01-05T09:30:00"

    def test_date_inside_longer_text_is_text(self):
        assert normalize_key("A-2026-01-05") == "A-2026-01-05"


class TestNormalizeKeyText:
    def test_strips_surrounding_spaces(self):
        assert normalize_key("  A01 ") == "A01"

    def test_keeps_case(self):
        assert normalize_key("abc") != normalize_key("ABC")


class TestNormalizeKeyTuple:
    def test_all_present(self):
        assert normalize_key_tuple(["001", 2026]) == ("1", "2026")

    def test_any_empty_means_no_key(self):
        assert normalize_key_tuple(["A", None]) is None
        assert normalize_key_tuple(["", "B"]) is None


class TestJoinRowLimit:
    def test_default_ratio(self):
        assert JOIN_MAX_ROW_RATIO == 2

    def test_limit_is_ratio_times_left(self):
        assert join_row_limit(100, 2) == 200

    def test_limit_allows_at_least_one_extra_row(self):
        # 왼쪽이 0·1행이어도 1:1 연결은 막히지 않는다
        assert join_row_limit(0, 2) == 1
        assert join_row_limit(1, 1) == 2
