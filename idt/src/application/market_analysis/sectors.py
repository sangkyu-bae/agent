"""섹터 확정 — KIS 일괄 조회 + DART 업종 보충 + '금융' 대분류 재분류.

Design Ref: ma-judgement-criteria §2.1 ④, §3.4, §7.
- 회차가 분석 대상을 정한 뒤 한 번 부른다. KIS get_sector_info 는 100종목씩.
- KIS 마스터가 업종을 비운 종목(코스닥 IT·소프트웨어 일부)만 DART find_corp 의
  업종코드(KSIC) 앞 2자리로 보충하고, 업종명 → 시장별 업종 지수 코드를 붙인다.
- 실패는 예외가 아니라 '미확인' 섹터다 — 회차는 계속된다.
- ma-finance-sector-split §2.1: KIS '금융' 대분류 종목과 DART 보충으로
  '금융'이 된 종목은 DART 회사명·KSIC 로 지주회사·스팩·증권·보험·금융으로
  다시 나눈다(우선주는 보통주 코드).
"""

from __future__ import annotations

import asyncio
from typing import Any

from src.application.market_analysis.ports import MarketTools
from src.domain.logging.interfaces.logger_interface import LoggerInterface
from src.domain.market_analysis.finance_sector import (
    FINANCE,
    classify_finance,
    common_share_code,
)
from src.domain.market_analysis.runtime import ToolSource
from src.domain.market_analysis.sector import (
    SectorInfo,
    sector_from_ksic,
    sector_index_code,
)
from src.domain.market_analysis.setting import MarketAnalysisSetting

KIS_BATCH = 100


def _from_kis(item: dict[str, Any]) -> SectorInfo:
    board = item.get("board") or None
    name = item.get("sector_name") or None
    if name is None:
        return SectorInfo.unknown(board, reason=item.get("reason") or None)
    return SectorInfo(
        name=name,
        code=item.get("sector_code") or None,
        source="kis",
        level=item.get("level") or None,
        board=board,
    )


class SectorResolver:
    def __init__(self, *, tools: MarketTools, logger: LoggerInterface) -> None:
        self._tools = tools
        self._logger = logger

    async def resolve(
        self,
        symbols: list[str],
        setting: MarketAnalysisSetting,
        *,
        request_id: str,
    ) -> dict[str, SectorInfo]:
        if not symbols:
            return {}
        found = {s: SectorInfo.unknown() for s in symbols}
        if not setting.kis_server_id:
            return found
        for start in range(0, len(symbols), KIS_BATCH):
            batch = symbols[start : start + KIS_BATCH]
            found.update(await self._kis(batch, setting, request_id))
        if not setting.dart_server_id:
            return found
        todo = [s for s, info in found.items() if _needs_dart(info)]
        done = await asyncio.gather(
            *(self._dart(found[s], s, setting, request_id) for s in todo)
        )
        found.update(zip(todo, done, strict=True))
        return found

    async def _kis(
        self, batch: list[str], setting: MarketAnalysisSetting, request_id: str
    ) -> dict[str, SectorInfo]:
        outcome = await self._tools.call(
            source=ToolSource.KIS,
            server_id=setting.kis_server_id or "",
            tool="get_sector_info",
            args={"symbols": batch},
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
        payload = None if outcome.is_error else outcome.payload
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            self._logger.warning(
                "market_analysis sector lookup failed",
                request_id=request_id,
                error_code=outcome.error_code,
            )
            # Check I-1: 실패는 사유로 남긴다 — 근거 상태 SOURCE_UNAVAILABLE
            failed = SectorInfo.unknown(reason="SOURCE_UNAVAILABLE")
            return dict.fromkeys(batch, failed)
        return {
            str(item["symbol"]): _from_kis(item)
            for item in items
            if isinstance(item, dict) and item.get("symbol") in batch
        }

    async def _dart(
        self,
        current: SectorInfo,
        symbol: str,
        setting: MarketAnalysisSetting,
        request_id: str,
    ) -> SectorInfo:
        """업종 보충(gap) 또는 '금융' 대분류 재분류 — 실패하면 그대로."""
        payload = await self._corp(symbol, setting, request_id)
        if payload is None:
            # Design §6 — DART 실패·회사 없음(보통주 재조회 포함): 원래 섹터 유지
            self._logger.warning(
                "market_analysis dart sector lookup failed",
                request_id=request_id,
                symbol=symbol,
            )
            return current
        if current.name is not None:  # KIS '금융' 대분류
            return _refined(current, payload, "kis+dart")
        ksic = payload.get("industry_code")
        name = sector_from_ksic(ksic if isinstance(ksic, str) else None)
        if name is None:
            return current
        filled = SectorInfo(
            name=name,
            code=sector_index_code(current.board, name),
            source="dart",
            level="ksic",
            board=current.board,
        )
        return _refined(filled, payload, "dart") if name == FINANCE else filled

    async def _corp(
        self, symbol: str, setting: MarketAnalysisSetting, request_id: str
    ) -> dict[str, Any] | None:
        """DART find_corp — 못 찾으면(우선주 등) 보통주 코드로 한 번 더."""
        for code in (symbol, common_share_code(symbol)):
            if code is None:
                continue
            outcome = await self._tools.call(
                source=ToolSource.DART,
                server_id=setting.dart_server_id or "",
                tool="find_corp",
                args={"symbol": code},
                run_as_user_id=setting.run_as_user_id or "",
                request_id=request_id,
            )
            payload = None if outcome.is_error else outcome.payload
            if isinstance(payload, dict) and _has_corp(payload):
                return payload
        return None


def _needs_dart(info: SectorInfo) -> bool:
    """업종을 모르는 종목(보충) 또는 KIS '금융' 대분류 종목(재분류)."""
    if info.name is None:
        return info.board is not None
    return info.name == FINANCE and info.level == "large"


def _has_corp(payload: dict[str, Any]) -> bool:
    return bool(payload.get("industry_code") or payload.get("corp_name"))


def _refined(current: SectorInfo, payload: dict[str, Any], source: str) -> SectorInfo:
    """ma-finance-sector-split §3.1 — '금융' 을 회사명·KSIC 로 다시 나눈다."""
    ksic, corp = payload.get("industry_code"), payload.get("corp_name")
    found = classify_finance(
        ksic if isinstance(ksic, str) else None,
        corp if isinstance(corp, str) else None,
    )
    if found is None:
        return current
    return SectorInfo(
        name=found.name,
        code=sector_index_code(current.board, found.name),
        source=source,
        level="ksic",
        board=current.board,
        refined_from=FINANCE,
        rule=found.rule.value,
    )
