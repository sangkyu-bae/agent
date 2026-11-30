"""prefetch — LLM 없이 근거를 먼저 모으고, 섹션에 넘길 근거 블록을 만든다.

Design Ref: stock-analysis-agents §2.3, §1.1-5, §8.1(실제 도구 시그니처).
- 소스 서버가 설정돼 있지 않으면 그 근거는 계획에서
빠지고 블록에 "데이터 없음 (조회 안 함)"
- 근거 블록은 도구 결과 원문(JSON)을 그대로
싣는다 — 에이전트 지침은 "근거 블록에 없는 수치 금지"
- 실패는 블록에 오류 코드와 함께 "데이터 없음" 으로 남는다 (섹션은 계속 쓴다)
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from src.application.market_analysis.ports import MarketTools
from src.domain.market_analysis.report import EvidenceKey
from src.domain.market_analysis.runtime import ToolOutcome, ToolSource
from src.domain.market_analysis.sector import SectorInfo
from src.domain.market_analysis.setting import MarketAnalysisSetting

INDICATORS = ["sma", "ema", "rsi", "macd", "bollinger", "volume_ratio"]
NEWS_DAYS = 7
NEWS_MAX = 5
RESEARCH_MAX = 8
DISCLOSURE_DAYS = 30
# ma-judgement-criteria O3: 52주 고점 계산용 일봉 수 (KIS 상한 260)
DAILY_BARS = 250
# 업종·시장 지수 — 20봉 등락 + 20일선 판단에 21봉 이상
INDEX_BARS = 25
# m7 실측: 250봉 원문 JSON 을 per_item 에서 앞(오래된 쪽)부터 잘라 최근 봉이 빠졌고,
# 기술적 분석 에이전트가 일봉을 다시 받아 토큰을 80k~160k 썼다. 근거에는 최근 봉만
# 간단한 표로 싣는다 — 긴 구간 통계(250봉 고점·이동평균)는 [판단 사실]이 준다.
DAILY_RENDER_BARS = 60
BOARD_INDEXES = {"kospi": "KOSPI", "kosdaq": "KOSDAQ"}
# KIS get_investor_flow 의 *_net_amount 단위 — 실측(2026-11-27): amount/(qty×close)
# 중앙값 0.9986e-6(587표본) → 백만 원. 에이전트가 "-143 단위"·"-55억 추정"처럼 추측했다
INVESTOR_UNIT_NOTE = (
    "[단위 investor] *_net_qty 는 주(株), *_net_amount 는 백만 원 단위다 "
    "(예: -143 은 -1억 4,300만 원). 단위를 추정하지 않는다."
)


@dataclass(frozen=True)
class PrefetchCall:
    key: EvidenceKey
    source: ToolSource
    tool: str
    args: dict[str, Any] = field(default_factory=dict)


def _index_calls(sector: SectorInfo | None) -> list[PrefetchCall]:
    """업종 지수 · 시장(보드) 지수 (ma-judgement-criteria §2.1).

    모르면 계획하지 않는다.
    """
    if sector is None:
        return []
    calls: list[PrefetchCall] = []
    if sector.code:
        calls.append(
            PrefetchCall(
                EvidenceKey.SECTOR_INDEX,
                ToolSource.KIS,
                "get_index_history",
                {"index": sector.code, "limit": INDEX_BARS},
            )
        )
    board_index = BOARD_INDEXES.get(sector.board or "")
    if board_index:
        calls.append(
            PrefetchCall(
                EvidenceKey.BOARD_INDEX,
                ToolSource.KIS,
                "get_index_history",
                {"index": board_index, "limit": INDEX_BARS},
            )
        )
    return calls


def plan_prefetch(
    *,
    symbol: str,
    name: str,
    setting: MarketAnalysisSetting,
    today: date,
    sector: SectorInfo | None = None,
) -> list[PrefetchCall]:
    calls: list[PrefetchCall] = []
    if setting.kis_server_id:
        kis = ToolSource.KIS
        calls += _index_calls(sector)
        calls += [
            PrefetchCall(EvidenceKey.QUOTE, kis, "get_quote", {"symbol": symbol}),
            PrefetchCall(
                EvidenceKey.DAILY,
                kis,
                "get_price_history",
                {"symbol": symbol, "interval": "D", "limit": DAILY_BARS},
            ),
            PrefetchCall(
                EvidenceKey.INDICATORS,
                kis,
                "compute_indicators",
                {"symbol": symbol, "indicators": INDICATORS},
            ),
            PrefetchCall(
                EvidenceKey.INVESTOR,
                kis,
                "get_investor_flow",
                {"symbol": symbol, "days": 20},
            ),
        ]
    if setting.dart_server_id:
        dart = ToolSource.DART
        calls += [
            PrefetchCall(EvidenceKey.DART_CORP, dart, "find_corp", {"symbol": symbol}),
            PrefetchCall(
                EvidenceKey.DART_FINANCIALS,
                dart,
                "get_financials",
                {"symbol": symbol, "year": today.year - 1, "report": "annual"},
            ),
            PrefetchCall(
                EvidenceKey.DART_DISCLOSURES,
                dart,
                "list_disclosures",
                {"symbol": symbol, "days": DISCLOSURE_DAYS},
            ),
        ]
    calls.append(
        PrefetchCall(
            EvidenceKey.NEWS,
            ToolSource.TAVILY,
            "search",
            {"query": f"{name} 주가", "days": NEWS_DAYS, "max_results": NEWS_MAX},
        )
    )
    if setting.perplexity_server_id:
        calls.append(
            PrefetchCall(
                EvidenceKey.RESEARCH,
                ToolSource.PERPLEXITY,
                "research",
                {
                    "query": f"{name}({symbol}) 사업 내용·주요 경쟁사·최근 이슈",
                    "recency": "month",
                    "max_results": RESEARCH_MAX,
                },
            )
        )
    return calls


_INDEX_KEYS = frozenset({EvidenceKey.SECTOR_INDEX, EvidenceKey.BOARD_INDEX})


def reuse_index_bars(
    calls: list[PrefetchCall], index_bars: dict[str, ToolOutcome]
) -> tuple[list[PrefetchCall], dict[EvidenceKey, ToolOutcome]]:
    """회차 브리프가 이미 받은 업종·시장 지수 봉은 다시 부르지 않는다.

    macro-sector-brief §2.1 FR-03. 조회가 실패했던 지수는 다시 부른다.
    (남은 호출, 재사용한 결과)를 돌려준다.
    """
    remaining: list[PrefetchCall] = []
    reused: dict[EvidenceKey, ToolOutcome] = {}
    for call in calls:
        cached = (
            index_bars.get(str(call.args.get("index")))
            if call.key in _INDEX_KEYS
            else None
        )
        if cached is not None and not cached.is_error:
            reused[call.key] = cached
        else:
            remaining.append(call)
    return remaining, reused


def _server_id(setting: MarketAnalysisSetting, source: ToolSource) -> str:
    return {
        ToolSource.KIS: setting.kis_server_id,
        ToolSource.DART: setting.dart_server_id,
        ToolSource.PERPLEXITY: setting.perplexity_server_id,
    }.get(source) or ""


async def run_prefetch(
    tools: MarketTools,
    calls: list[PrefetchCall],
    *,
    setting: MarketAnalysisSetting,
    run_as_user_id: str,
    request_id: str,
) -> dict[EvidenceKey, ToolOutcome]:
    """계획한 호출을 동시에 보낸다. 실패도 값(ToolOutcome)으로 남는다."""

    async def one(call: PrefetchCall) -> ToolOutcome:
        if call.source is ToolSource.TAVILY:
            return await tools.news(
                query=call.args["query"],
                days=call.args["days"],
                max_results=call.args["max_results"],
                request_id=request_id,
            )
        return await tools.call(
            source=call.source,
            server_id=_server_id(setting, call.source),
            tool=call.tool,
            args=call.args,
            run_as_user_id=run_as_user_id,
            request_id=request_id,
        )

    results = await asyncio.gather(*(one(c) for c in calls))
    return {call.key: outcome for call, outcome in zip(calls, results, strict=True)}


def _clip(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit] + " …(잘림)"


def _body(outcome: ToolOutcome) -> str:
    if outcome.payload is not None:
        return json.dumps(outcome.payload, ensure_ascii=False, separators=(",", ":"))
    return outcome.text


def _amount(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value.replace(",", ""))
        except ValueError:
            return None
    return None


def financial_changes(payload: Any) -> list[dict[str, Any]]:
    """DART 재무 항목의 전기 대비 증감액·증감률을 코드가 계산한다.

    module-10 실측(E3): 에이전트가 직접 계산한 증감률 44개 중 4개가 틀렸다
    (최대 0.22%p). 근거 블록에 계산값을 싣고 지침으로 "직접 계산 금지".
    - 증감률 = 증감액 / |전기| × 100, 소수 둘째 자리 반올림(ROUND_HALF_UP)
    - 전기가 0 이거나 부호가 바뀌면(흑자↔적자) 증감률은 None — 비율이 뜻이 없다
    - 당기·전기 금액 중 하나라도 없으면 그 항목은 만들지 않는다
    """
    items = payload.get("items") if isinstance(payload, dict) else None
    rows: list[dict[str, Any]] = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        current = _amount(item.get("current_amount"))
        previous = _amount(item.get("previous_amount"))
        if current is None or previous is None:
            continue
        change = current - previous
        flipped = current != 0 and (current < 0) != (previous < 0)
        rate: str | None = None
        if previous != 0 and not flipped:
            rate = str(
                (Decimal(change) / abs(Decimal(previous)) * 100).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
            )
        rows.append(
            {
                "statement": item.get("statement"),
                "account": item.get("account"),
                "current": current,
                "previous": previous,
                "change": change,
                "change_rate": rate,
            }
        )
    return rows


def _render_financial_changes(outcome: ToolOutcome) -> str | None:
    rows = financial_changes(outcome.payload)
    if not rows:
        return None
    lines = [
        f"[계산 {EvidenceKey.DART_FINANCIALS.value} · 전기 대비 증감] "
        "증감액·증감률은 아래 값을 그대로 쓰고 직접 계산하지 않는다. "
        "'계산 안 함'은 전기 0 또는 흑자·적자 전환이라 비율이 뜻이 없는 경우다."
    ]
    for r in rows:
        rate = (
            f"증감률 {r['change_rate']}%"
            if r["change_rate"] is not None
            else "증감률 계산 안 함"
        )
        lines.append(
            f"- {r['statement'] or ''} {r['account']}: 당기 {r['current']} · 전기 "
            f"{r['previous']} · 증감액 {r['change']} · {rate}"
        )
    return "\n".join(lines)


def _render_daily(outcome: ToolOutcome) -> str | None:
    payload = outcome.payload
    bars = payload.get("bars") if isinstance(payload, dict) else None
    if not isinstance(bars, list) or not bars:
        return None
    rows = [b for b in bars if isinstance(b, dict) and b.get("close") is not None]
    if not rows:
        return None
    recent = rows[-DAILY_RENDER_BARS:]
    lines = [
        f"[근거 {EvidenceKey.DAILY.value} · {outcome.source.value}:{outcome.tool}] "
        f"최근 {len(recent)}봉 (전체 {len(rows)}봉 중, 오래된 순) — "
        "날짜 시가 고가 저가 종가 거래량. 긴 구간 통계는 [판단 사실]을 본다."
    ]
    for b in recent:
        day = str(b.get("ts") or b.get("date") or "")[:10]
        state = " 미확정" if b.get("provisional") else ""
        lines.append(
            f"{day} {b.get('open')} {b.get('high')} {b.get('low')} "
            f"{b.get('close')} {b.get('volume')}{state}"
        )
    return "\n".join(lines)


def render_evidence(
    keys: tuple[EvidenceKey, ...],
    outcomes: dict[EvidenceKey, ToolOutcome],
    *,
    per_item: int = 6000,
    total: int = 20000,
) -> str:
    parts: list[str] = []
    for key in keys:
        outcome = outcomes.get(key)
        if outcome is None:
            parts.append(f"[근거 {key.value}] 데이터 없음 (조회 안 함)")
            continue
        label = f"[근거 {key.value} · {outcome.source.value}:{outcome.tool}]"
        if outcome.is_error:
            parts.append(f"{label} 데이터 없음 ({outcome.error_code or '오류'})")
            continue
        if key is EvidenceKey.DART_FINANCIALS:
            # 계산값을 원문보다 앞에 — 원문이 per_item 에서 잘려도 남는다
            computed = _render_financial_changes(outcome)
            if computed:
                parts.append(computed)
        if key is EvidenceKey.INVESTOR:
            parts.append(INVESTOR_UNIT_NOTE)
        daily = _render_daily(outcome) if key is EvidenceKey.DAILY else None
        if daily is not None:
            parts.append(daily)
            continue
        parts.append(f"{label}\n{_clip(_body(outcome), per_item)}")
    return _clip("\n\n".join(parts), total)
