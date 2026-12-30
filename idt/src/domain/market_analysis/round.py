"""회차 정책 — 언제 돌지, 어떤 종목을 분석할지.

Design Ref: stock-analysis-agents §2.2,
§6(RoundSchedulePolicy·RoundCapPolicy), Plan FR-02~FR-04, D6.
모든 시각 판단은 서울 기준이다. 한국은 서머타임이 없어 고정 +9시간으로 계산한다.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Any

from src.domain.market_analysis.value_objects import RoundKind

KST_OFFSET = timedelta(hours=9)
CLOSE_FROM = time(15, 30)
HOLIDAY_CHECK_FROM = time(9, 10)
DUE_WINDOW = timedelta(minutes=30)


class SkipReason(StrEnum):
    DISABLED = "DISABLED"
    WEEKEND = "WEEKEND"
    HOLIDAY = "HOLIDAY"
    BUSY = "BUSY"


@dataclass(frozen=True)
class DueSlot:
    trade_date: date
    slot: str
    kind: RoundKind


def _parse(slot: str) -> time:
    hour, minute = slot.split(":")
    return time(int(hour), int(minute))


def _naive_utc(value: datetime) -> datetime:
    return value if value.tzinfo is None else value.astimezone(UTC).replace(tzinfo=None)


class RoundRecoveryPolicy:
    """running 회차 회수 판정 — 마지막 활동이 STALE_AFTER 넘게 끊긴 것만.

    2026-11-30: 기동 시 '모든 running 회차' 를 회수하자 같은 DB 를 쓰는 다른 프로세스의
    기동이 진행 중 회차를 abandoned 로 덮어 BUSY 가드가 풀렸다. 활동(시작·리포트·
    섹션 저장)은 종목 하나 분석 중에도 몇 분마다 생기므로, 30분 무활동이면 실행자가
    사라진 회차로 본다. 회차 길이(최대 200종목)와 무관하게 성립한다.
    """

    STALE_AFTER = timedelta(minutes=30)

    @classmethod
    def is_stale(cls, last_activity: datetime, now: datetime) -> bool:
        return _naive_utc(now) - _naive_utc(last_activity) >= cls.STALE_AFTER


class RoundSchedulePolicy:
    @staticmethod
    def to_kst(now_utc: datetime) -> datetime:
        return now_utc + KST_OFFSET

    @staticmethod
    def kind_for(slot: str) -> RoundKind:
        return RoundKind.CLOSE if _parse(slot) >= CLOSE_FROM else RoundKind.INTRADAY

    @staticmethod
    def due_slots(now_utc: datetime, round_times: tuple[str, ...]) -> list[DueSlot]:
        """설정 시각이 지났고 30분이 안 된 슬롯.
        주말·스위치 판단은 호출자가 한다(기록을 남기려고)."""
        now = RoundSchedulePolicy.to_kst(now_utc)
        due: list[DueSlot] = []
        for slot in round_times:
            start = datetime.combine(now.date(), _parse(slot))
            if start <= now < start + DUE_WINDOW:
                due.append(
                    DueSlot(now.date(), slot, RoundSchedulePolicy.kind_for(slot))
                )
        return due

    @staticmethod
    def is_weekend(day: date) -> bool:
        return day.weekday() >= 5

    @staticmethod
    def next_slot(now_utc: datetime, round_times: tuple[str, ...]) -> datetime | None:
        """다음 자동 회차 시각(UTC, 주말 건너뜀) — 대시보드 표시용. 시각이 없으면 None.
        휴장일은 알 수 없으므로 평일이면 그대로 둔다."""
        slots = sorted(
            time(int(t[:2]), int(t[3:5])) for t in round_times if len(t) == 5
        )
        if not slots:
            return None
        now_kst = now_utc + KST_OFFSET
        day = now_kst.date()
        for _ in range(8):
            if not RoundSchedulePolicy.is_weekend(day):
                for slot in slots:
                    at = datetime.combine(day, slot)
                    if at > now_kst:
                        return at - KST_OFFSET
            day = day + timedelta(days=1)
        return None

    @staticmethod
    def is_holiday(now_kst: datetime, last_index_day: date | None) -> bool:
        """평일 09:10 이후인데 오늘 지수 봉이
        없으면 휴장. 지수를 못 읽었으면 단정하지 않는다."""
        if last_index_day is None or now_kst.time() < HOLIDAY_CHECK_FROM:
            return False
        return last_index_day < now_kst.date()


@dataclass(frozen=True)
class Candidate:
    """순위·조건검색에서 모은 후보 종목 (신호 판정 전)."""

    symbol: str
    name: str
    volume: int | None
    group: str | None = None
    """한투 증권그룹(ST·EF·EN …) — KIS 가 종목 마스터에서 붙인 값. 모르면 None."""


# 일반 주식만 — 한투 증권그룹 ST. 리츠(RT)·외국주식(FS)·예탁증서(DR)는 뺀다
# (사용자 결정 2026-11-26: "ETF 같은 건 빼고 일반 주식만")
EQUITY_GROUPS = frozenset({"ST"})
SPAC_MARK = "스팩"


def is_preferred_code(symbol: str) -> bool:
    """국내 단축코드 6자리의 끝자리가 0 이 아니면 우선주(1우 5·2우B 7·3우B 9 …).
    신규 상장 영문 혼합 코드(0088M0)도 보통주는 끝자리가 0 이다."""
    return len(symbol) == 6 and symbol[-1] != "0"


class EquityPolicy:
    """분석 대상은 일반 주식(보통주)만 — ETF·ETN 은 지수를 따라가 재무·기업 분석이
    의미가 없고, 리츠·외국주식·DR·우선주는 사용자 결정으로 뺀다.

    실화면 확인(2026-11-26): 거래량 순위 상위가 레버리지·인버스 ETF·ETN 으로 채워졌다.
    - 한투 증권그룹이 있으면 그것을 따른다(종목 마스터 = 공식 구분) — ST 만
    - 스팩은 한투 그룹이 ST 라 이름(법정 명칭에 '스팩')으로 뺀다
    - 우선주는 그룹이 ST 라 종목코드 끝자리로 뺀다
    - 그룹을 모르면(마스터 장애) 확실한 것만 뺀다: 7자리 Q 코드(ETN)·스팩·우선주.
      ETF 는 이름 목록으로 추측하지 않는다 — 브랜드가 계속 늘어 목록이 틀린다
    """

    @staticmethod
    def is_equity(symbol: str, name: str, group: str | None) -> bool:
        if SPAC_MARK in name or is_preferred_code(symbol):
            return False
        if group is not None:
            return group in EQUITY_GROUPS
        return not (len(symbol) == 7 and symbol.startswith("Q"))


@dataclass(frozen=True)
class SignaledCandidate:
    symbol: str
    name: str
    volume: int | None
    signals: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class RoundItemDraft:
    """ma_round_item 한 행 — 회차가 종목별로 남기는 처리 결과의 시작 상태."""

    symbol: str
    name: str
    signals: tuple[dict[str, Any], ...]
    status: str
    volume: int | None = None
    """선별 때 쓴 순위 거래량. 나중에 같은 순서를 재현하려고 남긴다
    (ma-candidate-selection §3.1)."""


@dataclass(frozen=True)
class RoundCounts:
    candidates: int = 0
    signaled: int = 0
    analyzed: int = 0
    over_cap: int = 0
    failed: int = 0
    tokens: int = 0
    cost_usd: Decimal = Decimal("0")


@dataclass(frozen=True)
class CapDecision:
    selected: tuple[SignaledCandidate, ...]
    over_cap: tuple[SignaledCandidate, ...]
    held: tuple[SignaledCandidate, ...]
    duplicate: tuple[SignaledCandidate, ...]


class RoundCapPolicy:
    @staticmethod
    def decide(
        signaled: list[SignaledCandidate],
        *,
        analyzed_today: set[str],
        held: set[str],
        max_per_round: int,
        max_per_day: int,
        attempts_today: int = 0,
    ) -> CapDecision:
        """D6 '신호 종목 전부' + FR-02 사고 방지
        상한. 넘친 종목은 버리지 않고 over_cap 으로 남긴다.

        중복 판정은 `analyzed_today`(끝났거나 진행 중) — failed 종목은 다시
        분석할 수 있다. 하루 예산은 `attempts_today`(failed 포함 시도 행 수)로
        센다: 실패한 시도도 토큰을 썼다 (G8)."""
        duplicate = tuple(c for c in signaled if c.symbol in analyzed_today)
        held_items = tuple(
            c for c in signaled if c.symbol in held and c.symbol not in analyzed_today
        )
        rest = [
            c
            for c in signaled
            if c.symbol not in analyzed_today and c.symbol not in held
        ]
        rest.sort(key=lambda c: (-len(c.signals), -(c.volume or 0), c.symbol))
        spent = max(len(analyzed_today), attempts_today)
        cap = max(0, min(max_per_round, max_per_day - spent))
        return CapDecision(
            selected=tuple(rest[:cap]),
            over_cap=tuple(rest[cap:]),
            held=held_items,
            duplicate=duplicate,
        )
