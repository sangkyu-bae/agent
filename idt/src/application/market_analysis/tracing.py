"""회차 추적 트리 — 회차 하나를 LangSmith 트리 하나로 묶는다.

회차 하나가 에이전트별 LangSmith 프로젝트 7곳 이상에 흩어져 따라가기
어려웠다 (2026-11-27). 회차 → 단계·종목 → 도구·에이전트 실행 순으로 span 을
연다. 구현은 infrastructure 어댑터(LangSmith)이고, 없으면 NoopTracer 다.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from src.domain.market_analysis.value_objects import RoundKind

KIND_LABELS = {RoundKind.INTRADAY: "장중", RoundKind.CLOSE: "장 마감"}


class NoopSpan:
    def set_output(self, outputs: dict[str, Any]) -> None:
        return None


class NoopTracer:
    def span(
        self,
        name: str,
        *,
        run_type: str = "chain",
        inputs: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> AbstractAsyncContextManager[NoopSpan]:
        return _noop()


@asynccontextmanager
async def _noop() -> AsyncIterator[NoopSpan]:
    yield NoopSpan()


def round_span_name(round_id: int, kind: RoundKind, hhmm: str) -> str:
    return f"시장 분석 회차 #{round_id} · {KIND_LABELS.get(kind, kind.value)} {hhmm}"


def stock_span_name(name: str, symbol: str) -> str:
    return f"{name}({symbol})"
