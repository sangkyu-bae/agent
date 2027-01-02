"""web-search-freshness Design §3.2 — 최신 값 선택과 확인 판정 (T1~T5)."""
from __future__ import annotations

from dataclasses import replace

import pytest
from src.domain.deep_search.freshness import FreshnessPolicy, mentions_value
from src.domain.deep_search.schemas import (
    MAX_EVIDENCE_PER_REQUIREMENT,
    merge_evidence,
)

from tests.application.deep_search._base_rate_fixture import (
    HIKE_URL,
    REQUIREMENT,
    TODAY,
    evidence,
    hike_evidence,
    november_29_results,
)


def _resolve(items):
    return FreshnessPolicy.resolve(REQUIREMENT, items, TODAY)


def test_t1_november_29_results_are_not_confirmed_as_latest():
    """SC-1: 당시 5건이면 3.00%(8-27)를 고르되 최신으로 확인하지 않는다."""
    result = _resolve(november_29_results())
    assert (result.value, result.as_of, result.confirmed) == (
        "3.00%",
        "2026-08-27",
        False,
    )
    assert [e.value for e in result.adopted] == ["3.00%"]


def test_t2_newer_value_wins_over_higher_confidence():
    """SC-2: 11-26 인상 자료가 있으면 확신도가 낮아도 3.25% 를 고른다."""
    result = _resolve([*november_29_results(), hike_evidence()])
    assert (result.value, result.as_of, result.confirmed) == (
        "연 3.25%",
        "2026-11-26",
        True,
    )
    assert [e.source for e in result.adopted] == [HIKE_URL]


def test_t3_future_dated_forecast_is_excluded():
    result = _resolve([evidence("3.25%", "2026-11-26"), evidence("3.75%", "2027-06")])
    assert result.value == "3.25%"


def test_only_future_evidence_adopts_nothing():
    result = _resolve([evidence("3.75%", "2027", recent=True)])
    assert result.adopted == ()
    assert result.confirmed is False


@pytest.mark.parametrize(("raw", "expected"), [
    ("2026-08-27", "2026-08-27"), ("2026.8.27", "2026-08-27"),
    ("2026년 8월 27일", "2026-08-27"), ("2026-08", "2026-08"), ("2025", "2025"),
    ("", ""), ("최근", ""), ("2026-13-40", ""), ("2026Q1", ""),
])
def test_t3_as_of_is_normalized(raw, expected):
    assert _resolve([evidence("3%", raw)]).as_of == expected


def test_t3_month_precision_loses_to_exact_day_in_same_month():
    result = _resolve([evidence("3.00%", "2026-11"), evidence("3.25%", "2026-11-26")])
    assert result.value == "3.25%"


def test_t3_dated_evidence_beats_undated():
    result = _resolve(
        [evidence("2.5%", "", confidence=1.0), evidence("3.00%", "2026-08-27")]
    )
    assert result.value == "3.00%"


def test_t3_undated_only_is_never_confirmed():
    result = _resolve([evidence("3.25%", "", recent=True)])
    assert (result.value, result.as_of, result.confirmed) == ("3.25%", "", False)


def test_t3_same_date_prefers_confidence():
    result = _resolve([
        evidence("3.0%", "2026-11-26", confidence=0.6),
        evidence("3.25%", "2026-11-26", confidence=0.9),
    ])
    assert result.value == "3.25%"


@pytest.mark.parametrize(("a", "b", "same"), [
    ("3.0%", "연 3.00%", True), ("1,200원", "1200 원", True),
    ("홍 길동", "홍길동", True), ("1조 2,000억", "1조 3,000억", False),
    ("3억", "3조", False), ("3억원", "3억 원", True),
    ("3억원", "3억 달러", False), ("3.50-3.75%", "3.50~3.75%", True),
])
def test_t3_value_notation(a, b, same):
    result = _resolve(
        [evidence(a, "2026-11-26"), evidence(b, "2026-11-26", confidence=0.5)]
    )
    assert (len(result.adopted) == 2) is same


def test_empty_value_adopts_only_the_selected_one():
    result = _resolve([evidence("", "2026-11-26"), evidence("", "2026-11-25")])
    assert len(result.adopted) == 1


def test_t4_recent_search_with_only_old_value_does_not_confirm():
    """D-03: 최근 검색이 다른 값을 말하면 확인으로 치지 않는다."""
    result = _resolve([
        evidence("3.25%", "2026-11-26"),
        evidence("3.00%", "2026-08-27", recent=True),
    ])
    assert (result.value, result.confirmed) == ("3.25%", False)


def test_past_period_with_same_value_is_not_support():
    """값이 바뀌었다가 돌아온 경우, 과거의 같은 값은 현재 근거가 아니다."""
    result = _resolve([
        evidence("3.25%", "2026-11-26", source="https://e.example/now"),
        evidence("3.00%", "2026-08-27"),
        evidence("3.25%", "2023-01", source="https://e.example/2023", recent=True),
    ])
    assert [e.source for e in result.adopted] == ["https://e.example/now"]
    assert result.confirmed is False


def test_t5_merge_keeps_recent_flag():
    """일반·최근 검색의 같은 근거를 합쳐도 최근 확인 사실이 남는다."""
    general = evidence("3.25%", "2026-11-26", confidence=0.9)
    recent = evidence("3.25%", "2026-11-26", confidence=0.5, recent=True)
    for left, right in ((general, recent), (recent, general)):
        merged = merge_evidence([left], [right])
        assert len(merged) == 1
        assert merged[0].recent is True
        assert merged[0].confidence == 0.9


def test_cap_keeps_recent_evidence():
    """근거 상한 절삭이 최근 근거를 먼저 버리지 않는다."""
    many = [
        evidence("3.00%", "2026-08-27", source=f"https://e.example/{i}")
        for i in range(8)
    ]
    merged = merge_evidence(many, [hike_evidence()])
    assert HIKE_URL in [e.source for e in merged]


# ── Check(2026-12-31)에서 찾은 결함: G1·G2·G5·G8·G9 ─────────────

_HISTORY = (
    ("3.50%", "2023-01-13"), ("3.25%", "2024-10-11"), ("3.00%", "2024-11-28"),
    ("2.75%", "2025-02-25"), ("2.50%", "2025-05-29"), ("2.50%", "2026-01-15"),
    ("2.75%", "2026-07-16"), ("3.00%", "2026-08-27"), ("3.25%", "2026-11-26"),
)


def _outcome(items):
    result = _resolve(items)
    return result.value, result.as_of, result.confirmed


def test_g1_long_history_keeps_the_newest_value():
    """추이표 하나에서 9건을 뽑아도 마지막에 나온 최신 값이 버려지지 않는다."""
    history = [evidence(v, on, recent=True) for v, on in _HISTORY]
    assert _outcome(merge_evidence([], history)) == ("3.25%", "2026-11-26", True)


def test_g1_general_result_survives_many_recent_ones():
    old = [
        evidence("3.00%", "2026-08-27", source=f"https://e.example/{i}", recent=True)
        for i in range(9)
    ]
    merged = merge_evidence(old, [evidence("3.25%", "2026-11-26", confidence=0.6)])
    assert _outcome(merged) == ("3.25%", "2026-11-26", False)


def test_g1_adopted_evidence_is_limited_and_keeps_the_selected_one():
    """상한은 채택 단계에서 지킨다 — 본문이 길어지지 않는다."""
    same = [
        evidence("3.25%", "2026-11-26", source=f"https://e.example/{i}")
        for i in range(9)
    ]
    newest = evidence("3.25%", "2026-11-27", confidence=0.5, recent=True)
    result = _resolve(merge_evidence(same, [newest]))
    assert len(result.adopted) == MAX_EVIDENCE_PER_REQUIREMENT
    assert newest in result.adopted
    assert result.confirmed is True


def test_g2_same_text_with_different_values_is_not_merged():
    rows = [
        replace(evidence(v, on, recent=True), content="추이: 8/27 3.00%, 11/26 3.25%")
        for v, on in _HISTORY[-2:]
    ]
    assert _outcome(merge_evidence([], rows)) == ("3.25%", "2026-11-26", True)


def test_g2_basis_date_is_not_lost_by_merging():
    dated = evidence("3.25%", "2026-11-26", confidence=0.6)
    undated = evidence("3.25%", "", confidence=0.9, recent=True)
    assert _outcome(merge_evidence([dated], [undated])) == ("3.25%", "2026-11-26", True)


@pytest.mark.parametrize(("other_value", "other_as_of", "confirmed"), [
    ("3.25%", "2026-11", False),      # G8: 같은 달, 순서를 알 수 없음
    ("3.25%", "", False),             # G9: 날짜 없는 최근 자료가 다른 값을 말함
    ("3.25%", "2026-11-20", False),   # 같은 날 다른 값
    ("3.25%", "2026-10", True),       # 앞선 기간이 분명한 값
    ("2.75%", "", True),              # 바로 앞의 값 — 옛 값을 언급한 자료
    ("3.00%", "", True),              # 같은 값
])
def test_g8_g9_conflicting_recent_value_is_not_confirmed(
    other_value, other_as_of, confirmed,
):
    result = _resolve([
        evidence("3.00%", "2026-11-20", recent=True),
        evidence("2.75%", "2026-07-16"),
        evidence(other_value, other_as_of, confidence=0.5, recent=True),
    ])
    assert (result.value, result.confirmed) == ("3.00%", confirmed)


def test_g9_undated_value_from_general_search_does_not_block():
    """일반 검색의 날짜 없는 옛 글은 최신 여부를 뒤집지 않는다."""
    result = _resolve([hike_evidence(), evidence("2.5%", "")])
    assert result.confirmed is True


def test_newer_article_without_value_does_not_hide_the_value():
    result = _resolve([hike_evidence(), evidence("", "2026-11-28", recent=True)])
    assert (result.value, result.as_of) == ("연 3.25%", "2026-11-26")


@pytest.mark.parametrize(
    ("value", "text", "stated"),
    [
        ("3억원", "한도는 3억 원입니다", True),
        ("3억 원", "한도는 3억원입니다", True),
        ("3억원", "한도는 3억입니다", True),
        ("5,000만원", "5천만 원까지", True),
        ("1조 2,000억원", "1조 2천억 원", True),
        ("3.25%(2026.11.26)", "연 3.25%", True),
        ("2026년 11월 26일 기준 3.25%", "연 3.25%", True),
        ("1,350.4원", "약 1,350원", True),
        ("3억원", "3조 원입니다", False),
        ("3억원", "30억 원입니다", False),
        ("3.25%", "약 3%입니다", False),
        ("1,350.4원", "1,360원", False),
        ("2026년 1월 15일", "다음 회의는 2026년 1월 15일", True),
        ("2026년 1월 15일", "다음 회의는 2026년 2월 26일", False),
    ],
)
def test_g5_value_notation_in_answer(value, text, stated):
    assert mentions_value(text, value) is stated
