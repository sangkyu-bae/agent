"""약세 체제 추가 확인 — 약한 체제의 신규 매수는 확인 요소를 정해진 개수만큼 요구한다.

Design Ref: ma-extra-confirmation §3.1 — 확인 요소는 코드가 센다.
- 수급: 외국인+기관 5일 누적 순매수 > 0 (판단 사실 smart_net_5d)
- 주도 업종: 시장 브리프 강도 상위(브리프 보정의 TOP_STRENGTH 와 같은 판정)
알 수 없는 요소는 세지 않고, 둘 다 모르면 판정하지 않는다(막지 않음).
필요 개수·모드는 판단 시점 설정값을 받는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

# 브리프 보정이 강도 규칙을 적용하지 못한 경우 — 주도 업종 여부를 알 수 없다
_LEADER_UNKNOWN = frozenset({"NO_BRIEF", "SECTOR_UNKNOWN", "SECTOR_NOT_RANKED"})
_LEADER = "TOP_STRENGTH"


class ExtraConfirmationMode(StrEnum):
    """ma_setting.extra_confirmation_mode — off 안 함 · shadow 기록만 · live 사유."""

    OFF = "off"
    SHADOW = "shadow"
    LIVE = "live"


class Factor(StrEnum):
    FLOW = "flow"
    """외국인+기관 5일 누적 순매수 > 0."""
    LEADER = "leader"
    """시장 브리프 강도 상위 업종."""


@dataclass(frozen=True)
class Confirmation:
    required: int
    met: tuple[Factor, ...]
    missed: tuple[Factor, ...]
    unknown: tuple[Factor, ...]

    @property
    def determined(self) -> bool:
        """아는 요소가 하나라도 있으면 판정한다."""
        return bool(self.met or self.missed)

    @property
    def would_block(self) -> bool:
        return self.determined and len(self.met) < self.required


def flow_status(smart_net_5d: int | None) -> bool | None:
    return None if smart_net_5d is None else smart_net_5d > 0


def leader_status(codes: Sequence[str] | None) -> bool | None:
    """브리프 보정 코드 → 주도 업종 여부.

    보정 off(None)·브리프·업종·순위 없음은 모름.
    """
    if codes is None or _LEADER_UNKNOWN.intersection(codes):
        return None
    return _LEADER in codes


def confirm(required: int, flow: bool | None, leader: bool | None) -> Confirmation:
    status = ((Factor.FLOW, flow), (Factor.LEADER, leader))
    return Confirmation(
        required=required,
        met=tuple(f for f, s in status if s is True),
        missed=tuple(f for f, s in status if s is False),
        unknown=tuple(f for f, s in status if s is None),
    )


def required_for(regime: str | None, by_regime: Mapping[str, int]) -> int:
    """체제의 필요 개수. 체제를 모르거나 설정에 없으면 0(판정 안 함)."""
    if not regime:
        return 0
    return int(by_regime.get(regime, 0))


def extra_confirmation_reason(regime: str, c: Confirmation) -> str:
    return f"EXTRA_CONFIRMATION({regime} {len(c.met)}/{c.required})"
