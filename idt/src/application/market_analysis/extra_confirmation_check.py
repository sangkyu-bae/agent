"""약세 체제 추가 확인 게이트 — 매수 판단 조립 (판정 규칙은 domain.extra_confirmation).

Design Ref: ma-extra-confirmation §2.1·§3.4 — 판단 사실의 5일 누적 순매수와 이미 계산된
시장 브리프 보정 코드로 판정하고, 모드는 여기서만 적용한다. 새 조회는 없다.
분산일·재진입·재무 게이트와 같은 모양 — 사유는 live 만,
기록은 off 가 아니고 필요 개수 > 0 일 때.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from src.domain.market_analysis.extra_confirmation import (
    Confirmation,
    ExtraConfirmationMode,
    confirm,
    extra_confirmation_reason,
    flow_status,
    leader_status,
    required_for,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

CHECK_FAILED = "판정 실패"


@dataclass(frozen=True)
class ExtraConfirmationCheck:
    """게이트에 넘길 사유(live 만)와 gate.extra_confirmation 기록(없으면 None)."""

    reasons: tuple[str, ...] = ()
    record: dict[str, Any] | None = None

    def gate(self) -> dict[str, Any]:
        return {} if self.record is None else {"extra_confirmation": self.record}


def extra_confirmation_mode(setting: MarketAnalysisSetting) -> ExtraConfirmationMode:
    try:
        return ExtraConfirmationMode(setting.extra_confirmation_mode)
    except ValueError:
        return ExtraConfirmationMode.OFF


def check_extra_confirmation(
    regime: str | None,
    smart_net_5d: int | None,
    macro_codes: Sequence[str] | None,
    setting: MarketAnalysisSetting,
) -> ExtraConfirmationCheck:
    mode = extra_confirmation_mode(setting)
    required = required_for(regime, setting.extra_confirmation_by_regime)
    if mode is ExtraConfirmationMode.OFF or required <= 0 or not regime:
        return ExtraConfirmationCheck()
    c = confirm(required, flow_status(smart_net_5d), leader_status(macro_codes))
    live = mode is ExtraConfirmationMode.LIVE and c.would_block
    reasons = (extra_confirmation_reason(regime, c),) if live else ()
    return ExtraConfirmationCheck(
        reasons, _record(mode, regime, c, smart_net_5d, macro_codes)
    )


def failed_check(
    regime: str | None, setting: MarketAnalysisSetting
) -> ExtraConfirmationCheck:
    """판정 중 예상 밖 예외 — 막지 않고 오류만 기록한다."""
    mode = extra_confirmation_mode(setting)
    required = required_for(regime, setting.extra_confirmation_by_regime)
    if mode is ExtraConfirmationMode.OFF or required <= 0 or not regime:
        return ExtraConfirmationCheck()
    return ExtraConfirmationCheck(
        record={"mode": mode.value, "regime": regime, "error": CHECK_FAILED}
    )


def _record(
    mode: ExtraConfirmationMode,
    regime: str,
    c: Confirmation,
    smart_net_5d: int | None,
    macro_codes: Sequence[str] | None,
) -> dict[str, Any]:
    # 정상 기록에는 error 키를 두지 않는다 — 판단표 GATE 규칙이 키 존재로 오류를 센다
    return {
        "mode": mode.value,
        "regime": regime,
        "required": c.required,
        "met": [f.value for f in c.met],
        "missed": [f.value for f in c.missed],
        "unknown": [f.value for f in c.unknown],
        "smart_net_5d": smart_net_5d,
        "macro_codes": None if macro_codes is None else list(macro_codes),
        "would_block": c.would_block,
    }
