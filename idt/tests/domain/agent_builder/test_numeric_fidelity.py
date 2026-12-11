"""NumericFidelityPolicy 단위 테스트 (sub-agent-handoff-quality Design §3.2 N-1~N-5)."""
from src.domain.agent_builder.numeric_fidelity import NumericFidelityPolicy


class TestNumbers:
    def test_n1_comma_and_trailing_zero_are_normalized(self):
        nums = NumericFidelityPolicy.numbers("매출 1,234,567억, 성장률 3.50%, 비율 2.0")
        assert {"1234567", "3.5%", "2"} <= nums

    def test_n2_single_digits_are_ignored(self):
        assert NumericFidelityPolicy.numbers("1. 공시 2. 주가 3개") == set()

    def test_n3_dates_are_normalized_to_one_form(self):
        """Act-1 G-1: 구분자·8자리 표기와 상관없이 같은 날짜는 같은 토큰."""
        nums = NumericFidelityPolicy.numbers(
            "기준일 2026-12-10, 공시일 2026.12.09, 접수 20261130"
        )
        assert {"2026-12-10", "2026-12-09", "2026-11-30"} <= nums


class TestInvented:
    def test_n4_summary_numbers_inside_source_pass(self):
        source = "당기순이익 34,451억원, 영업이익 6조 5,700억원, 2026-11-14 공시"
        summary = "당기순이익 34451억원 · 2026-11-14 공시"
        assert NumericFidelityPolicy.invented(source, summary) == []

    def test_n5_new_number_is_reported(self):
        source = "당기순이익 34,451억원"
        summary = "당기순이익 3.4조원(34,451억원)"
        assert NumericFidelityPolicy.invented(source, summary) == ["3.4"]

    def test_unit_conversion_counts_as_invented(self):
        assert NumericFidelityPolicy.invented("매출 300조", "매출 3000000억") == [
            "3000000"
        ]

    def test_n6_date_components_from_source_pass(self):
        """Act-1 G-1: 요약이 원문 날짜를 '12-09'·'2026년 11월 9일'로 줄여 써도 통과."""
        source = '"date": "2026-12-09", "ts": "2026-11-09"'
        summary = "12-09 종가, 2026년 11월 9일 공시, 11/09 거래량"
        assert NumericFidelityPolicy.invented(source, summary) == []

    def test_n7_date_separator_and_compact_form_are_equal(self):
        source = "rcept_dt 20261130, 기준 2026.12.09"
        summary = "2026-11-30 접수, 2026/12/09 기준"
        assert NumericFidelityPolicy.invented(source, summary) == []

    def test_n8_percent_sign_is_equivalent(self):
        source = '"change_rate": "2.52", 성장률 3.5%'
        summary = "등락률 2.52%, 성장률 3.5"
        assert NumericFidelityPolicy.invented(source, summary) == []

    def test_n9_date_components_do_not_whitelist_other_numbers(self):
        """날짜 조각 인정이 엉뚱한 숫자까지 통과시키지 않는다."""
        source = "2026-12-09 공시"
        invented = NumericFidelityPolicy.invented(source, "100건, 2025년")
        assert invented == ["100", "2025"]

    def test_order_is_summary_order_without_duplicates(self):
        assert NumericFidelityPolicy.invented("10", "99와 77 그리고 99") == ["99", "77"]
