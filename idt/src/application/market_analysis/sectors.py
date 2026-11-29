"""섹터 확정 — KIS 일괄 조회 + DART 업종 보충.

Design Ref: ma-judgement-criteria §2.1 ④, §3.4, §7.
- 회차가 분석 대상을 정한 뒤 한 번 부른다. KIS get_sector_info 는 100종목씩.
- KIS 마스터가 업종을 비운 종목(코스닥 IT·소프트웨어 일부)만 DART find_corp 의
  업종코드(KSIC) 앞 2자리로 보충하고, 업종명 → 시장별 업종 지수 코드를 붙인다.
- 실패는 예외가 아니라 '미확인' 섹터다 — 회차는 계속된다.
"""

from __future__ import annotations

import asyncio
from typing import Any

from src.application.market_analysis.ports import MarketTools
from src.domain.logging.interfaces.logger_interface import LoggerInterface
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
        gaps = [s for s, info in found.items() if info.name is None and info.board]
        if gaps and setting.dart_server_id:
            filled = await asyncio.gather(
                *(self._dart(found[s], s, setting, request_id) for s in gaps)
            )
            found.update(zip(gaps, filled, strict=True))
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
        outcome = await self._tools.call(
            source=ToolSource.DART,
            server_id=setting.dart_server_id or "",
            tool="find_corp",
            args={"symbol": symbol},
            run_as_user_id=setting.run_as_user_id or "",
            request_id=request_id,
        )
        payload = None if outcome.is_error else outcome.payload
        ksic = payload.get("industry_code") if isinstance(payload, dict) else None
        name = sector_from_ksic(ksic if isinstance(ksic, str) else None)
        if name is None:
            return current
        return SectorInfo(
            name=name,
            code=sector_index_code(current.board, name),
            source="dart",
            level="ksic",
            board=current.board,
        )
