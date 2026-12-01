"""저장된 시장 브리프에 high 리스크 검증 규칙을 다시 적용해 본다 (읽기 전용).

Design Ref: macro-brief-high-scope §3.4 (O5), Plan FR-10.
검색 원문(research_text, V109)이 저장된 브리프만 대상이다.
V109 이전 브리프는 원문이 없다.
별칭·상한·정규화를 바꾼 뒤 지난 브리프에서 강등이 어떻게 달라지는지 보는 용도다.

    cd idt
    python scripts/replay_macro_brief_risk.py            # 최근 20건
    python scripts/replay_macro_brief_risk.py --limit 50 --out replay.tsv
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from typing import Any

sys.path.insert(0, os.getcwd())

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402
from src.config import settings  # noqa: E402
from src.domain.market_analysis.macro_risk import HighRiskPolicy  # noqa: E402
from src.infrastructure.market_analysis.models import MaMarketBriefModel  # noqa: E402

_COLUMNS = (
    "brief", "round", "title", "raw", "stored", "now",
    "stored_why", "now_why", "stored_sectors", "now_sectors",
)  # fmt: skip


def replay_event(event: dict[str, Any], research_text: str) -> dict[str, Any]:
    """이벤트 1건 — 저장된 판정과 지금 규칙의 판정."""
    raw = event.get("raw_severity") or event.get("severity") or ""
    verdict = HighRiskPolicy.verify(
        severity=raw,
        sectors=tuple(event.get("affected_sectors") or ()),
        evidence=event.get("evidence"),
        research_text=research_text,
    )
    return {
        "title": event.get("title"),
        "raw": raw,
        "stored": event.get("severity"),
        "now": verdict.severity,
        "stored_why": event.get("downgrade"),
        "now_why": None if verdict.downgrade is None else str(verdict.downgrade),
        # 감점 대상 업종 — 별칭·제외어를 바꾼 효과는 심각도보다 여기서 먼저 보인다
        "stored_sectors": ",".join(event.get("confirmed_sectors") or ()),
        "now_sectors": ",".join(verdict.confirmed_sectors),
    }


async def _rows(limit: int) -> list[MaMarketBriefModel]:
    engine = create_async_engine(settings.database_url)
    try:
        async with engine.connect() as conn:
            stmt = (
                select(MaMarketBriefModel)
                .where(MaMarketBriefModel.research_text.is_not(None))
                .order_by(MaMarketBriefModel.id.desc())
                .limit(limit)
            )
            return list((await conn.execute(stmt)).all())
    finally:
        await engine.dispose()


def _lines(rows: list[Any]) -> tuple[list[str], Counter]:
    lines = ["\t".join(_COLUMNS)]
    changed: Counter = Counter()
    for row in rows:
        for event in row.risk_events or ():
            r = replay_event(event, row.research_text or "")
            same = (r["now"], r["now_sectors"]) == (r["stored"], r["stored_sectors"])
            changed["same" if same else "changed"] += 1
            values = (row.id, row.round_id, *(r[k] for k in _COLUMNS[2:]))
            lines.append("\t".join("" if v is None else str(v) for v in values))
    return lines, changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--out", help="TSV 로 저장 (콘솔 한글 깨짐 방지)")
    args = parser.parse_args()
    rows = asyncio.run(_rows(args.limit))
    lines, changed = _lines(rows)
    text = "\n".join(lines) + f"\n# briefs={len(rows)} events={dict(changed)}\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
