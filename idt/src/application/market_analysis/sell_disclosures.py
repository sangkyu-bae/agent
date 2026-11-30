"""보유 중 공시 — DART 조회와 매도 참고 자료 블록.

Design Ref: ma-sell-disclosures §5·§7 — 서버가 회차 ②에서 종목마다 1회 호출한다.
매도 에이전트에게 DART 도구를 주지 않는다(호출 횟수를 코드가 보장).
실패·예외는 밖으로 던지지 않는다 — 보유 관리 결과를 바꾸지 않는다.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from src.application.market_analysis.ports import MarketTools
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.account import Position
from src.domain.market_analysis.disclosure import (
    CATEGORY_LABEL,
    CRITICAL_HEADER,
    DisclosureAlertPolicy,
    DisclosureCheck,
    DisclosureItem,
    DisclosureStatus,
)
from src.domain.market_analysis.round import RoundSchedulePolicy
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.setting import MarketAnalysisSetting

LIST_MAX = 20
BLOCK_CHARS_MAX = 2_000  # 두 블록 합계
CRITICAL_CHARS_MAX = 1_200  # 중대 블록 몫 — 목록 블록 머리말 자리를 남긴다
_HEADER_PLAIN = "[보유 중 공시 — 진입 이후]"


async def fetch_disclosures(
    tools: MarketTools,
    setting: MarketAnalysisSetting,
    position: Position,
    *,
    now: datetime,
    logger: LoggerInterface,
    request_id: str,
) -> DisclosureCheck:
    if not setting.dart_server_id:
        return DisclosureCheck(status=DisclosureStatus.OFF)
    days = DisclosureAlertPolicy.window_days(position.entry_at, now)
    since = max(
        DisclosureAlertPolicy.entry_day(position.entry_at),
        RoundSchedulePolicy.to_kst(now).date() - timedelta(days=days),
    )
    try:
        outcome = await tools.call(
            source=ToolSource.DART,
            server_id=setting.dart_server_id,
            tool="list_disclosures",
            args={"symbol": position.symbol, "days": days},
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
    except Exception as e:  # noqa: BLE001 — 공시 조회 실패가 보유 관리를 막지 않는다
        return _failed(since, "EXCEPTION", position, logger, request_id, e)
    if outcome.is_error:
        code = outcome.error_code or "TOOL_ERROR"
        return _failed(since, code, position, logger, request_id)
    if not isinstance(outcome.payload, dict) or not isinstance(
        outcome.payload.get("items"), list
    ):
        return _failed(since, "BAD_PAYLOAD", position, logger, request_id)
    return _check(outcome.payload, position, since)


def _check(payload: dict, position: Position, since: date) -> DisclosureCheck:
    rows = (_item(row) for row in payload["items"])
    items = DisclosureAlertPolicy.since_entry(
        (i for i in rows if i is not None), position.entry_at
    )
    return DisclosureCheck(
        status=DisclosureStatus.OK if items else DisclosureStatus.EMPTY,
        since=since,
        items=items,
        critical=DisclosureAlertPolicy.flag_all(items),
        truncated=bool(payload.get("truncated")),
    )


def _item(row: Any) -> DisclosureItem | None:
    if not isinstance(row, dict):
        return None
    try:
        day = date.fromisoformat(str(row.get("date", "")))
    except ValueError:
        return None
    return DisclosureItem(
        date=day,
        title=str(row.get("title") or ""),
        filer=str(row.get("filer") or ""),
        rcept_no=str(row.get("rcept_no") or ""),
    )


def _failed(
    since: date,
    code: str,
    position: Position,
    logger: LoggerInterface,
    request_id: str,
    exception: Exception | None = None,
) -> DisclosureCheck:
    logger.warning(
        "market_analysis disclosure lookup failed",
        exception=exception,
        request_id=request_id,
        position_id=position.id,
        error_code=code,
    )
    return DisclosureCheck(status=DisclosureStatus.FAILED, since=since, error_code=code)


def render_disclosure_blocks(check: DisclosureCheck) -> list[str]:
    """매도 참고 자료 블록 — [포지션] 바로 다음에 둔다 (§5)."""
    if check.status is DisclosureStatus.OFF:
        return []
    if check.status is DisclosureStatus.FAILED:
        return [f"{_HEADER_PLAIN}\n데이터 없음 (공시 조회 실패: {check.error_code})"]
    if check.status is DisclosureStatus.EMPTY:
        return [f"{_HEADER_PLAIN}\n진입 이후 공시 없음 (조회 {check.since}~)"]
    blocks = [_critical_block(check)] if check.critical else []
    used = sum(len(b) + 2 for b in blocks)  # 블록 사이 빈 줄
    return [*blocks, _list_block(check, BLOCK_CHARS_MAX - used)]


def _critical_block(check: DisclosureCheck) -> str:
    """analysis G1 — 중대 블록도 CRITICAL_CHARS_MAX 안에서 자른다(합계 상한 보장)."""
    lines = [
        f"- {f.item.date} · {CATEGORY_LABEL[f.category]} · {_one_line(f.item.title)}"
        + (" (정정)" if f.corrected else "")
        for f in check.critical
    ]
    return _fit(CRITICAL_HEADER, lines, CRITICAL_CHARS_MAX, "중대 ")


def _list_block(check: DisclosureCheck, budget: int) -> str:
    header = f"[보유 중 공시 — 진입 이후 {check.since}~, 제목만 있고 본문은 없음]"
    tail = "\n(DART 100건 초과 — 최신 100건만)" if check.truncated else ""
    lines = [
        f"- {i.date} · {_one_line(i.title)} · {_one_line(i.filer)}" for i in check.items
    ]
    return _fit(header, lines, budget - len(tail), "") + tail


def _fit(header: str, lines: list[str], budget: int, label: str) -> str:
    """머리말 + 최대 LIST_MAX 줄을 budget 자 안에 넣고, 남은 건수는 '… 외 N건'."""
    reserve = len(header) + 20  # "\n… 외 중대 N건" 자리
    kept: list[str] = []
    for line in lines[:LIST_MAX]:
        if reserve + sum(len(x) + 1 for x in kept) + len(line) + 1 > budget:
            break
        kept.append(line)
    rest = len(lines) - len(kept)
    more = [f"… 외 {label}{rest}건"] if rest else []
    return "\n".join([header, *kept, *more])


def _one_line(text: str) -> str:
    return " ".join(text.split())
