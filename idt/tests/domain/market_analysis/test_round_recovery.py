"""회수 대상 판정 — 마지막 활동이 오래된 running 회차만 (2026-11-30 abandoned 덮어쓰기).

같은 DB 를 쓰는 다른 프로세스가 기동할 때 남의 진행 중 회차를 회수하지 않게
'시작 시 전부 회수' 대신 '활동이 끊긴 지 오래된 것만' 회수한다.
"""

from datetime import UTC, datetime, timedelta

from src.domain.market_analysis.round import RoundRecoveryPolicy

NOW = datetime(2026, 11, 30, 3, 14)


def test_recent_activity_is_not_stale():
    assert not RoundRecoveryPolicy.is_stale(NOW - timedelta(minutes=29), NOW)


def test_activity_older_than_the_limit_is_stale():
    assert RoundRecoveryPolicy.is_stale(NOW - timedelta(minutes=30), NOW)
    assert RoundRecoveryPolicy.is_stale(NOW - timedelta(hours=5), NOW)


def test_aware_and_naive_times_compare_as_utc():
    aware_now = NOW.replace(tzinfo=UTC)
    assert not RoundRecoveryPolicy.is_stale(NOW - timedelta(minutes=5), aware_now)
    assert RoundRecoveryPolicy.is_stale(
        (NOW - timedelta(hours=1)).replace(tzinfo=UTC), NOW
    )
